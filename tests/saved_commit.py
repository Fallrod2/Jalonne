"""Say where the commit saved at pause is before a new pause replaces it."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import FRAME, visible

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

LOST = "No branch or tag in this checkout contains the saved commit."
UNSURE = "Cannot tell whether a branch or tag still contains the saved commit."
ROW_LOST = "   saved commit in no branch or tag"
ROW_UNSURE = "   saved commit unknown"
PROMISOR = r"^(remote\..*\.promisor|extensions\.partialclone)$"
# Logs each call. FAIL_ON is one argument whose call fails.
WRAPPER = """#!/bin/sh
printf '%s\\n' "$*" >>"$LOG"
case " $* " in *" $FAIL_ON "*) exit 77 ;; esac
exec "$REAL_GIT" "$@"
"""


def run(cwd, *args, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout.decode()


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).strip()


def commit(repo, name, *options):
    (repo / name).write_text(name)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name, *options)
    return git(repo, "rev-parse", "HEAD")


def reports(repo, state, **extra):
    """Return plain resume and sweep after checking the additive JSON member of both."""
    report = json.loads(run(repo, binary, "resume", "--json", **extra))
    assert report["saved_commit"] == state, report
    raw = sp.run([binary, "sweep", "--json"], cwd=home, env={**env, **extra},
                 capture_output=True, timeout=30)
    row, = json.loads(raw.stdout)["projects"]
    assert row["saved_commit"] == state and row["status"] != "CLEAN", row
    assert raw.returncode == {"REVIEW": 1, "UNKNOWN": 2}[row["status"]]
    return (run(repo, binary, "resume", **extra),
            run(home, binary, "sweep", code=raw.returncode, **extra))


def calm(repo, state="contained", **extra):
    resumed, swept = reports(repo, state, **extra)
    assert "Branch or commit changed since pause." in resumed, resumed
    assert resumed.count("Warning") == 1 and "saved commit in" not in swept, (resumed, swept)
    assert "saved commit unknown" not in swept and "not in this checkout" not in swept, swept
    return resumed, swept


def browse(*screens, rows=24, columns=80):
    """Return the visible lines after each key of the interactive view."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
    frames = []
    with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                  stderr=slave) as proc:
        try:
            for key in (b"", *screens):
                if key:
                    os.write(master, key)
                data, deadline = b"", time.monotonic() + 15
                while not FRAME.search(data):
                    assert select.select([master], [], [], max(0, deadline - time.monotonic()))[0], data
                    data += os.read(master, 8192)
                frames.append(visible(data, rows, columns))
            os.write(master, b"q")
            assert proc.wait(timeout=15) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    os.close(master)
    os.close(slave)
    return frames[1:]


def fresh(name, *options):
    """Clone the server and pause there. Only this project stays in the history."""
    repo = home / name
    git(home, "clone", "-q", *options, server.as_uri(), repo)
    return repo


def pause(repo):
    run(home, binary, "forget", "--all")
    run(repo, binary, "pause", "private note")
    return git(repo, "rev-parse", "HEAD")


def unreferenced():
    repo, peer = fresh("alice"), fresh("bob")
    saved = commit(repo, "alice.c")
    git(repo, "push", "-q")
    pause(repo)
    log.write_text("")
    run(repo, binary, "resume", **wrapped)
    assert "rev-list" not in log.read_text() # Same commit, no question.

    commit(peer, "bob.c")
    git(peer, "push", "-q", "--force")
    git(repo, "pull", "-q", "--rebase")
    assert not (repo / "alice.c").exists()
    run(repo, binary, "departure")
    log.write_text("")
    resumed = run(repo, binary, "resume", **wrapped)
    calls = log.read_text().splitlines()
    assert sum(saved in call or call.endswith("rev-parse --is-shallow-repository") for call in calls) == 4, calls
    # One walk answers for all refs. --contains would start one for each of them.
    assert not any("--contains" in call for call in calls), calls
    resumed, swept = reports(repo, "unreferenced")
    assert f"Warning  {LOST}\n" in resumed and "An amend, a rebase or a squash merge after deleting the branch also causes this." in resumed
    assert "Inspect  j resume 1 --changes\n" in resumed and f"git show {saved}" in resumed, resumed
    assert "revision changed" + ROW_LOST in swept and saved not in swept, swept
    assert "Saved commit in no branch or tag: an amend, a rebase or a squash merge after deleting the branch also causes this." in swept
    assert "D  alice.c" in run(repo, binary, "resume", "--changes")
    detail = " ".join(line.strip() for line in browse(b"\n")[0])
    assert LOST in detail and "before you record a new pause" in detail, detail
    for rows, columns in ((24, 80), (14, 38)):
        frame = "\n".join(browse(b"s", rows=rows, columns=columns)[0])
        assert "Saved in no branch or tag" in frame and "~" not in frame.split("REVISION")[1], frame
    detail = "\n".join(browse(b"\n", rows=14, columns=38)[0])
    assert "No branch or tag" in detail, detail

    # Every failed question leaves the answer open. Nothing reads as safe.
    for word in ("rev-list", f"{saved}^@", "--is-shallow-repository", "--git-common-dir",
                 "cat-file"):
        extra = {**wrapped, "FAIL_ON": word}
        report = json.loads(run(repo, binary, "resume", "--json", **extra))
        assert report["saved_commit"] == "unknown" and report["changed"] is True, (word, report)
        resumed = run(repo, binary, "resume", **extra)
        assert UNSURE in resumed and LOST not in resumed, (word, resumed)
    swept = reports(repo, "unknown", **{**wrapped, "FAIL_ON": f"{saved}^@"})[1]
    assert ROW_UNSURE in swept and "Saved commit unknown: " in swept, swept

    # Any one of these names keeps the commit.
    for ref in ("refs/heads/kept", "refs/remotes/origin/kept", "refs/tags/kept"):
        git(repo, "update-ref", ref, saved)
        calm(repo)
        git(repo, "update-ref", "-d", ref)
    git(repo, "tag", "-a", "-m", "kept", "kept", saved)
    calm(repo)
    git(repo, "tag", "-d", "kept")
    # So does a detached HEAD, without any name. A stash or the reflog does not.
    git(repo, "switch", "-q", "--detach", saved)
    commit(repo, "later.c")
    calm(repo)
    git(repo, "switch", "-q", "main")
    reports(repo, "unreferenced")
    # The dates of these commits put the only path to the saved commit last.
    env.update(GIT_COMMITTER_DATE="2001-01-01T00:00:00Z")
    git(repo, "branch", "skewed", saved)
    git(repo, "switch", "-q", "skewed")
    for number in range(12):
        commit(repo, f"skewed-{number}")
    del env["GIT_COMMITTER_DATE"]
    git(repo, "switch", "-q", "main")
    calm(repo)
    # The old commit is still here, but its history is cut.
    git(repo, "branch", "-q", "-D", "skewed")
    (repo / ".git/shallow").write_text(git(repo, "rev-parse", "HEAD") + "\n")
    assert UNSURE in reports(repo, "unknown")[0]
    print("ok a saved commit outside every branch and tag is reported, not judged")


def ordinary():
    repo, peer = fresh("carol"), fresh("dave")
    pause(repo)
    commit(peer, "pulled.c")
    git(peer, "push", "-q")
    git(repo, "pull", "-q", "--ff-only")
    log.write_text("")
    calm(repo, LOG=str(log))
    run(repo, binary, "resume", **wrapped)
    assert sum("rev-list" in call for call in log.read_text().splitlines()) == 1
    saved = commit(repo, "mine.c")
    pause(repo)
    git(repo, "switch", "-q", "-c", "topic", "HEAD^")
    commit(repo, "topic.c")
    calm(repo)
    git(repo, "merge", "-q", "-m", "merge", "main")
    calm(repo)
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "-q", "-D", "topic")
    commit(repo, "amended.c", "--amend")
    resumed = reports(repo, "unreferenced")[0]
    assert LOST in resumed and f"git show {saved}" in resumed, resumed
    # An orphan branch has no commit to compare with.
    git(repo, "branch", "kept", saved)
    git(repo, "switch", "-q", "--orphan", "empty")
    assert json.loads(run(repo, binary, "resume", "--json"))["saved_commit"] == "contained"

    empty = home / "empty"
    git(home, "init", "-q", "-b", "main", empty)
    run(home, binary, "forget", "--all")
    run(empty, binary, "pause")
    commit(empty, "first.c")
    calm(empty, None)
    empty.rename(home / "gone")
    report = json.loads(run(home, binary, "resume", "--json", code=1))
    assert report["saved_commit"] is None and report["changed"] is None, report
    print("ok a pull, a merge and a branch switch add no warning")


def hidden():
    """Git says nothing about a folder of refs that it cannot read."""
    if not os.geteuid():
        print("skip unreadable ref folders: root reads everything")
        return
    repo = fresh("frank")
    saved = commit(repo, "frank.c")
    git(repo, "update-ref", "refs/remotes/origin/team/x", saved)
    pause(repo)
    git(repo, "reset", "-q", "--hard", "HEAD^")
    calm(repo)
    refs = repo / ".git/refs"
    for name in ("remotes/origin/team", "remotes/origin", "remotes", ""):
        for mode in (0o000, 0o100, 0o400):
            if not name and mode != 0o100: # Git does not open such a repository.
                continue
            (refs / name).chmod(mode)
            try:
                resumed, swept = reports(repo, "unknown")
            finally:
                (refs / name).chmod(0o700)
            assert UNSURE in resumed and LOST not in resumed, (name, mode, resumed)
            assert ROW_UNSURE in swept and ROW_LOST not in swept, (name, mode, swept)
    # A readable ref is enough, whatever the unreadable folder holds.
    git(repo, "tag", "kept", saved)
    (refs / "remotes/origin").chmod(0)
    try:
        calm(repo)
    finally:
        (refs / "remotes/origin").chmod(0o700)
    git(repo, "tag", "-d", "kept")
    # A folder on a disk that is gone also hides refs, unlike the old form of a symbolic ref.
    (refs / "remotes/origin/team").rename(home / "team")
    (refs / "remotes/origin/team").symlink_to(home / "team")
    calm(repo)
    (home / "team").rename(home / "unplugged-team")
    reports(repo, "unknown")
    (refs / "remotes/origin/team").unlink()
    (refs / "remotes/origin/HEAD").unlink(missing_ok=True)
    (refs / "remotes/origin/HEAD").symlink_to("refs/remotes/origin/main")
    reports(repo, "unreferenced")
    (refs / "remotes/origin/HEAD").unlink()
    git(repo, "pack-refs", "--all")
    reports(repo, "unreferenced")

    repo, tree = home / "grace", home / "grace-tree"
    git(home, "init", "-q", "-b", "main", "--ref-format=reftable", repo)
    commit(repo, "first.c")
    git(repo, "worktree", "add", "-q", "--detach", tree)
    saved = commit(tree, "grace.c")
    pause(tree)
    git(tree, "switch", "-q", "--detach", "main")
    reports(tree, "unreferenced")
    git(repo, "branch", "kept", saved)
    calm(tree)
    print("ok an unreadable folder of refs leaves the answer open")


def missing():
    text = "The saved commit is not available in this checkout."
    advice = "Check unfetched branches, old checkouts and backups before a new pause."
    repo = fresh("lab")
    saved = commit(repo, "parser.c")
    pause(repo)
    repo.rename(home / "lab-old")
    fresh("lab")
    resumed, swept = reports(repo, "missing")
    assert f"Warning  {text}\n         {advice}\n" in resumed, resumed
    assert "--changes" not in resumed and "--changes" not in swept, (resumed, swept)
    assert "   saved commit not in this checkout" in swept and saved not in swept, swept
    assert "check unfetched branches, the old checkout\nor a backup" in swept, swept
    plain = sp.run([binary, "resume", "--changes"], cwd=repo, env=env, capture_output=True,
                   timeout=30)
    assert plain.returncode == 2 and plain.stderr.decode() == f"j: {text}\n   {advice}\n", plain
    advised = [line for line in (resumed + swept + plain.stderr.decode()).splitlines()
               if "unfetched" in line or "backup" in line]
    assert len(advised) == 4 and all(len(line) <= 80 for line in advised), advised
    report = json.loads(run(repo, binary, "resume", "--changes", "--json", code=2))
    assert report["error_code"] == "saved_commit_missing" and report["error"] == f"{text} {advice}"
    shown = " ".join(line.strip() for line in browse(b"\n")[0])
    assert text in shown and advice in shown and "--changes" not in shown, shown
    assert "Saved commit not here" in "\n".join(browse(b"s", rows=14, columns=38)[0])
    # Git gives the same status when it cannot read what is there.
    for word in ("rev-list", "cat-file", "--git-path"):
        extra = {**wrapped, "FAIL_ON": word}
        state = json.loads(run(repo, binary, "resume", "--json", **extra))["saved_commit"]
        assert state == ("missing" if word == "rev-list" else "unknown"), (word, state)
    extra = {**wrapped, "FAIL_ON": "cat-file"}
    assert text not in run(repo, binary, "resume", **extra)
    report = json.loads(run(repo, binary, "resume", "--changes", "--json", code=2, **extra))
    assert report["error_code"] == "query_failed", report
    store = repo / ".git/objects/info/alternates"
    store.write_text(str(home / "unplugged") + "\n")
    report = json.loads(run(repo, binary, "resume", "--json", code=2)) # Nor were edits counted.
    assert report["saved_commit"] == "unknown", report
    store.unlink()
    folder = repo / ".git/objects" / saved[:2]
    if os.geteuid():
        folder.mkdir(exist_ok=True)
        folder.chmod(0)
        try:
            report = json.loads(run(repo, binary, "resume", "--json"))
        finally:
            folder.chmod(0o700)
        assert report["saved_commit"] == "unknown", report
    # A damaged object is present, so it is not missing.
    folder.mkdir(exist_ok=True)
    (folder / saved[2:]).write_bytes(b"damaged")
    assert json.loads(run(repo, binary, "resume", "--json"))["saved_commit"] == "unknown"
    print("ok a missing saved commit is separate from one that cannot be read")


def expire(repo):
    """Prune what no name contains, but leave the commit-graph as it is."""
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "repack", "-adq")
    git(repo, "prune", "--expire=now")


def pruned():
    repo = fresh("judy")
    saved = commit(repo, "judy.c")
    git(repo, "gc", "-q")
    pause(repo)
    commit(repo, "amended.c", "--amend")
    reports(repo, "unreferenced")
    expire(repo)
    # Without the object, the commit-graph alone still answers the first queries.
    git(repo, "rev-list", "--max-count=1", saved)
    run(repo, real_git, "cat-file", "-e", saved, code=1)
    resumed, swept = reports(repo, "missing")
    assert "The saved commit is not available in this checkout." in resumed, resumed
    assert "git show" not in resumed and "--changes" not in resumed + swept, (resumed, swept)
    report = json.loads(run(repo, binary, "resume", "--changes", "--json", code=2))
    assert report["error_code"] == "saved_commit_missing", report
    for word in ("cat-file", "-e", "--git-path", PROMISOR):
        extra = {**wrapped, "FAIL_ON": word}
        report = json.loads(run(repo, binary, "resume", "--json", **extra))
        assert report["saved_commit"] == "unknown", (word, report)
    # A damaged object is present, so it is neither missing nor there to rescue.
    folder = repo / ".git/objects" / saved[:2]
    folder.mkdir(exist_ok=True)
    (folder / saved[2:]).write_bytes(b"damaged")
    reports(repo, "unknown")
    print("ok a pruned commit that the commit-graph still lists is missing")


def promised():
    """A partial clone can lack a commit that its server still has."""
    git(server, "config", "uploadpack.allowFilter", "true")
    repo, peer = fresh("kim", "--filter=blob:none"), fresh("leo")
    git(repo, "switch", "-q", "-c", "shared")
    saved = commit(repo, "kim.c")
    git(repo, "push", "-q", "origin", "shared")
    git(peer, "fetch", "-q")
    git(peer, "switch", "-q", "shared")
    commit(peer, "leo.c")
    git(peer, "push", "-q", "origin", "shared")
    git(repo, "fetch", "-q") # The commit received here names the saved one as its parent.
    pause(repo)
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "-q", "-D", "shared")
    git(repo, "update-ref", "-d", "refs/remotes/origin/shared")
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "prune", "--expire=now")
    # Git 2.48 and later pack local commits that a received one names, and keep them.
    for index in sorted((repo / ".git/objects/pack").glob("*.idx")):
        with index.open("rb") as stream:
            listed = sp.run([real_git, "show-index"], cwd=repo, env=env, stdin=stream,
                            capture_output=True, check=True).stdout
        if saved.encode() in listed:
            for part in index.parent.glob(index.stem + ".*"):
                part.unlink()

    def absent():
        run(repo, real_git, "--no-lazy-fetch", "cat-file", "-e", saved, code=1)

    absent()
    assert UNSURE in reports(repo, "unknown")[0]
    report = json.loads(run(repo, binary, "resume", "--changes", "--json", code=2))
    assert report["error_code"] == "query_failed", report
    absent() # Nothing was fetched.
    # A commit that never left this clone is lost here as in any other.
    saved = commit(repo, "private.c")
    git(repo, "commit-graph", "write", "--reachable")
    pause(repo)
    git(repo, "reset", "-q", "--hard", "HEAD^")
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "prune", "--expire=now")
    absent()
    reports(repo, "missing")
    for word in (PROMISOR, "fsck"):
        extra = {**wrapped, "FAIL_ON": word}
        report = json.loads(run(repo, binary, "resume", "--json", **extra))
        assert report["saved_commit"] == "unknown", (word, report)
    absent()
    print("ok a commit that a partial clone can still fetch is not called missing")


def gone():
    said = "Warning  The saved branch no longer exists in this checkout.\n"
    back = "First    Return to the saved branch"
    repo = fresh("gina")
    git(repo, "switch", "-q", "-c", "feat")
    commit(repo, "feat.c")
    git(repo, "push", "-q", "-u", "origin", "feat")
    pause(repo)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "feat")

    def resumed(exists, **extra):
        report = run(repo, binary, "resume", **extra)
        assert (back in report) == exists and (said in report) != exists, report
        assert "--changes" not in report and "git switch" not in report, report
        if not extra: # A failing Git can leave the sweep row unknown.
            swept = run(home, binary, "sweep", code=1)
            assert "revision changed" in swept and "--changes" not in swept, swept

    resumed(True)
    git(repo, "branch", "-q", "-d", "feat")
    resumed(True) # Only the cached remote branch is left.
    git(repo, "push", "-q", "origin", "--delete", "feat")
    resumed(False)
    # A branch below the name, or ending with it, is another branch.
    for ref in ("refs/heads/feat/next", "refs/remotes/origin/topic/feat"):
        git(repo, "update-ref", ref, "HEAD")
        resumed(False)
        git(repo, "update-ref", "-d", ref)
    git(repo, "remote", "add", "team/fork", server.as_uri())
    git(repo, "update-ref", "refs/remotes/team/fork/feat", "HEAD")
    resumed(True)
    git(repo, "update-ref", "-d", "refs/remotes/team/fork/feat")
    resumed(False)
    for word in ("for-each-ref", "remote", "show-ref", "--show-ref-format"):
        resumed(True, **{**wrapped, "FAIL_ON": word})
    if os.geteuid(): # Git lists the other refs when it cannot read a folder.
        tags = repo / ".git/refs/tags"
        tags.chmod(0)
        try:
            resumed(True)
        finally:
            tags.chmod(0o700)
    git(repo, "branch", "-q", "feat")
    git(repo, "branch", "-q", "-m", "feat", "renamed")
    resumed(False)
    print("ok a deleted or renamed saved branch is not a place to return to")


def unfetched():
    repo = fresh("hana", "--depth", "1")
    git(repo, "remote", "set-branches", "origin", "*")
    git(repo, "fetch", "-q", "--depth", "5")
    git(repo, "switch", "-q", "-c", "other", "--track", "origin/other")
    pause(repo)
    repo.rename(home / "hana-old")
    repo = fresh("hana", "--depth", "1")
    assert "unfetched branches" in reports(repo, "missing")[0]
    git(repo, "remote", "set-branches", "origin", "*")
    git(repo, "fetch", "-q", "--depth", "5")
    assert json.loads(run(repo, binary, "resume", "--json"))["saved_commit"] == "contained"
    print("ok a commit on a branch that was not fetched is found by the documented commands")


def replacing():
    replaces = "Record   j pause --keep-note from that checkout (keeps the note)\n" \
               "         This replaces the saved branch and commit.\n"
    repo = fresh("eve")
    git(repo, "switch", "-q", "-c", "private-$(topic)")
    commit(repo, "eve.c")
    pause(repo)
    git(repo, "switch", "-q", "main")
    resumed, swept = calm(repo)
    back = "First    Return to the saved branch if the note belongs there.\n"
    assert back + replaces in resumed, resumed
    commands = [line for line in resumed.splitlines() if " j " in line or " git " in line]
    assert len(commands) == 2 and not any("private-" in line for line in commands), commands
    assert "keeps the note but replaces the saved branch\nand commit." in swept, swept
    assert "Return to the saved branch first" in swept and "private-" not in swept, swept
    pause(repo)
    commit(repo, "next.c")
    resumed = calm(repo)[0]
    assert replaces in resumed and "First" not in resumed, resumed

    git(repo, "switch", "-q", "--detach")
    saved = commit(repo, "test.c")
    pause(repo)
    git(repo, "switch", "-q", "main")
    resumed = reports(repo, "unreferenced")[0]
    name = f"First    Give the saved commit a branch: git branch NEW_NAME {saved}\n"
    assert name + "         The pause was on a detached HEAD.\n" + replaces in resumed, resumed
    # A branch, a cached remote branch or a tag keeps it. A failed lookup proves nothing.
    for ref in ("refs/heads/kept", "refs/remotes/origin/kept", "refs/tags/kept"):
        git(repo, "update-ref", ref, saved)
        assert "First" not in calm(repo)[0]
        failed = run(repo, binary, "resume", **{**wrapped, "FAIL_ON": "--branches"})
        assert name in failed, failed
        git(repo, "update-ref", "-d", ref)
    # The current detached HEAD alone does not.
    git(repo, "switch", "-q", "--detach", saved)
    commit(repo, "after.c")
    assert name in calm(repo)[0]
    git(repo, "switch", "-q", "main")
    # Nor do the wrong dates of a computer that lost its clock hide the path from it.
    git(repo, "switch", "-q", "--detach", saved)
    for number in range(8):
        env.update(GIT_COMMITTER_DATE=f"2001-01-01T00:00:0{number}Z")
        git(repo, "commit", "-q", "--allow-empty", "-m", "skewed")
    del env["GIT_COMMITTER_DATE"]
    assert git(repo, "rev-list", "--max-count=1", saved, "--not", "HEAD", "--branches"), "found by date"
    assert name in calm(repo)[0]
    git(repo, "switch", "-q", "main")
    git(repo, "branch", "named", saved)
    # The current branch already is at that commit.
    git(repo, "switch", "-q", "named")
    assert "First" not in calm(repo)[0]
    print("ok a new pause is announced as replacing the saved branch and commit")


with tempfile.TemporaryDirectory(prefix="jalonne-saved-commit-") as directory:
    home = Path(directory).resolve()
    real_git = shutil.which("git")
    tools, log, server = home / "bin", home / "log", home / "server"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C.UTF-8", TERM="xterm",
               NO_COLOR="1", REAL_GIT=real_git, GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    tools.mkdir()
    (tools / "git").write_text(WRAPPER)
    (tools / "git").chmod(0o700)
    wrapped = {"PATH": f"{tools}{os.pathsep}{env['PATH']}", "LOG": str(log), "FAIL_ON": "-"}
    seed = home / "seed"
    git(home, "init", "-q", "-b", "main", seed)
    commit(seed, "base.c")
    git(home, "clone", "-q", "--bare", seed, server)
    unreferenced()
    ordinary()
    hidden()
    missing()
    pruned()
    promised()
    replacing()
    peer = fresh("ivan")
    git(peer, "switch", "-q", "-c", "other")
    commit(peer, "other.c")
    git(peer, "push", "-q", "origin", "other")
    unfetched()
    gone()
