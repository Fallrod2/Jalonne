"""The hint of a live query that failed, compared with what plain Git does."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess as sp
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

USUAL = "run git ls-remote with this remote to see why, then run receipt again"
SILENT = ("the server or a login helper did not answer in time; check the network and run "
          "git ls-remote with this remote before you raise the limit")
TIMEOUT = "Git check timed out, see JALONNE_GIT_TIMEOUT"
ADDRESS = "ssh://student@private-marker.invalid/lab.git"


def git(*args, code=0, extra={}):
    result = sp.run([real, *map(str, args)], env=dict(env, **extra), cwd=work, stdin=sp.DEVNULL,
                    capture_output=True, text=True, timeout=20)
    assert code is None or result.returncode == code, (args, result.stderr)
    return result.returncode


def receipt(extra={}):
    result = sp.run([binary, "receipt", "--json"], cwd=work, env=dict(env, **extra),
                    stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert not result.stderr and b"marker" not in result.stdout, result
    report = json.loads(result.stdout)
    checks = {c["id"]: c for c in report["checks"]}
    row = checks["remote_commit"]
    assert report["exit_code"] == result.returncode
    return (row["status"], row["detail"], result.returncode), row.get("hint"), checks


def ssh(expected, note, setting=None, scope="--local", extra={}, works=True):
    if setting:
        git("config", scope, "core.sshCommand", setting)
    got, hint, checks = receipt(extra)
    what = setting, scope, extra
    assert got == ("UNKNOWN", "remote unavailable", 2), (what, got)
    found = checks.get("ssh_command", {}).get("detail")
    assert (found or "").startswith(note) and bool(found) == bool(note), (what, found)
    assert (git("ls-remote", "origin", code=None, extra=extra) == 0) == works, what
    if expected is None:
        assert hint == USUAL, (what, hint)
    else:
        assert "it can work because it uses the SSH command" in hint, (what, hint)
        assert "SSH configuration file" in hint, (what, hint)
        assert ("global Git configuration" in hint) == (expected == "global"), (what, hint)
    if setting:
        git("config", scope, "--unset", "core.sshCommand")


with tempfile.TemporaryDirectory(prefix="jarvis-hint-") as directory:
    tmp = Path(directory).resolve()
    work = tmp / "work"
    work.mkdir()
    (tmp / "bin").mkdir()
    real = shutil.which("git")
    env = dict(PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], HOME=str(tmp),
               GIT_CONFIG_NOSYSTEM="1", LC_ALL="C", REAL_GIT=real)
    git("init", "-q", "-b", "main")
    git("-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
        "commit", "-q", "--allow-empty", "-m", "fixture")
    git("clone", "-q", "--bare", work, tmp / "origin.git")
    git("remote", "add", "origin", ADDRESS)

    # The server only accepts one key. The wrapper has the same access.
    (tmp / "bin/ssh").write_text("""#!/bin/sh
if [ -n "$STALL" ]; then exec sleep 300; fi
case " $* " in *marker-key*) exec "$REAL_GIT" upload-pack "$HOME/origin.git" ;; esac
exit 255
""")
    (tmp / "bin/marker-wrapper").write_text('#!/bin/sh\nexec ssh -i marker-key "$@"\n')
    for name in ("ssh", "marker-wrapper"):
        (tmp / "bin" / name).chmod(0o700)
    key, wrapper = "ssh -i /marker-key", str(tmp / "bin/marker-wrapper")

    ssh(None, "", works=False)
    ssh("global", "repository SSH command ignored", key)
    ssh("file", "unsupported SSH command not used", wrapper, scope="--global")
    ssh("file", "unsupported SSH command not used", extra={"GIT_SSH": wrapper})
    ssh("file", "unsupported SSH command not used", extra={"GIT_SSH_COMMAND": wrapper})
    # Plain Git uses this variable too, not the ignored setting.
    ssh(None, "repository SSH command ignored", key, works=False,
        extra={"GIT_SSH_COMMAND": "ssh -i /other"})
    (tmp / "system").write_text(f"[core]\n\tsshCommand = {key}\n")
    ssh("global", "system SSH command ignored",
        extra={"GIT_CONFIG_NOSYSTEM": "0", "GIT_CONFIG_SYSTEM": str(tmp / "system")})
    git("remote", "set-url", "origin", ADDRESS.replace("student", "stu$dent"))
    ssh("file", "unusual SSH address", key, scope="--global")
    git("remote", "set-url", "origin", ADDRESS)
    # The advice leads to a receipt that works, and then no hint is left.
    git("config", "--global", "core.sshCommand", key)
    got, hint, checks = receipt()
    assert got[0] == "PASS" and hint is None and "ssh_command" not in checks, checks
    git("config", "--global", "--unset", "core.sshCommand")
    # An askpass program has no part in this query or in one of a local path.
    ask = {"GIT_ASKPASS": "/marker-ask", "SSH_ASKPASS": "/marker-ask"}
    assert receipt(ask)[1] == USUAL
    git("remote", "set-url", "origin", tmp / "marker-missing")
    assert receipt(ask)[1] == USUAL
    git("remote", "set-url", "origin", ADDRESS)
    print("ok the hint names an SSH command that only plain Git uses")

    # A server that never answers. Nothing here accepts or reads the connection.
    slow = {"JALONNE_GIT_TIMEOUT": "2"}
    got, hint, checks = receipt(dict(slow, STALL="1"))
    assert got == ("UNKNOWN", TIMEOUT, 2) and hint == SILENT, (got, hint)
    # Here the command that receipt leaves out can be the only way to the server.
    git("config", "core.sshCommand", key)
    got, hint, checks = receipt(dict(slow, STALL="1"))
    git("config", "--unset", "core.sshCommand")
    assert got == ("UNKNOWN", TIMEOUT, 2) and "that receipt ignored" in hint, (got, hint)
    exec_path = sp.run([real, "--exec-path"], env=env, capture_output=True, text=True, timeout=20)
    if (Path(exec_path.stdout.strip()) / "git-remote-https").exists():
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(5)
            port = server.getsockname()[1]
            git("remote", "set-url", "origin", f"https://127.0.0.1:{port}/marker.git")
            got, hint, checks = receipt(dict(slow, NO_PROXY="*"))
            assert got == ("UNKNOWN", TIMEOUT, 2) and hint == SILENT, (got, hint)
    else:
        print("skip silent HTTPS server (git-remote-https is not installed)")
    # A local Git call that is too slow has nothing to do with the network.
    git("remote", "set-url", "origin", tmp / "origin.git")
    (tmp / "bin/git").write_text("""#!/bin/sh
for arg in "$@"; do if [ "$arg" = status ]; then exec sleep 300; fi; done
exec "$REAL_GIT" "$@"
""")
    (tmp / "bin/git").chmod(0o700)
    got, hint, checks = receipt(slow)
    assert got[0] == "PASS" and hint is None, (got, hint)
    row = checks["worktree"]
    assert row["detail"] == TIMEOUT.replace("check", "scan") and "hint" not in row, row
    print("ok a silent server gives advice about the network, a slow local call does not")
