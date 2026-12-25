"""Verify the shell adapters in temporary homes, without editing shell profiles."""
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, expected=0, extra=None):
    proc = sp.run(args, cwd=home, env={**env, **(extra or {})}, capture_output=True, timeout=15)
    assert proc.returncode == expected, (args, proc)
    return proc.stdout


def fish_history(cmd, prefix, extra):
    """cd - and prevd must undo a jump, whatever cd the user defines."""
    for name in ("older", "start"):
        (home / name).mkdir()
    visit = prefix + 'cd "$HOME/older"; cd "$HOME/start"\n'
    target, start = os.fsencode(repo) + b"\n", os.fsencode(home / "start") + b"\n"
    for back in ("cd -", "prevd"):
        code = visit + f'j go "$QUERY"; and pwd; and {back}; and pwd'
        assert run(*cmd, code, extra=extra) == target + start, back
        assert run(cmd[0], "-i", *cmd[1:], code, extra=extra).endswith(target + start), back
    for refused in ("unknown", "extra words"):
        code = visit + f"j go {refused}; pwd; cd -; pwd"
        assert run(*cmd, code, extra=extra) == start + os.fsencode(home / "older") + b"\n", refused
    # A user's cd runs once per jump. It may print, fail, stay put, end elsewhere
    # or call j again, and the jump must still arrive.
    for body in ('builtin cd $argv', 'builtin cd $argv; false', 'false', 'true',
                 'builtin cd $argv; builtin cd /', 'j go "$QUERY"', 'j go $argv'):
        code = (prefix + f'function cd; echo call >>"$HOME/calls"; {body}; end\n'
                'j go "$QUERY"; and pwd\nbuiltin cd "$HOME"; j go "$QUERY"; and pwd\n'
                'set -q __jalonne_cd; and echo leaked; true')
        (home / "calls").write_bytes(b"")
        assert run(*cmd, code, extra=extra) == target * 2, body
        assert (home / "calls").read_bytes() == b"call\n" * 2, body


def exercise(shell, flags):
    wrapper = run(binary, "init", shell)
    completions = run(binary, "completion", shell)
    for token in (b"go", b"receipt", b"--spec", b"scan", b"--clear", b"doctor", b"sweep",
                  b"init", b"completion", b"--version", b"--json", b"--stdin", b"--keep-note",
                  b"--project", b"--commit", b" -h "):
        assert token in completions, token
    assert b"eval " not in wrapper + completions
    if shell == "zsh":
        # Checked even without Zsh; the runtime cases below need it.
        assert b"_files" in completions
    if not shutil.which(shell):
        if shell == "bash":
            raise RuntimeError("Bash is required for shell integration tests")
        if os.environ.get("JALONNE_REQUIRE_SHELLS") == "1":
            raise RuntimeError(f"{shell} is required when JALONNE_REQUIRE_SHELLS=1")
        print(f"skip shell runtime {shell} (not installed)")
        return
    init = home / "init"
    comp = home / "comp"
    init.write_bytes(wrapper)
    comp.write_bytes(completions)
    prefix = 'source "$HOME/init" || exit 81\n'
    cmd = [shell, *flags, "-c"]
    # Accommodate disposable shell toolchains outside system directories.
    extra = {key: os.environ[key] for key in ("LD_LIBRARY_PATH",) if key in os.environ}
    for path in (init, comp):
        run(shell, *flags, "-n", path, extra=extra)
    assert run(*cmd, prefix + 'j go "$QUERY" && pwd', extra=extra) == os.fsencode(repo) + b"\n"
    assert not (home / "UNEXPECTED").exists()
    assert run(*cmd, prefix + "j go unknown || pwd", extra=extra) == os.fsencode(home) + b"\n"
    run(*cmd, prefix + "j go unknown", expected=1, extra=extra)
    run(*cmd, prefix + "j go extra words", expected=64, extra=extra)
    for tail in ("go --help", "go -h", "find --json", "--version"):
        assert run(*cmd, prefix + "j " + tail, extra=extra) == run(binary, *tail.split())
    if shell == "bash":
        code = ('source "$HOME/comp"\nCOMP_CWORD=2\nCOMP_WORDS=(j receipt --spe)\n'
                '_jarvis_complete\nprintf "%s\\n" "${COMPREPLY[@]}"')
        assert run(*cmd, code, extra=extra) == b"--spec\n"
    elif shell == "zsh":
        # Capture registration without touching the user's completion cache.
        code = 'compdef() { print -r -- "$@" }\nsource "$HOME/comp"'
        assert run(*cmd, code, extra=extra) == b"_jarvis_complete j\n"
        # Stub the completion builtins to see which candidates each position requests.
        code = ('compdef() { }\ncompadd() { print -r -- flags }\n'
                '_files() { print -r -- files "$@" }\nsource "$HOME/comp"\n'
                'words=(${=LINE} "")\nCURRENT=${#words}\n_jarvis_complete')
        for line, expected in (("j", b"flags\n"), ("j go", b"flags\n"), ("j spec", b"flags\n"),
                               ("j scan", b"flags\nfiles -/\n"),
                               ("j spec validate", b"flags\nfiles\n"),
                               ("j spec check", b"flags\nfiles\n"),
                               ("j spec check rules --commit", b"flags\n"),
                               ("j receipt", b"flags\n"),
                               ("j receipt --spec", b"files\n"),
                               ("j receipt --require", b"files\n")):
            assert run(*cmd, code, extra={**extra, "LINE": line}) == expected, line
        # The equals form must leave only the file name for _files to complete.
        code = ('compdef() { : }\ncompadd() { print -r -- flags }\n'
                '_files() { print -r -- "$IPREFIX" "$PREFIX" }\nsource "$HOME/comp"\n'
                'words=(j receipt "$TOKEN")\nCURRENT=3\nPREFIX=$TOKEN\n_jarvis_complete')
        for token, expected in (("--require=M", b"--require= M\n"), ("--spec=M", b"flags\n")):
            assert run(*cmd, code, extra={**extra, "TOKEN": token}) == expected, token
        # Capture the candidates handed to compadd. Zsh applies the prefix match.
        code = ('compdef() { : }\ncompadd() { shift; print -rl -- "$@" }\nsource "$HOME/comp"\n'
                'words=(j receipt --spe)\nCURRENT=3\n_jarvis_complete')
        choices = run(*cmd, code, extra=extra).splitlines()
        assert [word for word in choices if word.startswith(b"--spe")] == [b"--spec"], choices
    else:
        code = 'source "$HOME/comp"\ncomplete -C "j rece"'
        # Recent Fish versions bundle another completion for j, loaded from PATH.
        assert b"receipt" in run(*cmd, code, extra=extra)
        assert b"--spec" in run(*cmd, code.replace("j rece", "j receipt --spe"), extra=extra)
        fish_history(cmd, prefix, extra)
    print("ok shell", shell)


def documented_bash():
    """Follow the Bash setup exactly as written, including macOS's system Bash 3.2."""
    text = (Path(__file__).resolve().parents[1] / "docs/shell.md").read_text()
    section = text.split("\n### Bash\n", 1)[1].split("\n### ", 1)[0]
    commands = "\n".join(line[4:] for line in section.splitlines() if line.startswith("    "))
    # Bash 3.2 can return success from sourcing <(...) without defining anything.
    assert commands and "<(" not in commands, commands
    shell = "/bin/bash" if sys.platform == "darwin" else "bash"
    code = "set -e\n" + commands + "\ntype -t j\ncomplete -p j"
    extra = {key: os.environ[key] for key in ("LD_LIBRARY_PATH",) if key in os.environ}
    # Run twice: the documented commands must also refresh existing files.
    for _ in range(2):
        out = run(shell, "--noprofile", "--norc", "-c", code, extra=extra)
        assert out.startswith(b"function\n") and b"_jarvis_complete" in out, out
    return commands


with tempfile.TemporaryDirectory(prefix="jarvis-shell-") as directory:
    home = Path(directory).resolve()
    root = home / "work spaces"
    repo = root / """quotes ' " $(touch UNEXPECTED) ; * [ ]"""
    (home / "j").symlink_to(binary)
    env = dict(PATH=str(home) + os.pathsep + os.environ["PATH"], HOME=str(home), QUERY=repo.name,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               XDG_STATE_HOME=str(home / "state"))
    run("git", "init", "-b", "main", repo)
    run(binary, "scan", root)
    commands = (
        "dashboard", "scan", "find", "go", "pause",
        "recent", "resume", "forget", "sweep",
        "departure", "receipt", "spec", "doctor",
        "init", "completion",
    )
    for args in [()] + [(cmd,) for cmd in commands] + [
        ("spec", "validate"),
        ("spec", "template"),
        ("spec", "check"),
    ]:
        help_text = run(binary, *args, "--help")
        assert help_text and run(binary, *args, "-h") == help_text, args
        for flags in (("-h", "--json"), ("--json", "-h")):
            assert not run(binary, *args, *flags, expected=64), args
    run(binary, "spec", "unknown", "-h", expected=64)
    for cmd in ("init", "completion"):
        run(binary, cmd, "bad", expected=64)
        run(binary, cmd, "bash", "bad", expected=64)
    bash_commands = documented_bash()
    exercise("bash", ["--noprofile", "--norc"])
    exercise("zsh", ["-f"])
    exercise("fish", ["--no-config"])
    assert not (home / ".bashrc").exists() and not (home / ".zshrc").exists()
    for cmd in ("init", "completion"):
        help_text = run(binary, cmd, "--help")
        assert b"source <(command j init bash)" not in help_text
        assert bash_commands.encode() in b"\n".join(line.strip() for line in help_text.splitlines())
        for example in (b"source <(command j init zsh)",
                        b"command j init fish | source", b"autoload -Uz compinit && compinit"):
            assert example in help_text
