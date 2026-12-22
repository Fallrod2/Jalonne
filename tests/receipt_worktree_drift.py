"""A live receipt rejects worktree changes made during its remote query."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
private = (b"PRIVATE_NOTE_MARKER", b"PRIVATE_CONTENT_MARKER",
           b"PRIVATE_UNTRACKED_PATH_MARKER", b"PRIVATE_GIT_DIAGNOSTIC")
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


shim = """#!/bin/sh
for arg in "$@"; do
    if [ "$arg" = ls-remote ]; then
        printf '%s\\n' query >> "$COUNTER"
        "$REAL_GIT" "$@" || exit $?
        printf '%s\\n' PRIVATE_GIT_DIAGNOSTIC >&2
        case "$DRIFT" in
            stable) exit 0 ;;
            staged)
                printf '%s\\n' PRIVATE_CONTENT_MARKER > "$REPO/tracked"
                exec "$REAL_GIT" -C "$REPO" add -- tracked ;;
            modified)
                printf '%s\\n' PRIVATE_CONTENT_MARKER > "$REPO/tracked" ;;
            untracked)
                printf '%s\\n' PRIVATE_CONTENT_MARKER > "$REPO/PRIVATE_UNTRACKED_PATH_MARKER" ;;
            *) exit 1 ;;
        esac
        exit 0
    fi
done
exec "$REAL_GIT" "$@"
"""


def run(cwd, *args, code=0, **overrides):
    proc = sp.run(args, cwd=cwd, env={**env, **overrides}, stdin=sp.DEVNULL,
                  stdout=sp.PIPE, stderr=sp.PIPE, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).stdout


def receipt(mode, code):
    counter.write_text("")
    proc = run(repo, binary, "receipt", "--json", code=code, DRIFT=mode)
    assert counter.read_text().splitlines() == ["query"]
    assert not proc.stderr and os.fsencode(root) not in proc.stdout
    for marker in private:
        assert marker not in proc.stdout + proc.stderr
    data = json.loads(proc.stdout)
    assert data["schema"] == 1 and data["exit_code"] == code
    return data


with tempfile.TemporaryDirectory(prefix="jalonne-receipt-worktree-drift-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    seed, remote, repo = root / "seed", root / "remote.git", root / "work"
    helper, counter = root / "git", root / "counter"
    env = dict(PATH=str(root) + os.pathsep + os.environ["PATH"], HOME=str(root),
               REAL_GIT=real_git, REPO=str(repo), COUNTER=str(counter), DRIFT="stable",
               XDG_STATE_HOME=str(root / "state"), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    helper.write_text(shim)
    helper.chmod(0o700)

    git(root, "init", "-b", "main", seed)
    (seed / "tracked").write_text("baseline\n")
    git(seed, "add", "tracked")
    git(seed, "commit", "-m", "baseline")
    git(root, "clone", "--bare", seed, remote)
    git(root, "clone", remote, repo)
    run(repo, binary, "pause", "PRIVATE_NOTE_MARKER")

    stable = receipt("stable", 0)
    stable_checks = stable["checks"]
    assert "snapshot" not in {check["id"] for check in stable_checks}
    statuses = {check["id"]: check["status"] for check in stable_checks}
    assert all(statuses[key] == "PASS" for key in ("staged", "unstaged", "untracked"))

    for mode in ("staged", "modified", "untracked"):
        drifted = receipt(mode, 2)
        snapshot, = [check for check in drifted["checks"] if check["id"] == "snapshot"]
        assert snapshot["status"] == "UNKNOWN"
        assert [check for check in drifted["checks"] if check["id"] != "snapshot"] == stable_checks
        git(repo, "reset", "--hard", "HEAD")
        git(repo, "clean", "-fd")

    print("ok live receipt rejects staged, modified and untracked drift")
