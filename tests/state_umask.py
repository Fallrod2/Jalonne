"""New private state gets exact modes under a restrictive umask."""
import os
from pathlib import Path
import shutil
import stat
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0, mask=0o022):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True,
                  timeout=15, preexec_fn=lambda: os.umask(mask))
    assert proc.returncode == code, (oct(mask), args, proc.returncode, proc.stderr)


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def check(state):
    for directory in (state, state.parent, state.parent.parent):
        assert mode(directory) == 0o700, (directory, oct(mode(directory)))
    for entry in state.iterdir():
        assert mode(entry) == 0o600, (entry, oct(mode(entry)))


with tempfile.TemporaryDirectory(prefix="jalonne-state-umask-") as directory:
    root = Path(directory).resolve()
    repo = root / "repo"
    project = root / "scan-root" / "project"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    run(root, "git", "init", "-b", "main", repo)
    run(root, "git", "init", "-b", "main", project)

    for mask in (0o277, 0o200, 0o100, 0o777):
        # First run pause: it creates ~/.local, ~/.local/state and the state.
        home = root / f"pause-{mask:o}"
        home.mkdir()
        home.chmod(0o755)
        env["HOME"] = str(home)
        state = home / ".local" / "state" / "jarvis"
        run(repo, binary, "pause", "first", mask=mask)
        check(state)
        assert sorted(p.name for p in state.iterdir()) == [".lock", "sessions.v1"]
        run(repo, binary, "pause", "later")
        run(repo, binary, "recent")

        # First run scan leaves no lock, which a later pause must create.
        home = root / f"scan-{mask:o}"
        home.mkdir()
        home.chmod(0o755)
        env["HOME"] = str(home)
        state = home / ".local" / "state" / "jarvis"
        run(root, binary, "scan", project.parent, mask=mask)
        check(state)
        assert [p.name for p in state.iterdir()] == ["projects.v1"]
        run(repo, binary, "pause", "locked", mask=mask)
        check(state)
        run(repo, binary, "pause", "later")

    # The mask applies only while creating state: Git children keep the caller's.
    git = shutil.which("git", path=env["PATH"])
    wrapper = root / "bin" / "git"
    wrapper.parent.mkdir()
    log = root / "masks"
    wrapper.write_text(f"#!/bin/sh\numask >> '{log}'\nexec '{git}' \"$@\"\n")
    wrapper.chmod(0o755)
    path = env["PATH"]
    env["PATH"] = f"{wrapper.parent}:{path}"
    run(repo, binary, "pause", "mask", mask=0o027)
    run(repo, binary, "resume", mask=0o027)
    env["PATH"] = path
    assert {int(line, 8) for line in log.read_text().split()} == {0o27}

    # A directory that already has another mode is refused, never changed.
    state.chmod(0o500)
    run(repo, binary, "pause", code=2, mask=0o277)
    assert mode(state) == 0o500
    state.chmod(0o700)
    assert mode(home) == 0o755
    print("ok new private state gets exact modes under a restrictive umask")
