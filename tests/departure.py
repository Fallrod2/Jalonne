"""Departure checks with isolated Git configuration and a disposable remote."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def git(*args):
    # Fixture writers must finish before the byte-for-byte comparison starts.
    # Limit this setting to setup commands so the binary sees normal Git defaults.
    sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=repo,
           check=True, capture_output=True, timeout=15)


def files():
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not p.is_symlink()}


def check(code, cwd=None, **expected):
    before = files()
    proc = sp.run([binary, "departure", "--json"], env=env, cwd=cwd or repo,
                  capture_output=True, timeout=15)
    after = files()
    if after != before:
        # Distinguish metadata churn from worktree writes without logging paths or bytes.
        changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
        metadata = sum(p.parts[:2] == ("repo", ".git") for p in changed)
        raise AssertionError(f"changed files in Git metadata {metadata}, elsewhere {len(changed) - metadata}")
    assert b"private-marker" not in proc.stdout and not proc.stderr
    report = json.loads(proc.stdout)
    assert proc.returncode == report["exit_code"] == code, report
    checks = {c["id"]: c["status"] for c in report["checks"]}
    assert checks["live_remote"] == "SKIPPED"
    for key, state in expected.items():
        assert checks[key] == state, report
    print("departure", expected)


with tempfile.TemporaryDirectory(prefix="jarvis-departure-") as home:
    root = Path(home).resolve()
    repo = root / "repo"
    repo.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    check(2, repository="UNKNOWN")
    git("init", "-b", "main")
    check(2, current_branch="UNKNOWN")
    marker = repo / "private-marker"
    marker.write_text("base\n")
    git("add", ".")
    git("commit", "-m", "base")
    check(2, current_branch="UNKNOWN")
    git("clone", "--bare", ".", root / "remote.git")
    git("remote", "add", "origin", root / "remote.git")
    git("fetch", "origin")
    git("branch", "--set-upstream-to=origin/main")
    (root / "remote.git").rename(root / "disconnected.git")
    check(0, current_branch="PASS", other_branches="PASS", stash="PASS", worktrees="PASS")
    plain = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True, timeout=15)
    assert plain.returncode == 0 and b"cached refs may be stale" in plain.stdout
    usage = sp.run([binary, "departure", "--push"], env=env, cwd=repo,
                   capture_output=True, timeout=15)
    assert usage.returncode == 64 and not usage.stdout
    git("config", "filter.example.clean", "touch SHOULD_NOT_RUN")
    check(2, modified="UNKNOWN")
    git("config", "--unset", "filter.example.clean")
    git("switch", "--detach")
    check(2, current_branch="UNKNOWN")
    git("switch", "main")
    marker.write_text("draft\n")
    check(1, modified="WARNING")
    git("add", "private-marker")
    check(1, staged="WARNING")
    marker.write_text("revised draft\n")
    check(1, staged="WARNING", modified="WARNING")
    git("stash", "push", "-m", "private-marker")
    check(1, stash="WARNING")
    git("stash", "drop")
    git("worktree", "add", "--detach", root / "linked")
    check(1, worktrees="WARNING")
    git("worktree", "remove", root / "linked")
    git("switch", "-c", "private-marker", "--no-track")
    check(2, current_branch="UNKNOWN")
    marker.write_text("side\n")
    git("commit", "-am", "side")
    git("switch", "main")
    check(2, other_branches="UNKNOWN")
    git("branch", "--set-upstream-to=origin/main", "private-marker")
    check(1, current_branch="PASS", other_branches="WARNING")
    marker.write_text("main\n")
    git("commit", "-am", "main")
    check(1, current_branch="WARNING")
    git("update-ref", "refs/remotes/origin/main", "private-marker")
    check(1, current_branch="WARNING", other_branches="PASS")
    conflict = sp.run(["git", "-c", "maintenance.auto=false", "merge", "private-marker"],
                      env=env, cwd=repo, capture_output=True, timeout=15)
    assert conflict.returncode == 1
    nested = repo / "nested"
    nested.mkdir()
    (nested / "new").touch()
    check(1, cwd=nested, conflicts="FAIL", untracked="WARNING")

    # Index flags hide edits from a plain git status.
    git("clone", root / "disconnected.git", root / "flags")
    repo = root / "flags"
    marker, nested = repo / "private-marker", repo / "nested"
    nested.mkdir()
    git("update-index", "--assume-unchanged", "private-marker")
    check(2, modified="UNKNOWN")
    marker.write_text("draft\n")
    check(2, cwd=nested, staged="UNKNOWN", modified="UNKNOWN", untracked="UNKNOWN")
    git("update-index", "--no-assume-unchanged", "private-marker")
    git("restore", "private-marker")
    git("update-index", "--skip-worktree", "private-marker")
    check(0, modified="PASS")
    marker.write_text("draft\n")
    check(1, modified="WARNING")
    marker.unlink()
    check(2, modified="UNKNOWN")
    git("update-index", "--no-skip-worktree", "private-marker")
    git("restore", "private-marker")
    # A sparse checkout leaves files absent on purpose.
    (repo / "outside").mkdir()
    (repo / "outside/file").write_text("base\n")
    git("add", "outside")
    git("commit", "-m", "outside")
    git("push")
    git("sparse-checkout", "set", "--cone", "nested")
    assert not (repo / "outside/file").exists()
    check(0, modified="PASS")
    (repo / "outside").mkdir()
    (repo / "outside/file").write_text("draft\n")
    check(1, modified="WARNING")

    # Submodule pointers count. Edits inside a submodule stay out of scope.
    git("clone", root / "disconnected.git", root / "parent")
    repo = root / "parent"
    git("init", "module")
    git("-C", "module", "commit", "--allow-empty", "-m", "base")
    git("add", "module")
    check(1, staged="WARNING", modified="PASS")
    git("commit", "-m", "module")
    git("push")
    (repo / "module/draft").touch()
    check(0, staged="PASS", modified="PASS", untracked="PASS")
    git("-C", "module", "commit", "--allow-empty", "-m", "advance")
    check(1, staged="PASS", modified="WARNING")
    git("add", "module")
    check(1, staged="WARNING", modified="PASS")
