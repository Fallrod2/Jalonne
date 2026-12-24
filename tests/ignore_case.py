"""Keep new files visible when core.ignoreCase contradicts the filesystem."""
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


def git(cwd, *args):
    return sp.run(["git", "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  check=True, capture_output=True, timeout=15).stdout


def inspect(cwd, *args):
    proc = sp.run([binary, *args, "--json"], cwd=cwd, env=env, capture_output=True, timeout=30)
    assert not proc.stderr, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def untracked(cwd, *args):
    code, report = inspect(cwd, *args)
    status = {c["id"]: c["status"] for c in report["checks"]}["untracked"]
    assert code == (status == "WARNING"), report
    return status


def expect(status, count, label):
    """Compare both current-directory scans and the pinned saved-worktree scans."""
    for cwd in repo, repo / "src":
        assert untracked(cwd, "departure") == status, (label, cwd.name)
        assert untracked(cwd, "receipt") == status, (label, cwd.name)
    assert untracked(tmp, "departure", "--project", "repo") == status, label
    code, report = inspect(tmp, "sweep")
    row = report["projects"][0]
    assert code == bool(count) and row["status"] == ("REVIEW" if count else "CLEAN"), (label, row)
    assert row["current"]["untracked"] == count, (label, row)
    print("ok", label)


with tempfile.TemporaryDirectory(prefix="jarvis-case-") as directory:
    tmp = Path(directory).resolve()
    config = tmp / "gitconfig"
    config.touch()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=str(config),
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    source, remote, repo = tmp / "source", tmp / "remote.git", tmp / "repo"
    git(tmp, "init", "-b", "main", source)
    (source / "src").mkdir()
    (source / "notes.c").write_text("base\n")
    (source / "src" / "main.c").write_text("base\n")
    git(source, "add", ".")
    git(source, "commit", "-m", "base")
    git(tmp, "clone", "--bare", source, remote)
    # A gitfile lets the last Linux case give .git a second name.
    git(tmp, "clone", "--separate-git-dir", tmp / "metadata", remote, repo)
    sp.run([binary, "pause"], cwd=repo, env=env, check=True, capture_output=True, timeout=15)
    expect("PASS", 0, "clean checkout")

    if (repo / ".GIT").exists():
        # Default macOS volumes: another spelling opens the same tracked file.
        assert git(repo, "config", "--type=bool", "core.ignoreCase") == b"true\n"
        (repo / "notes.c").rename(repo / "Notes.c")
        (repo / "src" / "main.c").rename(repo / "src" / "Main.c")
        expect("PASS", 0, "case-only renames on a case-insensitive filesystem")
        (repo / "new.c").touch()
        expect("WARNING", 1, "new file on a case-insensitive filesystem")
        sys.exit()

    (repo / "Notes.c").write_text("draft\n")
    (repo / "src" / "Main.c").write_text("draft\n")
    expect("WARNING", 2, "default setting")
    git(tmp, "config", "--file", config, "core.ignoreCase", "true")
    assert not git(repo, "status", "--porcelain")
    expect("WARNING", 2, "global core.ignoreCase")
    git(repo, "config", "core.ignoreCase", "true")
    expect("WARNING", 2, "repository core.ignoreCase")

    # Git trusts cached directories only once their timestamps are in the past.
    git(repo, "config", "core.untrackedCache", "true")
    git(repo, "config", "status.showUntrackedFiles", "all")
    time.sleep(1.1)
    for _ in range(2):
        git(repo, "status")
    expect("WARNING", 2, "untracked cache written under core.ignoreCase")

    # Another entry named .GIT is not evidence of a case-insensitive filesystem.
    # It is itself a new file.
    (repo / ".GIT").write_bytes((repo / ".git").read_bytes())
    expect("WARNING", 3, "separate .GIT file")
    (repo / ".GIT").unlink()
    (repo / ".GIT").symlink_to(".git")
    expect("WARNING", 3, "symbolic link named .GIT")
    (repo / ".GIT").unlink()

    # Two names for one marker reproduce the probe result of a case-insensitive
    # volume, where Git's setting must stay in effect.
    os.link(repo / ".git", repo / ".GIT")
    expect("PASS", 0, "setting kept when .GIT names the .git entry")
