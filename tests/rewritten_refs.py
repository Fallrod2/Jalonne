"""A cached branch changed by filter-branch or fast-import may differ from the server."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

REWRITTEN = ("UNKNOWN", "cached upstream may be only a local rewrite by git filter-branch")
MATCH = ("PASS", "matches cached upstream")
DIVERGED = ("WARNING", "diverged from cached upstream")
ADVICE = "Do not pull or merge the old commits"
REMOVE = "git rm -q --cached --ignore-unmatch secret.txt"
OLD = "refs/original/refs/remotes/origin/"
MINE = "refs/original/refs/heads/main"


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=60)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout.decode()


def git(cwd, *args, code=0):
    return run(cwd, "git", *args, code=code).strip()


def commit(repo, name, text):
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"{name} {text}")


def project(name, *options, early=True):
    """A clone of its own server, whose secret is in the first commit or the second."""
    server, seed, repo = (home / f"{name}.{kind}" for kind in ("git", "seed", "work"))
    git(home, "init", "-q", "-b", "main", seed)
    if not early:
        commit(seed, "readme", "one")
    commit(seed, "secret.txt", "synthetic")
    git(seed, "tag", "v1")
    commit(seed, "code", "one")
    git(seed, "branch", "side")
    git(home, "clone", "-q", "--bare", seed, server)
    git(home, "clone", "-q", *options, server.as_uri(), repo)
    run(repo, binary, "pause", "note")
    return server, repo


def rewrite(repo, *refs, command=REMOVE):
    git(repo, "filter-branch", "-f", "--index-filter", command, "--tag-name-filter", "cat", "--",
        *(refs or ("--all",)))
    assert refs or git(repo, "for-each-ref", OLD)


def cleanup(repo):
    """The step that the manual of git filter-branch gives."""
    for ref in git(repo, "for-each-ref", "--format=%(refname)", "refs/original").split():
        git(repo, "update-ref", "-d", ref)


def departure(repo, code):
    """Departure and sweep contact no server, so an address elsewhere needs none."""
    address = git(repo, "remote", "get-url", "origin")
    git(repo, "remote", "set-url", "origin", "ssh://git@example.invalid/project")
    report = json.loads(run(repo, binary, "departure", "--json", code=code))
    git(repo, "remote", "set-url", "origin", address)
    return ({row["id"]: (row["status"], row["detail"]) for row in report["checks"]},
            json.dumps(report))


def sweep(repo, code):
    run(repo, binary, "pause", "note")
    address = git(repo, "remote", "get-url", "origin")
    git(repo, "remote", "set-url", "origin", "ssh://git@example.invalid/project")
    env["XDG_STATE_HOME"] = str(home / f"{repo.name}.state")
    run(repo, binary, "pause", "note")
    row, = json.loads(run(repo, binary, "sweep", "--json", code=code))["projects"]
    text = run(repo, binary, "sweep", code=code)
    env["XDG_STATE_HOME"] = str(home / "state")
    git(repo, "remote", "set-url", "origin", address)
    return row, text


def receipt(repo, code, *args):
    report = json.loads(run(repo, binary, "receipt", "--json", *args, code=code))
    return ({row["id"]: (row["status"], row["detail"]) for row in report["checks"]},
            json.dumps(report))


def alert(repo):
    rows, text = departure(repo, 2)
    assert rows["current_branch"] == REWRITTEN and text.count(ADVICE) == 1, text
    return rows


def clear(repo):
    rows, text = departure(repo, 0)
    assert rows["current_branch"] == MATCH and ADVICE not in text, text


def refuse_copies(text):
    """No advice may lead back to the old commits or overwrite those of a teammate."""
    assert "git filter-branch rewrote these commits here" in text, text
    for bad in ("--force", "clone the server's repository", "integrate the server's",
                "this remote had the commits"):
        assert bad not in text, (bad, text)


with tempfile.TemporaryDirectory(prefix="jalonne-rewritten-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C", TMPDIR=str(home),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               XDG_STATE_HOME=str(home / "state"), FILTER_BRANCH_SQUELCH_WARNING="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

    # Only the outer project was pushed after filter-branch changed the submodule.
    server, _ = project("library")
    _, repo = project("outer")
    mod = repo / "library"
    git(repo, "submodule", "add", "-q", server.as_uri(), "library")
    git(repo, "config", "-f", ".gitmodules", "submodule.library.url", "https://example.invalid/lib")
    git(repo, "add", ".gitmodules")
    git(repo, "commit", "-qm", "add library")
    git(repo, "push", "-q")
    clear(repo)
    rewrite(mod)
    assert git(mod, "rev-parse", "HEAD") == git(mod, "rev-parse", "origin/main") != git(
        server, "rev-parse", "main")
    git(repo, "add", "library")
    git(repo, "commit", "-qm", "update library")
    git(repo, "push", "-q")
    rows, text = departure(repo, 2)
    assert rows["current_branch"] == MATCH and rows["submodule_uncached"][0] == "UNKNOWN", text
    # The backup may survive only in packed-refs.
    git(mod, "pack-refs", "--all")
    git(mod, "reflog", "expire", "--expire=all", "--all")
    assert departure(repo, 2)[0]["submodule_uncached"][0] == "UNKNOWN"
    git(mod, "push", "-q", "--force", "origin", "main")
    git(mod, "update-ref", "-d", "refs/remotes/origin/main")
    git(mod, "fetch", "-q", "origin")
    clear(repo)
    print("ok a rewritten cached branch alone cannot vouch for a recorded submodule commit")

    # Change a commit message without changing its byte count in the export stream.
    server, repo = project("imported")
    git(repo, "branch", "-q", "side", "origin/side")
    stream = run(repo, "git", "fast-export", "--all").replace("code one", "code two")
    sp.run(["git", "fast-import", "--force", "--quiet"], cwd=repo, env=env,
           input=stream.encode(), capture_output=True, check=True, timeout=60)
    assert git(repo, "rev-parse", "main") == git(repo, "rev-parse", "origin/main") != git(
        server, "rev-parse", "main")
    assert git(repo, "reflog", "show", "-1", "--format=%gs", "origin/main") == "fast-import"
    assert not git(repo, "for-each-ref", "refs/original")
    rows, text = departure(repo, 2)
    assert rows["current_branch"] == (
        "UNKNOWN", "cached upstream updated by fast-import, server state unknown"), text
    assert "1 whose cached upstream was updated by fast-import" in rows["other_branches"][1], text
    assert "rewrite" not in text and ADVICE not in text, text
    row, text = sweep(repo, 2)
    assert row["status"] == "UNKNOWN" and row["cached_upstream"] is None, row
    assert "upstream updated by fast-import" in text and "rewrite" not in text and ADVICE not in text, text
    assert "Upstream updated by fast-import" in run(repo, binary, "--plain")
    assert json.loads(run(repo, binary, "--json"))["cached_upstream"] is None
    git(repo, "fetch", "-q")
    assert departure(repo, 1)[0]["current_branch"] == DIVERGED
    print("ok a fast-import entry leaves the cached branch uncertain until a fetch")

    # Nothing was pushed. The branch, a tag, a detached HEAD and another branch all rely
    # on the rewritten cache.
    server, repo = project("plain")
    git(repo, "branch", "-q", "side", "origin/side")
    clear(repo)
    old = git(repo, "rev-parse", "HEAD")
    rewrite(repo)
    assert git(repo, "rev-parse", "origin/main") == git(repo, "rev-parse", "main") != old
    rows = alert(repo)
    assert rows["other_branches"][0] == rows["tags"][0] == "UNKNOWN", rows
    assert "1 whose cached upstream may be only a local rewrite" in rows["other_branches"][1]
    row, text = sweep(repo, 2)
    assert row["status"] == "UNKNOWN" and row["cached_upstream"] is None, row
    assert "upstream may be only a local rewrite" in text and ADVICE in text, text
    git(repo, "checkout", "-q", "--detach")
    rows, text = departure(repo, 2)
    assert rows["current_branch"] == ("UNKNOWN", "detached HEAD") and ADVICE in text, text
    git(repo, "checkout", "-q", "main")
    commit(repo, "code", "later")
    alert(repo)
    git(repo, "reset", "-q", "--hard", "HEAD^")
    refuse_copies(receipt(repo, 1)[1])
    print("ok departure and sweep do not trust a cached branch that was rewritten here")

    # The tag alone. Its server copy has the old commits too.
    rows, text = receipt(repo, 1, "--tag", "v1")
    refuse_copies(text)
    git(repo, "tag", "-d", "v1")
    rows = alert(repo)
    assert rows["tags"][0] == "PASS", rows
    git(repo, "tag", "v1", "HEAD^")

    # A forced push leaves no trace, so the alert stays until the documented step.
    git(repo, "push", "-q", "--force", "origin", "main", "side", "v1")
    git(repo, "fetch", "-q")
    assert receipt(repo, 0)[0]["revision"] == ("PASS", "synchronized")
    alert(repo)
    sweep(repo, 2)
    for name in ("main", "side"):
        git(repo, "update-ref", "-d", f"refs/remotes/origin/{name}")
    git(repo, "fetch", "-q", "origin")
    assert git(repo, "for-each-ref", OLD)
    clear(repo)
    assert sweep(repo, 0)[0]["status"] == "CLEAN"
    git(repo, "checkout", "-q", "--detach")
    assert departure(repo, 2)[0]["current_branch"][1] == (
        "detached HEAD, commits on a cached remote branch")
    git(repo, "checkout", "-q", "main")
    # Later work is judged as usual, also by receipt.
    commit(repo, "code", "mine")
    assert departure(repo, 1)[0]["current_branch"] == ("WARNING", "ahead of cached upstream")
    other = home / "teammate"
    git(home, "clone", "-q", server.as_uri(), other)
    commit(other, "notes", "theirs")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q")
    text = receipt(repo, 1)[1]
    assert "review and integrate the server's commits" in text, text
    print("ok the alert ends once a fetch recorded what the server has")

    # A plain fetch before the push brings the real branch back. The rewrite is still no
    # proof that the server had these commits, whether or not the first one changed.
    for early in (True, False):
        server, repo = project(f"fetched{early}", early=early)
        rewrite(repo)
        refuse_copies(receipt(repo, 1)[1])
        git(repo, "fetch", "-q")
        rows, text = departure(repo, 1)
        assert rows["current_branch"] == DIVERGED and ADVICE not in text, text
        assert sweep(repo, 1)[0]["cached_upstream"]["ahead"]
        refuse_copies(receipt(repo, 1)[1])
        commit(repo, "code", "after")
        refuse_copies(receipt(repo, 1)[1])
        # A teammate continued from the old commits.
        other = home / f"continued{early}"
        git(home, "clone", "-q", server.as_uri(), other)
        commit(other, "notes", "theirs")
        git(other, "push", "-q", "origin", "main")
        git(repo, "fetch", "-q")
        refuse_copies(receipt(repo, 1)[1])
        # A push that moves the cached branch is recorded.
        git(repo, "push", "-q", "--force", "origin", "main")
        clear(repo)
    print("ok a fetch or push after the rewrite makes the cached branch count again")

    # The steps of the guide. The lease refuses a server that moved meanwhile.
    server, repo = project("guide")
    rewrite(repo)
    git(repo, "fetch", "-q", "origin")
    live = git(repo, "rev-parse", "origin/main")
    assert not git(repo, "log", "--oneline", f"{MINE}..{live}")
    push = ("push", "-q", f"--force-with-lease=main:{live}", "origin", "main")
    other = home / "late"
    git(home, "clone", "-q", server.as_uri(), other)
    commit(other, "notes", "theirs")
    git(other, "push", "-q", "origin", "main")
    git(repo, *push, code=1)
    git(other, "push", "-q", "--force", "origin", "HEAD^:main")
    git(repo, *push)
    clear(repo)
    assert receipt(repo, 0)[0]["revision"] == ("PASS", "synchronized")

    # A teammate's commit that was fetched but not merged before the rewrite. A forced push
    # would delete it, so the comparison of the guide must show it.
    server, repo = project("unmerged")
    old = git(repo, "rev-parse", "main")
    other = home / "early"
    git(home, "clone", "-q", server.as_uri(), other)
    commit(other, "notes", "theirs")
    git(other, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q")
    rewrite(repo)
    git(repo, "fetch", "-q")
    live = git(repo, "rev-parse", "origin/main")
    assert "notes" in git(repo, "log", "--oneline", f"{MINE}..{live}")
    # Without refs/original, the reflog names the same commit.
    cleanup(repo)
    lines = git(repo, "reflog", "show", "--no-abbrev", "main").splitlines()
    oldest = max(i for i, line in enumerate(lines) if "filter-branch: rewrite" in line)
    assert lines[oldest + 1].split()[0] == old, lines
    print("ok the guide replaces only a commit whose history was compared")

    # HEAD only: the cached branch still names what the server has. A merge would bring the
    # removed file back all the same.
    for early in (True, False):
        server, repo = project(f"head{early}", early=early)
        rewrite(repo, "main")
        rows, text = departure(repo, 1)
        assert rows["current_branch"] == DIVERGED and ADVICE not in text, text
        assert "0 behind" not in run(repo, binary, "--plain")
        refuse_copies(receipt(repo, 1)[1])
        refuse_copies(receipt(repo, 1, "--tag", "v1")[1])

    # HEAD has only a part of what the rewrite wrote: its last commit was amended since, or
    # the branch was behind the cached one, whose reflog entry then names a later commit.
    for part in ("amended", "behind"):
        server, repo = project(f"part.{part}", early=False)
        if part == "behind":
            git(repo, "reset", "-q", "--hard", "HEAD^")
        rewrite(repo)
        if part == "amended":
            git(repo, "commit", "-q", "--amend", "-m", "amended")
        refuse_copies(receipt(repo, 1)[1])
        git(repo, "fetch", "-q")
        refuse_copies(receipt(repo, 1)[1])

    # The pattern type of the user does not hide the rewrite.
    server, repo = project("fixed", early=False)
    rewrite(repo)
    git(repo, "config", "grep.patternType", "fixed")
    refuse_copies(receipt(repo, 1)[1])

    server, repo = project("twice", early=False)
    rewrite(repo, "main")
    # Two different rewrites: the server still has the commits from before the first one.
    rewrite(repo, "main", command="git rm -q --cached --ignore-unmatch readme")
    refuse_copies(receipt(repo, 1)[1])
    # A server with a history of its own never had the old commits.
    git(home, "init", "-q", "-b", "main", home / "own")
    commit(home / "own", "course", "one")
    git(repo, "remote", "add", "school", (home / "own").as_uri())
    git(repo, "fetch", "-q", "school")
    text = receipt(repo, 1, "--remote", "school")[1]
    assert "HEAD shares no history" in text and "git filter-branch" not in text, text

    # The documented cleanup, a second run and another place for the old refs leave only the
    # reflog as evidence.
    for name in ("cleaned", "again", "elsewhere"):
        server, repo = project(name)
        assert "0 ahead   0 behind" in run(repo, binary, "--plain")
        if name == "elsewhere":
            git(repo, "filter-branch", "--original", "refs/kept", "--index-filter", REMOVE,
                "--tag-name-filter", "cat", "--", "--all")
        else:
            rewrite(repo)
            if name == "cleaned":
                cleanup(repo)
            else:
                run(repo, "git", "filter-branch", "-f", "--index-filter", REMOVE, "--", "--all")
        assert not git(repo, "for-each-ref", "refs/original")
        rows = alert(repo)
        assert rows["tags"][0] == "UNKNOWN", rows
        assert sweep(repo, 2)[0]["status"] == "UNKNOWN"
        assert "Upstream may be only a local rewrite" in run(repo, binary, "--plain")
        assert json.loads(run(repo, binary, "--json"))["cached_upstream"] is None
        refuse_copies(receipt(repo, 1)[1])
        refuse_copies(receipt(repo, 1, "--tag", "v1")[1])
        git(repo, "checkout", "-q", "--detach")
        assert departure(repo, 2)[0]["current_branch"] == ("UNKNOWN", "detached HEAD")
        git(repo, "checkout", "-q", "main")
        linked = home / f"{name}.linked"
        git(repo, "worktree", "add", "-q", "-b", "extra", linked, "origin/main")
        assert departure(linked, 2)[0]["current_branch"] == REWRITTEN
        git(repo, "worktree", "remove", linked)
        # The rename of the remote adds an entry that says nothing about the value.
        git(repo, "remote", "rename", "origin", "school")
        git(repo, "remote", "rename", "school", "origin")
        alert(repo)
        # The end of the alert is the same as with refs/original.
        git(repo, "push", "-q", "--force", "origin", "main", "v1",
            "refs/remotes/origin/side:refs/heads/side")
        alert(repo)
        for branch in ("main", "side"):
            git(repo, "update-ref", "-d", f"refs/remotes/origin/{branch}")
        git(repo, "fetch", "-q", "origin")
        clear(repo)
        assert sweep(repo, 0)[0]["status"] == "CLEAN"
        assert "0 ahead   0 behind" in run(repo, binary, "--plain")

    # A reflog that says nothing, or cannot be read, is like a missing one.
    log = repo / ".git/logs/refs/remotes/origin/main"
    entry = log.read_text()
    ids, message = entry.rstrip("\n").split("\t")
    for text in ("", "\n", "x", "\0\n", f"{ids}\t{'x' * 20000}\n", entry + "partial",
                 entry + entry.replace(message, "filter-branch: rewrite")[:-1]):
        log.write_text(text)
        clear(repo)
    log.unlink()
    os.mkfifo(log)
    # Git itself would wait for a writer, so only the dashboard shows that Jalonne does not.
    assert "0 ahead   0 behind" in run(repo, binary, "--plain")
    log.unlink()
    # A partial line does not hide the rewrite before it.
    log.write_text(entry.replace(message, "filter-branch: rewrite") + "partial")
    alert(repo)
    print("ok the reflog is enough once refs/original is gone")

    # Every way to store refs, and a linked worktree.
    for name, options in (("packed", ()), ("reftable", ("--ref-format=reftable",))):
        server, repo = project(name, *options)
        rewrite(repo)
        git(repo, "pack-refs", "--all")
        alert(repo)
        sweep(repo, 2)
        linked = home / f"{name}.linked"
        git(repo, "worktree", "add", "-q", "-b", "extra", linked, "origin/main")
        assert departure(linked, 2)[0]["current_branch"] == REWRITTEN
        git(repo, "worktree", "remove", linked)
        # Without its reflog, a new value may still be the rewrite.
        git(repo, "reflog", "expire", "--expire=all", "--all")
        alert(repo)
        # The value from before the rewrite came from the server.
        git(repo, "update-ref", "refs/remotes/origin/main", OLD + "main")
        git(repo, "reflog", "expire", "--expire=all", "--all")
        assert departure(repo, 2)[0]["current_branch"] == DIVERGED
        # Without refs/original, only the reflog knows, as the guide says.
        git(repo, "update-ref", "refs/remotes/origin/main", "main")
        for ref in git(repo, "for-each-ref", "--format=%(refname)", OLD).split():
            git(repo, "update-ref", "-d", ref)
        clear(repo)
    print("ok packed refs, reftable, linked worktrees and missing reflogs")

    # A renamed remote keeps the rewritten commits under another name.
    server, repo = project("renamed")
    rewrite(repo)
    git(repo, "remote", "rename", "origin", "school")
    git(repo, "remote", "add", "origin", server.as_uri())
    git(repo, "remote", "set-url", "school", "ssh://git@example.invalid/project")
    alert(repo)
    # Another remote that was fetched since is not concerned.
    git(repo, "push", "-q", "--force", "origin", "main")
    git(repo, "branch", "-q", "--set-upstream-to=origin/main")
    clear(repo)

    # Neither the name of a remote nor that of a branch looks like a rewrite.
    git(repo, "remote", "rename", "origin", "=")
    git(repo, "remote", "add", "origin", "ssh://git@example.invalid/project")
    git(repo, "remote", "set-url", "=", "ssh://git@example.invalid/project")
    assert sweep(repo, 0)[0]["cached_upstream"] == {"ahead": 0, "behind": 0}
    # Branches with similar names are no evidence of a rewrite.
    server, repo = project("names")
    for name in ("original/refs/remotes/origin/main", "refs/original/refs/remotes/origin/main"):
        git(repo, "branch", "--no-track", name, "origin/main")
    clear(repo)
    assert sweep(repo, 0)[0]["status"] == "CLEAN"
    # A copy that Git cannot read leaves every cached branch open.
    broken = repo / ".git" / OLD / "main"
    broken.parent.mkdir(parents=True)
    clear(repo)
    broken.write_text("damaged\n")
    alert(repo)
    assert sweep(repo, 2)[0]["status"] == "UNKNOWN"
    print("ok other remotes, similar names and damaged copies")
