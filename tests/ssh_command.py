"""Live receipt SSH command selection, using a local stand-in and no network."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

SAFE = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no"]
UNSUPPORTED = "unsupported SSH command not used; default ssh used"
IGNORED = "repository SSH command ignored"

with tempfile.TemporaryDirectory(prefix="jarvis-ssh-") as directory:
    tmp = Path(directory).resolve()
    project, remote, log = tmp / "local", tmp / "origin.git", tmp / "ssh-args"
    git = shutil.which("git")
    env = dict(PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], HOME=str(tmp),
               GIT_CONFIG_NOSYSTEM="1", LC_ALL="C", REAL_GIT=git)

    def run(*args):
        sp.run([git, *map(str, args)], env=env, cwd=tmp, capture_output=True, check=True,
               timeout=10)

    run("init", "-b", "main", project)
    run("-C", project, "-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "fixture")
    run("clone", "--bare", project, remote)
    run("-C", project, "remote", "add", "origin", "ssh://fixture.invalid/origin.git")

    # Every stand-in records how it was started. A program that must never run
    # leaves a marker instead.
    (tmp / "bin").mkdir()
    (tmp / "my keys").mkdir()
    stand_in = """#!/bin/sh
printf '%s\\n' "$0" "$@" > "$HOME/ssh-args"
exec "$REAL_GIT" upload-pack "$HOME/origin.git"
"""
    for path in (tmp / "bin/ssh", tmp / "my keys/ssh"):
        path.write_text(stand_in)
        path.chmod(0o700)
    for path in (tmp / "bin/wrapper", project / "ssh"):
        path.write_text('#!/bin/sh\n: > "$HOME/forbidden"\nexit 1\n')
        path.chmod(0o700)
    with (project / ".git/info/exclude").open("a") as exclude:
        exclude.write("ssh\n")

    def receipt(note=None, args=(), extra=(), program=tmp / "bin/ssh", environment={}):
        log.unlink(missing_ok=True)
        result = sp.run([binary, "receipt", "--json"], cwd=project, env=dict(env, **environment),
                        capture_output=True, timeout=10)
        report = json.loads(result.stdout)
        checks = {c["id"]: c for c in report["checks"]}
        assert result.returncode == 0 and not result.stderr, (result.returncode, checks)
        got = checks.get("ssh_command")
        assert (got and got["detail"]) == note, (note, got)
        assert not got or got["status"] == "SKIPPED"
        assert not (tmp / "forbidden").exists(), "a refused SSH program ran"
        words = log.read_text().splitlines()
        assert words[0] == str(program), (words[0], program)
        words = words[1:words.index("fixture.invalid")]
        # Git appends its own SendEnv option after the command.
        if words[-2:] == ["-o", "SendEnv=GIT_PROTOCOL"]:
            words = words[:-2]
        assert words == SAFE + list(args), words

    def configure(value, *scope):
        run("-C", project, "config", *(scope or ("--global",)), "core.sshCommand", value)

    def unset(*scope):
        run("-C", project, "config", *(scope or ("--global",)), "--unset-all", "core.sshCommand")

    receipt()

    # A typical identity setting, with later options unable to enable prompts.
    configure("ssh -i ~/.ssh/school -o IdentitiesOnly=yes -o BatchMode=no")
    receipt(args=["-i", str(tmp / ".ssh/school"), "-o", "IdentitiesOnly=yes",
                  "-o", "BatchMode=no"])
    # Quoting survives, and an absolute path with spaces is still ssh.
    configure(shlex.quote(str(tmp / "my keys/ssh")) +
              """ -i "/a b" -l '%h $(wrapper) "x"'""")
    receipt(args=["-i", "/a b", "-l", '%h $(wrapper) "x"'],
            program=tmp / "my keys/ssh")

    # Anything a shell would interpret, and any other program, is refused.
    for value in ("wrapper -i key", str(tmp / "bin/wrapper"), "./ssh", "bin/ssh",
                  "ssh -i $HOME/key", 'ssh -i "$(wrapper)"', "ssh; wrapper",
                  "ssh && wrapper", "ssh -i `wrapper`", "ssh\nwrapper", "ssh -i 'open",
                  "FOO=1 ssh", "ssh -i ~someone/key", "ssh -i key*", "ssh " + "x" * 5000):
        configure(value)
        receipt(UNSUPPORTED)

    # ssh starts in the worktree, so no argument may lead back to its files or
    # name a program. ssh reads each of these forms.
    for value in ("-F cfg", "-Fcfg", "-vFcfg", "-F ./cfg", "-F../local/cfg", "-F~/cfg",
                  "-F '~/cfg'", "-F ''", "-F", "-i key", "-ikey", "-4i ./key", "-i none",
                  "-i '%d/key'", "-o IdentityFile=key", "-o 'identityfile = key'",
                  "-o 'UserKnownHostsFile=/a b'", "-o 'ControlPath socket'",
                  "-o IdentityAgent=agent", "-o ProxyCommand=./wrapper",
                  "-oproxycommand=./wrapper", "-o 'ProxyCommand ./wrapper'",
                  "-o ' ProxyCommand=./wrapper'", "-o ProxyCommand=/bin/true",
                  "-o LocalCommand=./wrapper", "-o KnownHostsCommand=./wrapper",
                  "-o PKCS11Provider=./lib.so", "-o SecurityKeyProvider=./lib.so",
                  "-I ./lib.so", "-o XAuthLocation=./wrapper", "-o 'Include cfg'",
                  "-o 'Match exec ./wrapper'", "-S socket", "-E log", "-- -F cfg", "host",
                  "host -F cfg", "-", "-o"):
        configure("ssh " + value)
        receipt(UNSUPPORTED)
        receipt(UNSUPPORTED, environment={"GIT_SSH_COMMAND": "ssh " + value})
    accepted = ["-4vF", "/etc/school", "-Fnone", "-i/key", "-i", "~/key", "-p", "2222",
                "-J", "jump", "-o", "identityfile ~/key", "-o", "UserKnownHostsFile = /hosts",
                "-oIdentityAgent=none", "-o", "ConnectTimeout=5"]
    configure("ssh " + shlex.join(accepted))
    receipt(args=accepted)

    # The repository chooses the address. A user command only gets a plain one.
    unusual = "unusual SSH address; default ssh used"
    for url in ("ssh://%60wrapper%60@fixture.invalid/x", "ssh://$(wrapper)@fixture.invalid/x",
                "a;b@fixture.invalid:x"):
        run("-C", project, "remote", "set-url", "origin", url)
        result = sp.run([binary, "receipt", "--json"], cwd=project, env=env,
                        capture_output=True, timeout=10)
        notes = [c["detail"] for c in json.loads(result.stdout)["checks"]
                 if c["id"] == "ssh_command"]
        assert notes == [unusual] and not (tmp / "forbidden").exists(), (url, notes)
        assert log.read_text().splitlines()[1:7] == SAFE
    for url in ("git@fixture.invalid:~me/$x.git", "ssh://git@fixture.invalid/$x"):
        run("-C", project, "remote", "set-url", "origin", url)
        result = sp.run([binary, "receipt", "--json"], cwd=project, env=env,
                        capture_output=True, timeout=10)
        assert b"ssh_command" not in result.stdout and b"synchronized" in result.stdout
    run("-C", project, "remote", "set-url", "origin", "ssh://fixture.invalid/origin.git")

    # Nor does the repository choose which option syntax Git speaks.
    run("-C", project, "remote", "set-url", "origin", "ssh://fixture.invalid:22/origin.git")
    run("-C", project, "config", "ssh.variant", "tortoiseplink")
    receipt(args=[*accepted, "-o", "SendEnv=GIT_PROTOCOL", "-p", "22"])
    run("-C", project, "config", "--unset", "ssh.variant")
    run("-C", project, "remote", "set-url", "origin", "ssh://fixture.invalid/origin.git")

    # The built-in command is ssh as well, so the port stays an ssh option even when
    # Git is configured for PuTTY. OpenSSH reads -P as a tag and uses the default port.
    port = ["-o", "SendEnv=GIT_PROTOCOL", "-p", "2222"]
    run("-C", project, "remote", "set-url", "origin", "ssh://fixture.invalid:2222/origin.git")
    for command, note in ((None, None), ("plink", UNSUPPORTED), ("ssh -4", None)):
        unset() if command is None else configure(command)
        options = ["-4", *port] if command == "ssh -4" else port
        for variant in ("plink", "putty", "tortoiseplink", "simple", "auto", "ssh"):
            run("config", "--global", "ssh.variant", variant)
            receipt(note, args=options)
            run("config", "--global", "--unset", "ssh.variant")
            run("-C", project, "config", "ssh.variant", variant)
            receipt(note, args=options)
            run("-C", project, "config", "--unset", "ssh.variant")
            receipt(note, args=options, environment={"GIT_SSH_VARIANT": variant})
    configure("ssh " + shlex.join(accepted))
    run("-C", project, "remote", "set-url", "origin", "ssh://fixture.invalid/origin.git")

    # A relative global file or home directory can be the repository itself.
    (project / "planted").write_text("[core]\n\tsshCommand = ssh -i /planted\n")
    with (project / ".git/info/exclude").open("a") as exclude:
        exclude.write("planted\n")
    receipt(IGNORED, environment={"GIT_CONFIG_GLOBAL": "planted"})
    receipt(args=["-i", "/planted"], environment={"GIT_CONFIG_GLOBAL": str(project / "planted")})
    # System configuration is reported rather than silently dropped.
    system = {"GIT_CONFIG_NOSYSTEM": "0", "GIT_CONFIG_SYSTEM": str(project / "planted")}
    receipt(args=accepted, environment=system)
    unset()
    receipt("system SSH command ignored", environment=system)
    receipt("system SSH command ignored", program=tmp / "my keys/ssh",
            environment=dict(system, GIT_SSH=str(tmp / "my keys/ssh")))
    receipt(args=["-i", "/env"], environment=dict(system, GIT_SSH_COMMAND="ssh -i /env"))
    configure("ssh")

    # Repository configuration never applies, with or without a user setting.
    unset()
    configure("wrapper", "--local")
    receipt(IGNORED)
    configure("ssh -i /school")
    receipt(IGNORED, args=["-i", "/school"])
    unset("--local")
    run("-C", project, "config", "extensions.worktreeConfig", "true")
    configure("wrapper", "--worktree")
    receipt(IGNORED, args=["-i", "/school"])
    unset("--worktree")

    # A conditional include in the global file is still the user's setting.
    unset()
    (tmp / "school.inc").write_text("[core]\n\tsshCommand = ssh -i /included\n")
    run("config", "--global", f"includeIf.gitdir:{project}/.path", tmp / "school.inc")
    receipt(args=["-i", "/included"])

    # Environment settings follow Git's precedence.
    receipt(args=["-i", "/env"], environment={"GIT_SSH_COMMAND": "ssh -i /env",
                                             "GIT_SSH": "wrapper"})
    receipt(args=["-i", "/included"], environment={"GIT_SSH": "wrapper"})
    receipt(UNSUPPORTED, environment={"GIT_SSH_COMMAND": "wrapper"})
    (tmp / ".gitconfig").unlink()
    receipt(program=tmp / "my keys/ssh", environment={"GIT_SSH": str(tmp / "my keys/ssh")})
    receipt(UNSUPPORTED, environment={"GIT_SSH": "wrapper"})
    receipt(UNSUPPORTED, environment={"GIT_SSH": "ssh -i no-shell-for-GIT_SSH"})

    # Other transports and offline receipts never consult the setting.
    configure("wrapper", "--local")
    for url, args in ((remote, []), ("ssh://fixture.invalid/origin.git", ["--offline"])):
        run("-C", project, "remote", "set-url", "origin", url)
        result = sp.run([binary, "receipt", "--json", *args], cwd=project, env=env,
                        capture_output=True, timeout=10)
        assert "ssh_command" not in [c["id"] for c in json.loads(result.stdout)["checks"]]
        assert not (tmp / "forbidden").exists()

    print("ok user SSH command honored without prompts, repository and unsafe commands refused")
