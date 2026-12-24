"""Keep state writes available beside old temporaries, and erase them on forget."""
import fcntl
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


def exec_with_collisions(cwd, prefix, args, first_kind):
    launcher = (
        "import os\n"
        "from pathlib import Path\n"
        "import sys\n"
        "state = Path(sys.argv[1])\n"
        "prefix = sys.argv[2]\n"
        "first = state / f'.{prefix}.{os.getpid()}'\n"
        "second = state / f'.{prefix}.{os.getpid()}.1'\n"
        "outside = state.parent / f'{prefix}-outside'\n"
        "outside.write_text('private-target')\n"
        "if sys.argv[3] == 'file':\n"
        "    first.write_text('private-collision')\n"
        "    first.chmod(0o600)\n"
        "else:\n"
        "    first.mkdir()\n"
        "second.symlink_to(outside)\n"
        "os.execve(sys.argv[4], sys.argv[4:], dict(os.environ))\n"
    )
    proc = sp.Popen((sys.executable, "-c", launcher, str(state), prefix,
                     first_kind, str(binary), *args), cwd=cwd, env=env,
                    stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE)
    stdout, stderr = proc.communicate(timeout=15)
    assert proc.returncode == 0, (args, proc.returncode, stderr)
    first = state / f".{prefix}.{proc.pid}"
    second = state / f".{prefix}.{proc.pid}.1"
    created = state / f".{prefix}.{proc.pid}.2"
    outside = state.parent / f"{prefix}-outside"
    assert first.is_file() if first_kind == "file" else first.is_dir()
    if first_kind == "file":
        assert first.read_text() == "private-collision"
    assert second.is_symlink() and second.readlink() == outside
    assert not created.exists()
    assert outside.read_text() == "private-target"
    for marker in (b"private-collision", b"private-target"):
        assert marker not in stdout + stderr
    return stdout


with tempfile.TemporaryDirectory(prefix="jalonne-state-temp-") as directory:
    home = Path(directory).resolve()
    state = home / "state" / "jarvis"
    state.mkdir(parents=True, mode=0o700)
    repo = home / "saved-worktree"
    scan_root = home / "scan-root"
    project = scan_root / "team" / "project"
    env = dict(PATH=os.environ["PATH"], HOME=str(home),
               XDG_STATE_HOME=str(state.parent), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    run(home, "git", "init", "-b", "main", repo)
    run(home, "git", "init", "-b", "main", project)

    raw = exec_with_collisions(repo, "sessions", ("pause", "recovered", "--json"),
                               "file")
    paused = json.loads(raw)
    assert paused["schema"] == 1 and paused["session"]["note"] == "recovered"
    recent = json.loads(run(home, binary, "recent", "--json"))
    assert recent["schema"] == 1 and len(recent["sessions"]) == 1
    sessions = state / "sessions.v1"
    assert sessions.is_file()
    assert all(marker not in sessions.read_bytes()
               for marker in (b"private-collision", b"private-target"))

    raw = exec_with_collisions(home, "projects", ("scan", str(scan_root), "--json"),
                               "directory")
    scanned = json.loads(raw)
    assert scanned == {"schema": 1, "root": str(scan_root),
                       "projects": [str(project)]}
    found = json.loads(run(home, binary, "find", "--json"))
    assert found == scanned
    projects = state / "projects.v1"
    assert projects.is_file() and b"private-target" not in projects.read_bytes()
    print("ok state writes skip existing PID temporaries without touching them")

    def entries():
        return {p.name for p in state.iterdir()}

    def leftover(name, mode=0o600):
        path = state / name
        path.write_bytes(sessions.read_bytes() if sessions.exists() else b"private-leftover")
        path.chmod(mode)
        return path

    def forget(*args, code=0):
        proc = sp.run((binary, "forget", *args), cwd=home, env=env, stdin=sp.DEVNULL,
                      capture_output=True, timeout=15)
        assert proc.returncode == code, (code, proc.returncode, proc.stderr)
        output = proc.stdout + proc.stderr
        assert b"private-" not in output and os.fsencode(home) not in output
        # Only the fixed pattern, never the name of a real file.
        assert b".sessions" not in output.replace(b" .sessions.* in ", b""), output
        return proc.stdout

    def forget_all(code=0):
        return forget("--all", code=code)

    removed = b"Removed %d saved %s. Worktrees are unchanged.\n"
    erased = b"Also erased %d leftover session %s from interrupted saves.\n"
    run(repo, binary, "forget", "--all")
    for path in list(state.iterdir()):
        if path.name.startswith(".sessions."):
            path.rmdir() if path.is_dir() and not path.is_symlink() else path.unlink()
    run(repo, binary, "pause", "private-note")
    # The project index and its earlier collisions are not session state.
    unrelated = entries() - {"sessions.v1"}

    # Only the names session writers create qualify. Everything else stays.
    others = (".sessions", ".sessions.", ".sessions.0", ".sessions.012", ".sessions.12.",
              ".sessions.12.0", ".sessions.12.01", ".sessions.12.64", ".sessions.12.100",
              ".sessions.12.1.2", ".sessions.12a", ".sessions.12.bak", ".sessions.-12",
              ".sessions-12", "sessions.12", ".projects.12", ".projects.12.1",
              "sessions.v1.bak")
    for name in others:
        leftover(name)
    ours = [leftover(".sessions.12"), leftover(".sessions.12.1"),
            leftover(".sessions.4194304.63"), leftover(".sessions.13", 0o400)]

    # Failed selections and refused history leave temporaries alone.
    for args in (("9",), ("--project", "absent")):
        run(home, binary, "forget", *args, code=1)
    sessions.chmod(0o644)
    forget_all(code=2)
    assert sessions.exists() and all(path.exists() for path in ours)
    sessions.chmod(0o600)

    # Removing one entry erases the same files as removing all, and nothing else.
    out = forget("1")
    assert out == (b"Saved context removed for saved-worktree. Worktrees are unchanged.\n"
                   + erased % (4, b"files"))
    assert entries() == {*unrelated, *others}, entries()
    ours = [leftover(path.name) for path in ours]

    # Removal waits for the writer lock, even with no history file left.
    with (state / ".lock").open("r+b") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX)
        with sp.Popen((binary, "forget", "--all"), cwd=home, env=env, stdin=sp.DEVNULL,
                      stdout=sp.PIPE, stderr=sp.PIPE) as child:
            time.sleep(0.5)
            assert child.poll() is None and all(path.exists() for path in ours)
            fcntl.lockf(lock, fcntl.LOCK_UN)
            out, _ = child.communicate(timeout=10)
    assert child.returncode == 0
    assert out == removed % (0, b"entries") + erased % (4, b"files")
    assert entries() == {*unrelated, *others}, entries()

    # Matching names that are not our own single-link regular files stay, with notice.
    target = home / "outside-target"
    target.write_text("private-target")
    target.chmod(0o600)
    (state / ".sessions.21").symlink_to(target)
    (state / ".sessions.22").mkdir()
    (state / ".sessions.22" / "keep").write_text("private-nested")
    os.mkfifo(state / ".sessions.23", 0o600)
    os.link(target, state / ".sessions.24")
    hostile = {".sessions.21", ".sessions.22", ".sessions.23", ".sessions.24"}
    run(repo, binary, "pause", "private-note")
    leftover(".sessions.25")
    out = forget("--project", "saved-worktree")
    assert out.startswith(b"Saved context removed for ") and erased % (1, b"file") in out
    assert b" in $XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default. " in out, out
    assert b"\nWarning  " in out and out.count(b"\n") == 3, out
    assert entries() == {*unrelated, *others, *hostile}, entries()
    run(repo, binary, "pause", "private-note")
    leftover(".sessions.25")
    out = forget_all()
    done = removed % (1, b"entry") + erased % (1, b"file")
    assert out.startswith(done + b"Warning  ") and out.count(b"\n") == 3, out
    assert entries() == {*unrelated, *others, *hostile}, entries()
    assert (state / ".sessions.21").readlink() == target
    assert (state / ".sessions.22" / "keep").read_text() == "private-nested"
    assert (state / ".sessions.23").is_fifo()
    assert target.read_text() == "private-target" and target.stat().st_nlink == 2
    print("ok forget erases only its own leftover session temporaries under the lock")
