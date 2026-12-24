"""Inspect a trusted paused worktree without mixing in the caller's repository."""
import json
import os
from pathlib import Path
import shutil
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
    real_git = shutil.which("git")
    assert real_git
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
    dashed = root / "-équipe=a"
    option_named = root / "--json"
    for repo in (dashed, option_named):
        git(root, "clone", seed, repo)
        run(repo, "pause", "secret-note")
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
    assert report(root, 0, "--project=-équipe=a") == report(dashed, 0)
    assert report(root, 0, "--project=--json") == report(option_named, 0)

    for name in ("private-missing", "private-lab", "lab"):
        checks = report(clean, 1, "--project", name)
        assert checks["project"] == "FAIL" and "current_branch" not in checks
    for args in (("--project",), ("--project", ""), ("--project="),
                 ("--project", "--json"), (*target, *target),
                 ("--project=-équipe=a", "--project=-équipe=a"),
                 ("--project=-équipe=a", *target), (*target, "--project=-équipe=a"),
                 (*target, "--json", "--json"), (*target, "extra")):
        run(clean, "departure", *args, code=64)

    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        checks = report(clean, 2, *target, **{key: str(clean / ".git")})
        assert checks["project"] == "UNKNOWN" and "current_branch" not in checks

    # Pinning a saved directory must not reinterpret a relative PATH from that
    # directory. Resolve Git while still in the caller's trusted cwd.
    sentinel_hit = root / "sentinel-hit"
    sentinel = clean / "git"
    sentinel.write_text(f"#!/bin/sh\n: > {str(sentinel_hit)!r}\nexit 99\n")
    sentinel.chmod(0o700)
    with (clean / ".git/info/exclude").open("a") as exclude:
        exclude.write("/git\n")
    relative_path = f".{os.pathsep}{Path(real_git).parent}"
    trusted = report(root, 0, "--project", "clean/private-lab", PATH=relative_path)
    assert trusted["current_branch"] == trusted["stash"] == trusted["worktrees"] == "PASS"
    assert not sentinel_hit.exists()
    sentinel.unlink()

    # Replace the selected checkout after its initial snapshot but before the
    # remaining Git observations. A result assembled from two repositories
    # must be incomplete, even when both individual snapshots look clean.
    replacement = root / "replacement"
    parked = root / "parked-clean"
    git(root, "clone", seed, replacement)
    git(replacement, "branch", "private-replacement")
    replacement_marker = replacement / "private-replacement-file"
    replacement_marker.touch()
    git(replacement, "stash", "push", "--include-untracked")
    replacement_linked = root / "private-replacement-linked"
    git(replacement, "worktree", "add", "--detach", replacement_linked)
    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    swap_done = root / "swap-done"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import os\n"
        "from pathlib import Path\n"
        "import sys\n"
        f"target = Path({str(clean)!r})\n"
        f"replacement = Path({str(replacement)!r})\n"
        f"parked = Path({str(parked)!r})\n"
        f"done = Path({str(swap_done)!r})\n"
        "if 'for-each-ref' in sys.argv and not done.exists():\n"
        "    target.rename(parked)\n"
        "    replacement.rename(target)\n"
        "    done.write_text('1')\n"
        f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    drift = report(dirty, 2, "--project", "clean/private-lab",
                   PATH=f"{wrapper_dir}{os.pathsep}{env['PATH']}")
    assert swap_done.exists()
    assert drift["repository"] == "UNKNOWN"
    for key in ("staged", "modified", "untracked", "conflicts", "current_branch",
                "other_branches", "stash", "worktrees"):
        assert drift[key] == "PASS", (key, drift)
    clean.rename(replacement)
    parked.rename(clean)

    # Rewriting a linked worktree's .git file in place keeps its inode while
    # later Git children read a clean twin instead of the unpushed commit.
    source = root / "gitfile-source"
    gitfile_lab = root / "private-gitfile"
    git(root, "clone", seed, source)
    git(source, "worktree", "add", "--track", "-b", "topic", gitfile_lab, "origin/main")
    git(gitfile_lab, "commit", "--allow-empty", "-m", "unpushed")
    twin_remote = root / "twin-remote"
    twin = root / "twin"
    twin_linked = root / "twin-linked"
    git(root, "init", "--bare", "-b", "main", twin_remote)
    git(gitfile_lab, "push", twin_remote, "topic")
    git(root, "clone", "--no-checkout", twin_remote, twin)
    git(twin, "worktree", "add", "--track", "-b", "topic", twin_linked, "origin/topic")
    run(gitfile_lab, "pause", "secret-note")
    stable = report(root, 1, "--project", gitfile_lab.name)
    assert stable["current_branch"] == "WARNING" and "repository" not in stable
    marker = gitfile_lab / ".git"
    original, inode = marker.read_bytes(), marker.stat().st_ino
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "from pathlib import Path\n"
        "import subprocess\n"
        "import sys\n"
        f"code = subprocess.run([{real_git!r}, *sys.argv[1:]]).returncode\n"
        "if 'status' in sys.argv:\n"
        f"    Path({str(marker)!r}).write_bytes(Path({str(twin_linked / '.git')!r}).read_bytes())\n"
        "sys.exit(code)\n"
    )
    drift = report(root, 2, "--project", gitfile_lab.name,
                   PATH=f"{wrapper_dir}{os.pathsep}{env['PATH']}")
    assert drift["repository"] == "UNKNOWN" and drift["current_branch"] == "PASS"
    assert marker.stat().st_ino == inode and marker.read_bytes() != original
    run(root, "forget", "--project", gitfile_lab.name)
    assert before == run(root, "recent", "--json")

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
