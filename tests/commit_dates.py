"""Commit dates that go backwards must not change what departure finds published."""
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

TIMEOUT = "Git check timed out, see JALONNE_GIT_TIMEOUT"
UNCACHED = ("WARNING", "recorded submodule commit not found on a cached remote branch")
# The later commits come from a correct clock, or from one that is years behind.
ORDERS = {"backward": 1_600_000_000, "ordinary": 1_790_000_100}

# Log every call. The confirmation is the only rev-list that starts from the cached refs,
# so it has no --not, or has it after them. FAULT applies to it alone.
SHIM = r'''#!/bin/sh
echo "$*" >> "$CALLS"
case "$* " in
*" rev-list -1 "*) ;;
*" rev-list --glob="*|*" rev-list --exclude="*|*" rev-list --remotes "*)
    case "$FAULT" in
    stall) exec sleep 30 ;;
    kill) kill -9 $$ ;;
    fail) "$REAL_GIT" "$@"; exit 3 ;;
    warn) echo "warning: ignoring broken ref refs/remotes/origin/x" >&2 ;;
    cut) "$REAL_GIT" "$@"; printf 0123; exit 0 ;;
    esac ;;
esac
exec "$REAL_GIT" "$@"
'''


def git(cwd, *args, date=None):
    stamp = {} if date is None else {"GIT_COMMITTER_DATE": f"{date} +0000"}
    return sp.run([real, *map(str, args)], cwd=cwd, env={**env, **stamp}, check=True,
                  capture_output=True, timeout=30).stdout.decode().strip()


def commits(cwd, first, count):
    for number in range(count):
        git(cwd, "commit", "-q", "--allow-empty", "-m", "x", date=first + number)


def departure(cwd, code, fault=""):
    calls.write_text("")
    extra = {"FAULT": fault, "JALONNE_GIT_TIMEOUT": "1" if fault == "stall" else "20"}
    proc = sp.run([binary, "departure", "--json"], cwd=cwd, env={**env, **extra},
                  stdin=sp.DEVNULL, capture_output=True, timeout=60)
    assert proc.returncode == code and not proc.stderr, (code, fault, proc)
    return {row["id"]: (row["status"], row["detail"]) for row in json.loads(proc.stdout)["checks"]}


def walks():
    return [line.split(" rev-list ", 1)[1] for line in calls.read_text().splitlines()
            if " rev-list " in line]


def tags(outside, total=1):
    return ("WARNING" if outside else "PASS",
            f"{total} total, {outside} outside cached remote branches, 0 without a commit")


def others(missing, elsewhere=0):
    return ("UNKNOWN" if missing else "PASS",
            f"{missing + elsewhere} total, 0 ahead or divergent, 0 behind, {missing} without "
            "cached upstream" + (f", {elsewhere} on a cached remote branch" if elsewhere else ""))


def project(name, later):
    """Three commits, then eight later ones, all on the cached origin/main."""
    repo = root / name
    git(root, "init", "-q", "-b", "main", repo)
    git(repo, "remote", "add", "origin", "https://example.invalid/p.git")
    commits(repo, 1_790_000_001, 3)
    git(repo, "tag", "hand-in")
    git(repo, "branch", "old")
    commits(repo, later, 8)
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "branch", "-q", "-u", "origin/main")
    return repo


def published(order, repo):
    found = departure(repo, 0)
    assert found["tags"] == tags(0) and found["other_branches"] == others(0, 1), (order, found)
    # Nothing listed, nothing confirmed.
    assert len(walks()) == (2 if order == "ordinary" else 4), (order, walks())
    git(repo, "switch", "-q", "--detach", "hand-in")
    found = departure(repo, 2)
    assert found["current_branch"] == (
        "UNKNOWN", "detached HEAD, commits on a cached remote branch"), (order, found)
    assert found["tags"] == tags(0), (order, found)
    git(repo, "switch", "-q", "old")
    found = departure(repo, 0)
    assert found["current_branch"] == ("PASS", "commits on a cached remote branch"), found
    git(repo, "switch", "-q", "main")


def unpublished(order, repo):
    """A second branch and tag leave the published history before its last commits."""
    git(repo, "switch", "-q", "-c", "side", "hand-in")
    commits(repo, 1_500_000_000 if order == "backward" else 1_795_000_000, 2)
    git(repo, "tag", "local")
    git(repo, "switch", "-q", "main")
    found = departure(repo, 2)
    assert found["tags"] == tags(1, 2) and found["other_branches"] == others(1, 1), (order, found)
    assert len(walks()) == 4, walks()
    git(repo, "switch", "-q", "--detach", "side")
    found = departure(repo, 2)
    assert found["current_branch"] == (
        "UNKNOWN", "detached HEAD, commits on a local branch but no cached remote branch"), found
    git(repo, "switch", "-q", "main")
    git(repo, "tag", "-d", "local")
    git(repo, "branch", "-q", "-D", "side")


def local_refs(order, repo):
    """What holds a detached commit here is confirmed in the same way."""
    tip = git(repo, "rev-parse", "origin/main")
    git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "hand-in~2"))
    git(repo, "branch", "-q", "-D", "old")
    git(repo, "tag", "-d", "hand-in")
    git(repo, "switch", "-q", "--detach", "main~8")
    held = "detached HEAD, commits on a local {} but no {}branch"
    found = departure(repo, 2)
    assert found["current_branch"] == ("UNKNOWN", held.format("branch", "cached remote ")), found
    git(repo, "tag", "later", tip)
    git(repo, "branch", "-q", "-D", "main")
    found = departure(repo, 2)
    assert found["current_branch"] == ("UNKNOWN", held.format("tag", "")), (order, found)
    git(repo, "tag", "-d", "later")
    found = departure(repo, 2)
    assert found["current_branch"] == ("UNKNOWN", "detached HEAD, commits on no branch"), found


def remotes(order, repo):
    """Only a counted remote confirms, and a folder is still named as one."""
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    git(repo, "update-ref", "refs/remotes/origin/base", "hand-in~2")
    git(repo, "remote", "add", "here", ".")
    git(repo, "update-ref", "refs/remotes/here/main", "main")
    found = departure(repo, 2)
    assert found["tags"] == tags(1), (order, found)
    assert found["other_branches"] == others(1), (order, found)
    git(repo, "switch", "-q", "--detach", "hand-in")
    found = departure(repo, 2)
    assert found["current_branch"][1].startswith("detached HEAD, commits on a local branch"), found
    git(repo, "switch", "-q", "main")
    git(repo, "remote", "add", "disk", root / "elsewhere")
    git(repo, "update-ref", "refs/remotes/disk/main", "main")
    found = departure(repo, 0)
    assert found["tags"] == tags(0) and found["other_branches"] == others(0, 1), (order, found)
    assert found["other_remotes"] == (
        "SKIPPED", "1 only on a local path, commits may exist only on this machine"), found
    # Once a hosted remote holds them too, no such row is left.
    git(repo, "remote", "add", "fork", "https://example.invalid/f.git")
    git(repo, "update-ref", "refs/remotes/fork/main", "main")
    found = departure(repo, 0)
    assert found["tags"] == tags(0) and found["other_branches"] == others(0, 1), (order, found)
    assert "other_remotes" not in found, (order, found)


def submodule(order, repo):
    top = root / f"top-{order}"
    git(root, "init", "-q", "-b", "main", top)
    git(root, "clone", "-q", repo, top / "mod")
    mod = top / "mod"
    git(mod, "remote", "set-url", "origin", "https://example.invalid/p.git")
    (top / ".gitmodules").write_text(
        '[submodule "mod"]\n\tpath = mod\n\turl = https://example.invalid/p.git\n')
    git(top, "add", ".gitmodules")

    def record(commit):
        git(mod, "checkout", "-q", commit)
        git(top, "update-index", "--add", "--cacheinfo",
            f"160000,{git(mod, 'rev-parse', 'HEAD')},mod")
        git(top, "commit", "-q", "-m", "x")
    record("hand-in")
    git(mod, "update-ref", "-d", "refs/remotes/origin/old")
    found = departure(top, 2)
    assert "submodule_uncached" not in found, (order, found)
    if order == "backward":
        for fault in ("stall", "kill", "fail", "warn", "cut"):
            found = departure(top, 2, fault)
            assert found["submodule_uncached"][0] == "UNKNOWN", (fault, found)
            assert fault != "stall" or found["submodule_uncached"][1] == TIMEOUT, found
    commits(mod, 1_500_000_000 if order == "backward" else 1_795_000_000, 1)
    record("HEAD")
    assert departure(top, 2)["submodule_uncached"] == UNCACHED, order


def faults(repo):
    """Without a complete confirmation every alert stays, and a stalled Git is asked once."""
    for fault in ("stall", "kill", "fail", "warn", "cut"):
        found = departure(repo, 2, fault)
        assert found["tags"] == tags(1) and found["other_branches"] == others(1), (fault, found)
        assert len(walks()) == 3, (fault, walks())
    git(repo, "switch", "-q", "--detach", "hand-in")
    for fault in ("stall", "kill", "fail", "warn", "cut"):
        found = departure(repo, 2, fault)
        assert found["tags"] == tags(1), (fault, found)
        status, detail = found["current_branch"]
        assert status == "UNKNOWN" and "commits on" not in detail, (fault, found)
    git(repo, "switch", "-q", "main")


def many(repo):
    """The number of walks does not follow the number of listed tips."""
    for number in range(40):
        tip = git(repo, "commit-tree", "-p", f"HEAD~{number % 8}", "-m", str(number), "HEAD^{tree}",
                  date=1_500_000_000 + number)
        git(repo, "update-ref", f"refs/heads/b{number}", tip)
        git(repo, "update-ref", f"refs/tags/t{number}", tip)
    found = departure(repo, 2)
    assert found["tags"] == tags(40, 41) and found["other_branches"] == others(40, 1), found
    assert len(walks()) == 4, walks()


with tempfile.TemporaryDirectory(prefix="jalonne-dates-") as temporary:
    root = Path(temporary).resolve()
    real = shutil.which("git")
    tools, calls = root / "tools", root / "calls"
    (root / "home").mkdir()
    tools.mkdir()
    (tools / "git").write_text(SHIM)
    (tools / "git").chmod(0o700)
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(HOME=str(root / "home"), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_AUTHOR_NAME="Student", GIT_AUTHOR_EMAIL="student@example.invalid",
               GIT_COMMITTER_NAME="Student", GIT_COMMITTER_EMAIL="student@example.invalid",
               PATH=f"{tools}{os.pathsep}{os.environ['PATH']}", REAL_GIT=real, CALLS=str(calls),
               FAULT="", LC_ALL="C")
    for order, later in ORDERS.items():
        repo = project(order, later)
        published(order, repo)
        submodule(order, repo)
        unpublished(order, repo)
        if order == "backward":
            faults(repo)
            many(repo)
            repo = project("again", later)
        remotes(order, repo)
        repo = project(f"local-{order}", later)
        local_refs(order, repo)
        print("ok", order, "commit dates")
