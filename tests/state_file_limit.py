"""State replacement survives a process file-size limit without partial files."""
import json
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
import tempfile

try:
    import resource
except ImportError:
    resource = None

binary = Path(sys.argv[1]).resolve()
marker = "PRIVATE_FILE_LIMIT_MARKER"
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def unsupported():
    return (resource is None or not hasattr(resource, "RLIMIT_FSIZE") or
            not hasattr(resource, "RLIM_INFINITY") or not hasattr(signal, "SIGXFSZ"))


if unsupported():
    print("skip state file limits (RLIMIT_FSIZE or SIGXFSZ unavailable)")
    raise SystemExit(0)

_, hard_limit = resource.getrlimit(resource.RLIMIT_FSIZE)
if hard_limit != resource.RLIM_INFINITY and hard_limit < 1:
    print("skip state file limits (hard limit below test minimum)")
    raise SystemExit(0)


def run(cwd, *args, code=0, limited=False):
    def set_limit():
        signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
        resource.setrlimit(resource.RLIMIT_FSIZE, (1, hard_limit))

    # GCC's coverage runtime cannot update its profile files under this
    # deliberate limit. Keep its diagnostics separate so stderr is still
    # checked for unexpected output from Jalonne itself.
    child_env = dict(env, GCOV_ERROR_FILE=os.devnull) if limited else env
    proc = sp.run(args, cwd=cwd, env=child_env, stdin=sp.DEVNULL,
                  stdout=sp.PIPE, stderr=sp.PIPE, timeout=15,
                  preexec_fn=set_limit if limited else None,
                  restore_signals=not limited)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc


def git(cwd, *args):
    run(cwd, "git", "-c", "maintenance.auto=false", *args).check_returncode()


with tempfile.TemporaryDirectory(prefix="jalonne-file-limit-") as directory:
    home = Path(directory).resolve()
    state = home / "state" / "jarvis"
    saved = home / "saved"
    old_root, old_project = home / "old-root", home / "old-root" / "old-project"
    new_root, new_project = home / "new-root", home / "new-root" / marker
    env = dict(PATH=os.environ["PATH"], HOME=str(home),
               XDG_STATE_HOME=str(state.parent), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

    git(home, "init", "-b", "main", saved)
    git(saved, "commit", "--allow-empty", "-m", "fixture")
    initial_pause = run(saved, binary, "pause", "original note", "--json")
    assert json.loads(initial_pause.stdout)["schema"] == 1
    sessions = state / "sessions.v1"
    sessions_before = sessions.read_bytes()

    failed_pause = run(saved, binary, "pause", marker, "--json", code=2, limited=True)
    pause_error = json.loads(failed_pause.stdout)
    assert set(pause_error) == {"schema", "error", "error_code"} and pause_error["schema"] == 1
    assert pause_error["error_code"] == "no_space"
    assert pause_error["error"] == ("Cannot save private history. No space left, or a disk "
                                    "quota or file size limit was reached.")
    assert not failed_pause.stderr and marker.encode() not in failed_pause.stdout
    assert sessions.read_bytes() == sessions_before
    resumed = run(home, binary, "resume", "--json")
    assert json.loads(resumed.stdout)["session"]["note"] == "original note"
    assert not list(state.glob(".sessions.*"))

    git(home, "init", "-b", "main", old_project)
    git(home, "init", "-b", "main", new_project)
    initial_scan = run(home, binary, "scan", old_root, "--json")
    old_index = json.loads(initial_scan.stdout)
    assert old_index["projects"] == [str(old_project)]
    projects = state / "projects.v1"
    projects_before = projects.read_bytes()

    failed_scan = run(home, binary, "scan", new_root, "--json", code=2, limited=True)
    assert json.loads(failed_scan.stdout) == {
        "schema": 1, "error": "index unavailable", "error_code": "no_space"}
    assert marker.encode() not in failed_scan.stdout + failed_scan.stderr
    assert b"Cannot write projects.v1" in failed_scan.stderr
    assert projects.read_bytes() == projects_before
    assert json.loads(run(home, binary, "find", "--json").stdout) == old_index
    assert not list(state.glob(".projects.*"))

    print("ok file limits preserve session and project state")
