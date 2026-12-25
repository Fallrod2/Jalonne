"""A cached ref that a negative refspec excludes from fetches proves nothing."""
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

ALL = "+refs/heads/*:refs/remotes/{}/*"
CACHED = "commits on a cached remote branch"
SHIM = '#!/bin/sh\necho x >> "$CALLS"\nexec "$REAL_GIT" "$@"\n'


def git(cwd, *args):
    return sp.run([real, *map(str, args)], cwd=cwd, env=env, check=True, capture_output=True,
                  timeout=30).stdout.decode().strip()


def commit(cwd):
    git(cwd, "commit", "-q", "--allow-empty", "-m", "x")


def rows(cwd):
    calls.write_text("")
    proc = sp.run([binary, "departure", "--json"], cwd=cwd, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=60)
    assert not proc.stderr, proc
    found = {row["id"]: (row["status"], row["detail"]) for row in json.loads(proc.stdout)["checks"]}
    return proc.returncode, found, calls.read_text().count("x")


def fetches(repo, *values, remote="origin"):
    git(repo, "config", "--replace-all", f"remote.{remote}.fetch", values[0])
    if values[1:]:  # One write for up to 100 values.
        with (repo / ".git/config").open("a") as config:
            config.write(f'[remote "{remote}"]\n')
            config.writelines(f"\tfetch = {value}\n" for value in values[1:])


def deleted_on_server(number, rule, branch):
    """Real pushes and fetches: the server loses the branch and the cached copy stays."""
    server, repo = root / f"server-{number}.git", root / f"clone-{number}"
    git(root, "clone", "-q", "--bare", seed, server)
    git(root, "clone", "-q", server, repo)
    git(repo, "config", "--add", "remote.origin.fetch", rule)
    git(repo, "switch", "-q", "-c", branch)
    commit(repo)
    git(repo, "push", "-q", "-u", "origin", branch)
    git(server, "update-ref", "-d", f"refs/heads/{branch}")
    git(repo, "fetch", "-q", "--prune")
    git(repo, "switch", "-q", "-c", "copy", "--no-track")
    git(repo, "branch", "-q", "-D", branch)
    assert git(repo, "rev-parse", f"origin/{branch}") == git(repo, "rev-parse", "HEAD")
    code, found, _ = rows(repo)
    assert code == 2 and found["current_branch"][0] == "UNKNOWN", (rule, found)
    git(repo, "switch", "-q", "main")
    _, found, _ = rows(repo)
    assert found["other_branches"][0] == "UNKNOWN", (rule, found)
    git(repo, "tag", "hand-in", "copy")
    _, found, _ = rows(repo)
    assert found["tags"][0] == "UNKNOWN" and "1 outside" in found["tags"][1], (rule, found)
    git(repo, "switch", "-q", "--detach", "copy")
    _, found, _ = rows(repo)
    assert found["current_branch"] == ("UNKNOWN", "detached HEAD"), (rule, found)
    # A branch that is still fetched has the commits after all.
    git(repo, "switch", "-q", "copy")
    git(repo, "push", "-q", "origin", "copy:merged")
    code, found, _ = rows(repo)
    assert code == 0 and found["current_branch"] == ("PASS", CACHED), (rule, found)
    assert found["tags"][0] == "PASS", (rule, found)


def mapping():
    """The refs that each exclusion freezes. refs holds the only copy of the commits."""
    repo = root / "mapping"
    git(root, "clone", "-q", seed, repo)
    git(repo, "remote", "set-url", "origin", "https://example.invalid/p.git")
    git(repo, "remote", "add", "up", "https://example.invalid/u.git")
    git(repo, "switch", "-q", "-c", "work", "--no-track")
    commit(repo)
    origin, up = ALL.format("origin"), ALL.format("up")
    cases = [ # Settings of origin, those of up, the cached ref, whether it counts.
        ([origin], [up], "origin/wip", True),
        ([origin, "^refs/heads/wip"], [up], "origin/wip", False),
        ([origin, "^refs/heads/wip"], [up], "origin/wip2", True),
        ([origin, "^refs/heads/wip"], [up], "origin/a/wip", True),
        ([origin, "^refs/heads/wip"], [up], "up/wip", True),
        ([origin, "^wip"], [up], "origin/wip", True),  # Git ignores a short name.
        ([origin, "^refs/heads/draft/*"], [up], "origin/draft/a/b", False),
        ([origin, "^refs/heads/draft/*"], [up], "origin/draft", True),
        ([origin, "^refs/heads/*/wip"], [up], "origin/a/b/wip", False),
        ([origin, "^refs/heads/*/wip"], [up], "origin/wip", True),
        ([origin, "^refs/*/wip"], [up], "origin/wip", False),
        ([origin, "^refs/heads/a*a"], [up], "origin/a/x/a", False),
        ([origin, "^refs/heads/a*a"], [up], "origin/a", True),
        ([origin, "^refs/tags/*"], [up], "origin/wip", True),
        ([origin, "^refs/heads/wip"], [up], "origin/HEAD", False),
        # Renamed targets, and text after the star.
        (["+refs/heads/wip:refs/remotes/origin/new", "^refs/heads/wip"], [up], "origin/new", False),
        (["+refs/heads/x-*:refs/remotes/origin/y/*", "^refs/heads/x-a*"], [up], "origin/y/ab", False),
        (["+refs/heads/x-*:refs/remotes/origin/y/*", "^refs/heads/x-a*"], [up], "origin/y/ba", True),
        (["+refs/pull/*/head:refs/remotes/origin/pr/*", "^refs/pull/7/*"], [up], "origin/pr/7", False),
        (["+refs/pull/*/head:refs/remotes/origin/pr/*", "^refs/pull/7/*"], [up], "origin/pr/70", True),
        (["wip:refs/remotes/origin/wip", "^refs/heads/wip"], [up], "origin/wip", False),
        # Another refspec or remote also writes the target. Nothing tells which did.
        (["+refs/heads/wip:refs/remotes/origin/one", "+refs/heads/ok:refs/remotes/origin/one",
          "^refs/heads/wip"], [up], "origin/one", False),
        ([origin, "^refs/heads/wip"], [origin], "origin/wip", False),
        ([origin, "^refs/heads/wip"], [origin], "origin/ok", True),
        ([origin], ["+refs/*:refs/*", "^refs/remotes/*"], "origin/wip", True),
        # Up to 100 options count, whatever they exclude.
        ([origin, *(f"^refs/heads/n{n}" for n in range(99))], [up], "origin/wip", True),
        ([origin, *(f"^refs/heads/n{n}" for n in range(100))], [up], "origin/wip", None),
    ]
    git(repo, "tag", "hand-in")
    git(repo, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    plain = None
    for ours, theirs, name, counted in cases:
        fetches(repo, *ours)
        fetches(repo, *theirs, remote="up")
        ref = f"refs/remotes/{name}"
        if name.endswith("/HEAD"):  # It names a frozen ref.
            git(repo, "update-ref", "refs/remotes/origin/wip", "work")
            git(repo, "symbolic-ref", ref, "refs/remotes/origin/wip")
        else:
            git(repo, "update-ref", ref, "work")
        code, found, count = rows(repo)
        case = ours[:3], theirs, name, found
        assert code == (0 if counted else 2), case
        assert (found["current_branch"] == ("PASS", CACHED)) == bool(counted), case
        assert found["tags"][0] == ("PASS" if counted else "UNKNOWN"), case
        # With an exclusion, one process reads the upstream settings of the branches.
        plain = plain or count
        assert not counted or count <= plain + 1, (count, plain, case)
        git(repo, "switch", "-q", "--detach", "work")
        detail = rows(repo)[1]["current_branch"][1]
        assert detail == ("detached HEAD, " + CACHED if counted else "detached HEAD"), (detail, case)
        git(repo, "switch", "-q", "work")
        # The same ref as an upstream, through a remote that does not exclude it.
        if theirs == [origin]:
            git(repo, "config", "branch.work.remote", "up")
            git(repo, "config", "branch.work.merge", ref.replace("remotes/origin", "heads"))
            status, detail = rows(repo)[1]["current_branch"]
            assert (status, detail) == (
                ("PASS", "matches cached upstream") if counted else
                ("UNKNOWN", "this branch is left out by the fetch settings, its cached copy can "
                 "be out of date")), (detail, case)
            git(repo, "config", "--remove-section", "branch.work")
        if name.endswith("/HEAD"):
            git(repo, "symbolic-ref", "-d", ref)
            ref = "refs/remotes/origin/wip"
        git(repo, "update-ref", "-d", ref)
    # Commits that no cached ref holds keep the precise results of a clone without any.
    fetches(repo, origin, "^refs/heads/wip")
    _, found, _ = rows(repo)
    assert found["tags"][0] == "WARNING", found
    git(repo, "switch", "-q", "--detach", "work")
    _, found, _ = rows(repo)
    assert found["current_branch"][1].startswith("detached HEAD, commits on a local branch"), found


def submodule():
    top = root / "top"
    git(root, "init", "-q", "-b", "main", top)
    git(root, "clone", "-q", seed, top / "mod")
    mod = top / "mod"
    git(mod, "remote", "set-url", "origin", "https://example.invalid/p.git")
    commit(mod)
    (top / ".gitmodules").write_text(
        '[submodule "mod"]\n\tpath = mod\n\turl = https://example.invalid/p.git\n')
    git(top, "add", ".gitmodules", "mod")
    commit(top)
    row = "submodule_uncached"
    for rule in ("^refs/heads/wip", "^refs/heads/w*"):
        fetches(mod, ALL.format("origin"), rule)
        assert rows(top)[1][row][0] == "WARNING", rule
        git(mod, "update-ref", "refs/remotes/origin/wip", "HEAD")
        assert rows(top)[1][row] == (
            "UNKNOWN", "recorded submodule commits not compared with cached remote branches"), rule
        git(mod, "update-ref", "refs/remotes/origin/merged", "HEAD")
        assert row not in rows(top)[1], rule
        for name in ("wip", "merged"):
            git(mod, "update-ref", "-d", f"refs/remotes/origin/{name}")


def receipt():
    """Receipt does not say that another remote has commits on the strength of such a ref."""
    server, repo = root / "receipt.git", root / "receipt"
    git(root, "clone", "-q", "--bare", seed, server)
    git(root, "clone", "-q", server, repo)
    git(repo, "remote", "add", "fork", "https://example.invalid/f.git")
    commit(repo)
    git(repo, "update-ref", "refs/remotes/fork/wip", "HEAD")

    def hint():
        proc = sp.run([binary, "receipt", "--json"], cwd=repo, env=env, stdin=sp.DEVNULL,
                      capture_output=True, timeout=60)
        assert proc.returncode == 1, proc
        text, = (row["hint"] for row in json.loads(proc.stdout)["checks"] if row["id"] == "revision")
        return text
    assert hint().startswith("another remote already has these commits")
    git(repo, "config", "--add", "remote.fork.fetch", "^refs/heads/wip")
    assert hint().startswith("could not check your other remotes")
    git(repo, "update-ref", "refs/remotes/fork/main", "HEAD")
    assert hint().startswith("another remote already has these commits")


with tempfile.TemporaryDirectory(prefix="jalonne-frozen-") as temporary:
    root = Path(temporary).resolve()
    real = shutil.which("git")
    tools, calls, seed = root / "tools", root / "calls", root / "seed"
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
               LC_ALL="C")
    git(root, "init", "-q", "-b", "main", seed)
    commit(seed)
    for number, case in enumerate((("^refs/heads/wip", "wip"), ("^refs/heads/draft/*", "draft/a/b"),
                                   ("^refs/heads/w*k", "work"))):
        deleted_on_server(number, *case)
    print("ok excluded branches deleted on the server")
    mapping()
    print("ok refspec targets that an exclusion freezes")
    submodule()
    receipt()
    print("ok submodule commits and receipt advice")
