"""Inspect a trusted paused worktree without mixing in the caller's repository."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def git(cwd, *args):
    sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=cwd,
           check=True, capture_output=True, timeout=15)


def run(cwd, *args, code=0, **overrides):
    proc = sp.run([binary, *args], cwd=cwd, env={**env, **overrides},
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert proc.returncode == code, (code, proc.returncode)
    if args[0] == "departure":
        for marker in (os.fsencode(root), b"private-", b"secret-note"):
            assert marker not in proc.stdout + proc.stderr
        if code == 64:
            assert not proc.stdout and proc.stderr
        else:
            assert not proc.stderr
    return proc.stdout


def report(cwd, code, *args, **overrides):
    result = json.loads(run(cwd, "departure", "--json", *args, code=code, **overrides))
    assert result["schema"] == 1 and result["exit_code"] == code
    checks = {item["id"]: item["status"] for item in result["checks"]}
    assert checks["live_remote"] == "SKIPPED"
    return checks


with tempfile.TemporaryDirectory(prefix="jalonne-named-") as tmp:
    root = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    clean = root / "clean" / "private-lab"
    dirty = root / "other folder" / "private-lab"
    seed = root / "seed"
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "base")
    for repo in (clean, dirty):
        git(root, "clone", seed, repo)
        run(repo, "pause", "secret-note")
    linked = root / "private-linked"
    git(dirty, "worktree", "add", "--detach", linked)
    run(linked, "pause", "secret-note")
    git(dirty, "commit", "--allow-empty", "-m", "local")
    file = dirty / "private-file"
    file.touch()
    git(dirty, "stash", "push", "--include-untracked")
    file.touch()

    before = run(root, "recent", "--json")
    target = ("--project", "other folder/private-lab")
    assert report(dirty, 0, "--project", "clean/private-lab") == report(clean, 0)
    checks = report(clean, 1, *target)
    assert checks == report(dirty, 1)
    for key in ("current_branch", "stash", "worktrees", "untracked"):
        assert checks[key] == "WARNING"
    assert report(root, 2, "--project", linked.name) == report(linked, 2)
    assert json.loads(run(root, "departure", *target, "--json", code=1))["exit_code"] == 1
    assert b"selected worktree" in run(clean, "departure", *target, code=1)

    for name in ("private-missing", "private-lab", "lab"):
        checks = report(clean, 1, "--project", name)
        assert checks["project"] == "FAIL" and "current_branch" not in checks
    for args in (("--project",), ("--project", ""), ("--project", "--json"),
                 (*target, *target), (*target, "--json", "--json"), (*target, "extra")):
        run(clean, "departure", *args, code=64)

    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        checks = report(clean, 2, *target, **{key: str(clean / ".git")})
        assert checks["project"] == "UNKNOWN" and "current_branch" not in checks

    dirty.rename(root / "moved")
    assert report(clean, 2, *target)["repository"] == "UNKNOWN"
    dirty.symlink_to(clean, target_is_directory=True)
    assert report(clean, 2, *target)["repository"] == "UNKNOWN"
    dirty.unlink()
    dirty.mkdir()
    git(dirty.parent, "init", "-b", "main")
    assert report(clean, 2, *target)["repository"] == "UNKNOWN"
    assert before == run(root, "recent", "--json")
    # A corrupt private history must never redirect a lookup to the caller.
    db = root / ".local/state/jarvis/sessions.v1"
    db.write_bytes(b"invalid")
    trace = root / "git-trace"
    broken = report(clean, 2, "--project", "clean/private-lab", GIT_TRACE2_EVENT=str(trace))
    assert broken["project"] == "UNKNOWN" and "current_branch" not in broken
    assert not trace.exists()
    print("named departure checks passed")
