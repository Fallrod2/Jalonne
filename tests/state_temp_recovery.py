"""Keep state writes available when old PID-named temporaries remain."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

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
