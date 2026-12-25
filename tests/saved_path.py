"""Say what is at the saved path of an unavailable project, and what to do next."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

ABSENT = "Nothing exists at the saved path. "
PRESENT = "The path exists, but cannot be opened as the saved repository."
CLOSED = "The path exists, but its folder cannot be opened."
UNSURE = "The saved path cannot be checked, so it may still exist."
SWEEP = "Worktree unavailable: j resume N says what is at the saved path and what to do next.\n"


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout.decode()


def check(expected, code=1):
    before = history.read_bytes()
    text = run(home, binary, "resume", code=code)
    assert "Warning  Saved worktree unavailable.\n" in text, text
    assert [line for line in (ABSENT, PRESENT, CLOSED, UNSURE) if line in text] == [expected], text
    assert "private note" in text and "kept." in text, text
    if "forget" in text:
        assert text.index("j pause there") < text.index("then forget"), text
    assert ("forget" in text) == (expected == ABSENT), text
    report = json.loads(run(home, binary, "resume", "--json", code=code))
    assert report["current"] is None and report["changed"] is None, report
    assert not {"error", "error_code"} & set(report), report
    swept = run(home, binary, "sweep", code=2)
    assert swept.count(SWEEP) == 1 and "forget" not in swept, swept
    row = json.loads(run(home, binary, "sweep", "--json", code=2))["projects"][0]
    assert row["status"] == "UNKNOWN" and row["current"] is None, row
    left = run(home, binary, "departure", "--project", "work", code=2)
    assert "Run j resume --project with the same name for the next step" in left, left
    checks = json.loads(run(home, binary, "departure", "--project", "work", "--json", code=2))
    assert [c["detail"] for c in checks["checks"] if c["id"] == "repository"] == \
        ["saved worktree unavailable"], checks
    assert history.read_bytes() == before
    return text


with tempfile.TemporaryDirectory(prefix="jalonne-saved-path-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_STATE_HOME=str(home / "state"),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    history = home / "state/jarvis/sessions.v1"
    parent = home / "disk"
    repo = parent / "work"
    run(home, "git", "init", "-q", "-b", "main", repo)
    run(repo, "git", "commit", "-q", "--allow-empty", "-m", "base")
    run(repo, binary, "pause", "private note")
    assert SWEEP not in run(home, binary, "sweep", code=2) # No upstream, but available.

    repo.rename(home / "moved")
    assert "The saved note is kept." in check(ABSENT)
    parent.rename(home / "unmounted")
    check(ABSENT)
    parent.touch()
    check(ABSENT)
    parent.unlink()
    (home / "unmounted").rename(parent)
    (home / "moved").rename(repo)

    (repo / ".git").rename(home / "hidden")
    check(PRESENT)
    (repo / ".git").mkdir() # Git refuses this one itself, for a reason it did not give.
    text = run(home, binary, "resume", code=2)
    assert "Warning  Saved worktree unavailable.\nNext     Run j doctor in that folder." in text, text
    assert SWEEP not in run(home, binary, "sweep", code=2)
    (repo / ".git").rmdir()
    (home / "hidden").rename(repo / ".git")
    # Another name for the same folder is not the saved path.
    parent.rename(home / "elsewhere")
    parent.symlink_to(home / "elsewhere")
    check(PRESENT)
    parent.unlink()
    (home / "elsewhere").rename(parent)

    # Permission bits do not restrict root.
    if os.geteuid():
        parent.chmod(0)
        try:
            check(UNSURE, code=2)
        finally:
            parent.chmod(0o700)
        repo.chmod(0)
        try:
            check(CLOSED, code=2)
        finally:
            repo.chmod(0o700)
    run(home, binary, "resume")

    run(repo, binary, "pause")
    repo.rename(home / "moved")
    text = run(home, binary, "resume", code=1)
    assert "This saved entry is kept." in text and "note" not in text, text
    print("ok an absent saved path, a folder without its repository and an unreadable one differ")
