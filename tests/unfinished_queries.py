"""One later Git call that stalls or dies is named, and a real change keeps its text."""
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

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

CAUSES = {"stall": "Git check timed out, see JALONNE_GIT_TIMEOUT",
          "kill": "Git process was killed", "unstarted": "Git could not start"}
STALLED, KILLED = CAUSES["stall"], CAUSES["kill"]

# Pass every call to the real Git, except the Nth whose arguments hold every word. With
# SPLIT, also refuse the rev-parse that answers several questions, so that each is asked.
SHIM = r'''#!/bin/sh
all="$*" hit=1
case "$SPLIT $all" in "yes "*--is-inside-work-tree*--symbolic-full-name*) exit 128 ;; esac
set -f
IFS='|'
for word in $QUERY; do
    case "$all" in *"$word"*) ;; *) hit= ;; esac
done
unset IFS
if [ "$hit" ]; then
    echo call >> "$CALLS"
    if [ "$(grep -c call "$CALLS")" -eq "$NTH" ]; then
        case "$MODE" in
            stall) exec sleep 30 ;;
            kill) kill -9 $$ ;;
            unstarted) exit 125 ;;
            *) eval "$MODE" >/dev/null ;;
        esac
    fi
fi
exec "$REAL_GIT" "$@"
'''


def git(*args, cwd=None):
    proc = sp.run([real, "-c", "maintenance.auto=false", *args], cwd=cwd or repo, env=env,
                  stdin=sp.DEVNULL, check=True, capture_output=True, timeout=30)
    return proc.stdout.decode().strip()


def run(args, query=None, mode="stall", nth=1, code=2):
    """Run j with a fault, or without one when there is no query."""
    extra = {}
    if query:
        extra = dict(PATH=f"{tools}{os.pathsep}{env['PATH']}", QUERY=query, MODE=mode,
                     NTH=str(nth), JALONNE_GIT_TIMEOUT="2" if mode == "stall" else "20")
        calls.write_text("")
    proc = sp.run([binary, *args], cwd=repo, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=60)
    assert proc.returncode == code and not proc.stderr, (args, query, mode, proc)
    if query:
        assert len(calls.read_text().splitlines()) >= nth, (args, query, "never asked")
    return proc.stdout.decode()


def proc_calls(command, query, count):
    calls.write_text("")
    extra = dict(PATH=f"{tools}{os.pathsep}{env['PATH']}", QUERY=query, MODE=":", NTH="0")
    sp.run([binary, *command], cwd=repo, env={**env, **extra}, stdin=sp.DEVNULL,
           capture_output=True, timeout=60)
    assert calls.read_text().count("call") == count, (command, query)


def details(command, *fault, code=2, **options):
    rows = json.loads(run([*command, "--json"], *fault, code=code, **options))["checks"]
    return {row["id"]: (row["status"], row["detail"]) for row in rows}


def hint(*fault):
    rows = json.loads(run(["receipt", "--json"], *fault, code=1))["checks"]
    return {row["id"]: row.get("hint") for row in rows}["revision"]


def expect(command, row, query, nth=1, modes=("kill",), status="UNKNOWN", code=2, text="{}"):
    for mode in modes:
        found = details(command, query, mode, nth, code=code)
        assert found.get(row) == (status, text.format(CAUSES[mode])), (query, mode, found)


with tempfile.TemporaryDirectory(prefix="jalonne-unfinished-queries-") as directory:
    root = Path(directory).resolve()
    repo, server, tools, calls = root / "work", root / "server.git", root / "tools", root / "calls"
    real = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               REAL_GIT=real, CALLS=str(calls), LC_ALL="C", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_CEILING_DIRECTORIES=str(root),
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    tools.mkdir()
    (tools / "git").write_text(SHIM)
    (tools / "git").chmod(0o700)
    git("init", "-q", "-b", "main", str(repo), cwd=root)
    (repo / "a").write_text("a\n")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    git("init", "-q", "--bare", "-b", "main", str(server), cwd=root)
    git("remote", "add", "origin", str(server))
    git("push", "-q", "-u", "origin", "main")
    ALL = ("stall", "kill", "unstarted")

    # Receipt: every closing query, then the queries behind single checks.
    receipt = ["receipt"]
    HEAD, BRANCH = "rev-parse --verify HEAD^{commit}", "config --get branch.main.remote"
    ROOT = "--is-inside-work-tree --show-toplevel"
    assert "snapshot" not in details(receipt, code=0)
    expect(receipt, "snapshot", HEAD, 2, ALL)
    expect(receipt, "snapshot", BRANCH, 2, ("stall", "kill"))
    for query in ("remote get-url --all", "remote -v", " status --porcelain", ROOT):
        expect(receipt, "snapshot", query, 2)
    expect(receipt, "remote", "remote -v", 1, ALL)
    expect(receipt, "operation", "--show-ref-format --git-dir")
    expect(receipt, "directory", "check-ignore")
    # A change stays certain when another closing query does not finish.
    found = details(receipt, HEAD, "printf new > new; kill -9 $$", 2)
    assert found["snapshot"] == (
        "UNKNOWN", "worktree changed or unavailable during inspection"), found
    (repo / "new").unlink()
    found = details(receipt, "ls-remote", "\"$REAL_GIT\" commit -q --allow-empty -m two")
    assert found["snapshot"] == ("UNKNOWN", "HEAD changed during inspection"), found
    # With one remote there is nothing else to ask about.
    PUSH = "push your latest commits to this branch, then run receipt again"
    UNCHECKED = ("could not check your other remotes; check the submission remote with "
                 "git remote -v before you push")
    assert hint() == PUSH
    # Each remote needs a query for the push advice, but a stalled Git is asked once.
    for name in ("one", "two", "three"):
        git("remote", "add", name, f"https://example.invalid/{name}.git")
    expect(receipt, "revision", "for-each-ref --contains", 1, ("stall", "kill"),
           status="FAIL", code=1, text="ahead")
    assert calls.read_text().count("call") == 1
    # A query that did not finish is not an answer, so no plain push is advised.
    assert hint() == PUSH
    for mode in (*ALL, "exit 128"):
        assert hint("for-each-ref --contains", mode) == UNCHECKED, mode
    # The same settings also tell whether a plain push would mirror every ref.
    assert hint("config|.mirror$", "kill") == (
        "could not read your remote settings; check git remote -v and git config "
        "remote.REMOTE.mirror before you push")
    # Git only warns about a cached branch that it cannot read, and leaves it out.
    damaged = repo / ".git/refs/remotes/one/main"
    damaged.parent.mkdir(parents=True, exist_ok=True)
    damaged.write_text("damaged\n")
    assert hint() == UNCHECKED
    damaged.unlink()
    assert hint() == PUSH
    # The same settings tell whether a push would mirror every ref.
    rows = json.loads(run(["receipt", "--remote", "origin", "--json"], "config|.mirror$", "kill",
                          code=1))["checks"]
    assert [row["hint"] for row in rows if row["id"] == "revision"] == [
        "could not check whether git push mirrors all refs; check git config "
        "remote.REMOTE.mirror before you push"]
    # Another remote has the commit, but Git cannot say what that remote is.
    git("update-ref", "refs/remotes/one/main", "HEAD")
    assert hint().startswith("another remote already has these commits")
    assert hint("remote -v", "kill", 2) == UNCHECKED
    # One failed query does not hide what a later one finds.
    git("update-ref", "refs/remotes/two/main", "HEAD")
    assert hint("for-each-ref --contains", "exit 128").startswith("another remote already")
    for name in ("one", "two", "three"):
        git("remote", "remove", name)
    # A comparison that did not finish says nothing about the history.
    git("reset", "-q", "--hard", "HEAD")
    for nth in (1, 2):
        expect(receipt, "unpushed", "merge-base", nth, ("stall", "kill"),
               **({} if nth == 1 else dict(status="FAIL", code=1,
                                           text="HEAD absent from target history")))
    git("switch", "-q", "-c", "other", "HEAD~1")
    expect(["receipt", "--branch", "main"], "local_branch", "merge-base")
    git("switch", "-q", "main")
    git("branch", "-q", "-D", "other")
    git("reset", "-q", "--soft", "HEAD~1")
    found = details(receipt, "ls-remote", "\"$REAL_GIT\" switch -q -c other")
    assert found["snapshot"] == ("UNKNOWN", "branch or target changed during inspection"), found
    git("switch", "-q", "main")
    git("branch", "-q", "-D", "other")
    # The remote is never asked, because the settings before it stay unknown.
    git("remote", "set-url", "origin", "https://example.invalid/work.git")
    expect(receipt, "remote_commit", "cookiefile", 1, ("stall", "kill"))
    git("remote", "set-url", "origin", str(server))
    print("ok receipt names a query that did not finish and keeps real changes")

    # Departure: each check names its own query.
    leave = ["departure"]
    LIST, OBJECTS = "for-each-ref --format=%(HEAD)", "--show-cdup --git-path objects"
    COMMIT = "rev-parse --verify --quiet HEAD^{commit}"
    assert "snapshot" not in details(leave, code=0)
    # A match counts only if the fetch settings show that a fetch updates the cache.
    expect(leave, "current_branch", "config|.mirror$", 1, ALL)
    git("config", "--add", "remote.origin.fetch", "^refs/heads/other")
    assert details(leave, code=0)["current_branch"] == ("PASS", "matches cached upstream")
    expect(leave, "current_branch", "config|(remote|merge)", 1, ALL)
    # Git exits 1 when no setting matches, so success without output is no answer.
    for query in ("config|.mirror$", "config|(remote|merge)"):
        found = details(leave, query, "exit 0")
        assert found["current_branch"][0] == "UNKNOWN", (query, found)
    run(["pause", "note"], code=0)
    clean, = json.loads(run(["sweep", "--json"], code=0))["projects"]
    assert clean["status"] == "CLEAN", clean
    for query in ("config|.mirror$", "config|(remote|merge)"):
        for mode in ALL:
            row, = json.loads(run(["sweep", "--json"], query, mode))["projects"]
            assert (row["status"], row["reason"]) == ("UNKNOWN", "query_failed"), (query, row)
        row, = json.loads(run(["sweep", "--json"], query, "exit 0"))["projects"]
        assert row["status"] == "UNKNOWN", (query, row)
    # Doctor asks about the fetch settings only when one of them excludes refs.
    assert details(["doctor"], code=0)["upstream"][0] == "PASS"
    found = details(["doctor"], "config|.mirror$", "exit 0")
    assert found["upstream"][0] == "UNKNOWN", found
    run(["forget", "--all"], code=0)
    git("config", "--unset", "--fixed-value", "remote.origin.fetch", "^refs/heads/other")
    # One reply answers for the repository and HEAD, before and after.
    FACTS = f"{ROOT} --absolute-git-dir --show-cdup"
    assert details(leave, FACTS)["repository"] == (
        "UNKNOWN", "Git timed out, see JALONNE_GIT_TIMEOUT")
    expect(leave, "snapshot", FACTS, 2, ("stall",))
    # Without one, the separate queries decide. At the end, they cannot confirm what the
    # first one said about the depth of the history.
    for mode in ("kill", "unstarted", "exit 128"):
        assert "repository" not in details(leave, FACTS, mode, 1, code=0)
        assert details(leave, FACTS, mode, 2)["snapshot"] == (
            "UNKNOWN", "cannot recheck worktree"), mode
    env["SPLIT"] = "yes"
    for row, query, nth in (("branches", LIST, 1), ("objects", OBJECTS, 1),
                            ("snapshot", COMMIT, 2)):
        expect(leave, row, query, nth, ALL)
    for row, query, nth in (
            ("directory", "check-ignore", 1), ("staged", " status --porcelain", 1),
            ("history", "--is-shallow", 1),
            ("submodule_files", "--format=%(objectmode)", 1),
            ("outside_links", "ls-tree", 1), ("stash", "--exists refs/stash", 1),
            ("operation", "--show-ref-format --git-dir", 1), ("tags", "refs/tags", 1),
            ("worktrees", "worktree list", 1), ("snapshot", " status --porcelain", 2),
            ("snapshot", "--show-toplevel", 2), ("snapshot", "--show-toplevel", 3)):
        expect(leave, row, query, nth)
    del env["SPLIT"]
    # Without a scan, the index is listed for the submodules alone. If that did not
    # finish, it answers nothing, so the next check asks again.
    attributes = repo / ".git/info/attributes"
    attributes.parent.mkdir(exist_ok=True)
    attributes.write_text("a filter=used\n")
    git("config", "filter.used.clean", "cat")
    for mode in ALL:
        found = details(leave, "--format=%(objectmode)", mode)
        assert found["submodule_files"] == ("UNKNOWN", CAUSES[mode]), found
        assert "embedded_repos" not in found and len(calls.read_text().splitlines()) == 2, found
    git("config", "--unset", "filter.used.clean")
    attributes.unlink()
    index = repo / ".git/index"
    intact = index.read_bytes()
    # A conflicted .gitmodules is not blamed on a query about something else.
    blob = git("hash-object", "-w", "a")
    sp.run([real, "update-index", "--index-info"], cwd=repo, env=env, check=True, timeout=30,
           input="".join([f"160000 {git('rev-parse', 'HEAD')} 0\tlink\n",
                          *(f"100644 {blob} {n}\t.gitmodules\n" for n in (1, 2, 3))]).encode())
    found = details(leave, "check-ignore", "kill")
    assert found["directory"] == ("UNKNOWN", KILLED), found
    assert found["embedded_repos"] == ("UNKNOWN", "index or .gitmodules unavailable"), found
    index.write_bytes(intact)
    # The index is asked again only after the scan failed.
    index.write_bytes(b"garbage")
    expect(leave, "conflicts", "--unmerged")
    assert details(leave)["conflicts"] == ("UNKNOWN", "index unavailable")
    index.write_bytes(intact)
    found = details(leave, "worktree list", "printf new > new")
    assert found["snapshot"] == ("UNKNOWN", "worktree changed during inspection"), found
    (repo / "new").unlink()
    # Only an answer of Git leads to the file that names other stores.
    alternates = repo / ".git/objects/info/alternates"
    alternates.write_text(str(root / "missing") + "\n")
    assert details(leave)["objects"] == (
        "UNKNOWN", "alternate store unavailable, check objects/info/alternates")
    alternates.unlink()
    # The comparison of the commits walks the history, so it can be the slow one.
    git("branch", "-q", "--no-track", "side")
    git("tag", "v1")
    COMPARED = "1 total, 0 ahead or divergent, 0 behind, 1 without cached upstream, {}"
    expect(leave, "other_branches", "rev-list --stdin", 1, ("stall", "kill"), text=COMPARED)
    expect(leave, "tags", "rev-list --stdin|--remotes")
    expect(leave, "other_branches", "config|.*\\.mirror$", text=COMPARED)
    git("switch", "-q", "side")
    # main has its upstream on a path, so the first list leaves such remotes out.
    expect(leave, "other_remotes", "rev-list --stdin", 1, status="SKIPPED", code=0)
    expect(leave, "current_branch", "rev-list --stdin", 2)
    git("switch", "-q", "--detach")
    expect(leave, "current_branch", "rev-list -1")
    # Another repository may hold the commit, so nothing is said about branches.
    git("commit", "-q", "--allow-empty", "-m", "three")
    git("update-ref", "refs/remotes/origin/side", "HEAD")
    assert details(leave)["current_branch"] == (
        "UNKNOWN", "detached HEAD, commits on a cached remote branch")
    for query in ("remote get-url", f"-C {server} rev-parse"):
        expect(leave, "current_branch", query)
    git("update-ref", "-d", "refs/remotes/origin/side")
    git("switch", "-q", "main")
    git("branch", "-q", "-D", "side")
    git("tag", "-d", "v1")
    # One list answers for every finished branch, and a stalled Git is asked once.
    git("commit", "-q", "--allow-empty", "-m", "three")
    for name in ("one", "two", "three"):
        git("branch", "-q", name)
        git("config", f"branch.{name}.remote", "origin")
        git("config", f"branch.{name}.merge", f"refs/heads/{name}")
    git("reset", "-q", "--hard", "HEAD~1")
    GONE = "3 total, 0 ahead or divergent, 0 behind, "
    assert details(leave)["other_branches"][1] == (
        GONE + "0 without cached upstream, 3 whose cached upstream is gone")
    CACHED = "for-each-ref --format=%(refname) refs/remotes/"
    expect(leave, "other_branches", CACHED, 1, ALL,
           text=GONE + "3 without cached upstream, {}")
    assert calls.read_text().count("call") == 1
    for name in ("one", "two", "three"):
        git("branch", "-q", "-D", name)
    print("ok departure names a query that did not finish and keeps real changes")

    # Doctor: the same, with the statuses it had.
    doctor = ["doctor"]
    details(doctor, code=0)
    for row, query in (("metadata", "diff --cached --no-patch"), ("objects", OBJECTS),
                       ("worktree", "--is-inside-work-tree")):
        expect(doctor, row, query, 1, ALL)
    for row, query, nth in (
            ("git", " version", 1), ("worktree", "--absolute-git-dir", 1),
            ("worktree", "--is-inside-work-tree --show-cdup", 1), ("filters", "clean|process", 1),
            ("clone", "--is-shallow", 1), ("remotes", "remote -v", 1),
            ("remotes", "get-url --all", 1), ("remotes", "get-url --push", 1),
            ("upstream", "@{upstream}", 1), ("state", "--show-toplevel", 1)):
        expect(doctor, row, query, nth)
    # Without a proof that no path selects a filter, the warning stays.
    git("config", "filter.unused.clean", "false")
    details(doctor, code=0)
    for query in ("--show-toplevel", "ls-files -z --cached", "ls-files -z --others"):
        expect(doctor, "filters", query, status="WARNING", code=1)
    expect(doctor, "filters", "attr:filter", 1, ALL, status="WARNING", code=1)
    git("config", "--unset", "filter.unused.clean")
    # An ordinary clone pays one process to learn that receipt can choose its remote.
    SETTINGS = "pushremote|merge"
    assert details(doctor, " config ", ":", 1, code=0)["remotes"][0] == "PASS"
    assert calls.read_text().count("call") == 2, "filters and the settings of receipt"
    for query in ("symbolic-ref", "check-ref-format", "branch.main."):
        proc_calls(doctor, query, 0)
    # Without that shortcut, receipt's own questions still answer.
    for mode in ALL:
        assert details(doctor, SETTINGS, mode, 1, code=0)["remotes"][0] == "PASS"
    git("config", "remote.pushDefault", "fork")
    for query in ("symbolic-ref --quiet", "branch.main.remote", "branch.main.merge",
                  "branch.main.pushRemote", "remote.pushDefault", "@{upstream}"):
        expect(doctor, "remotes", query, 1, ALL)
    git("config", "remote.pushDefault", "origin")
    for query in ("remote.origin.push", "check-ref-format"):
        expect(doctor, "remotes", query)
    git("config", "--unset", "remote.pushDefault")
    git("remote", "add", "second", str(server))
    expect(doctor, "remotes", "@{upstream}", 1, status="WARNING", code=1)
    git("remote", "remove", "second")
    alternates.write_text(str(root / "missing") + "\n")
    assert details(doctor)["objects"] == (
        "UNKNOWN", "alternate store unavailable, check objects/info/alternates")
    alternates.unlink()
    print("ok doctor names a query that did not finish")

    # Dashboard: a failed count is not a missing upstream.
    COUNT = "rev-list --left-right"

    def board(*fault, code=0):
        lines = run(["--plain"], *fault, code=code).splitlines()
        labels = {line.split()[0]: " ".join(line.split()[1:]) for line in lines if line.strip()}
        return labels["NOW"] if code else labels["CACHED"], labels["NEXT"], "\n".join(lines)

    def narrow(*fault, code):
        """The same view in a terminal of 38 columns, where every line must fit."""
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 38, 0, 0))
            query, mode, nth = fault
            calls.write_text("")
            proc = sp.run([binary, "--plain"], cwd=repo, stdin=sp.DEVNULL, stdout=slave,
                          stderr=sp.PIPE, timeout=60, env=dict(
                              env, PATH=f"{tools}{os.pathsep}{env['PATH']}", QUERY=query,
                              MODE=mode, NTH=str(nth), TERM="xterm", NO_COLOR="1"))
            assert proc.returncode == code and not proc.stderr, proc
            data = b""
            while select.select([master], [], [], 0.2)[0]:
                data += os.read(master, 8192)
        finally:
            os.close(master)
            os.close(slave)
        lines = data.decode().splitlines()
        assert max(map(len, lines)) <= 38, lines
        return "\n".join(lines)

    assert board()[0] == "0 ahead 0 behind"
    cached, following, _ = board(COUNT, "stall")
    assert cached == "Upstream not compared Git timed out", cached
    assert following == "j doctor / see JALONNE_GIT_TIMEOUT", following
    cached, following, _ = board(COUNT, "kill")
    assert (cached, following) == ("Upstream not compared Git was killed", "j doctor")
    # Git did not even say whether there is an upstream.
    assert board("@{upstream}", "kill")[0] == "Upstream unknown Git was killed"
    data = json.loads(run(["--json"], COUNT, "kill", code=0))
    assert data["cached_upstream"] is None and data["repository_unreadable"] is False
    assert "Upstream not compared" in narrow(COUNT, "kill", 1, code=0)
    named = {"stall": "Git timed out, see JALONNE_GIT_TIMEOUT.",
             "kill": "Git was killed before it finished.",
             "unstarted": "Git could not start, retry or run j doctor."}
    env["SPLIT"] = "yes"
    for query in ("symbolic-ref --quiet HEAD", ROOT, COMMIT):
        for mode in (ALL if query == COMMIT else ("kill",)):
            now, following, text = board(query, mode, code=2)
            assert now == "Git worktree unavailable" and named[mode] in text, text
            assert "fsck" not in text and following.startswith("j doctor"), text
            assert ("JALONNE_GIT_TIMEOUT" in following) == (mode == "stall"), following
        assert "            Git was killed." in narrow(query, "kill", 1, code=2)
    del env["SPLIT"]
    git("branch", "-q", "--unset-upstream")
    assert board()[0] == "No upstream evidence"
    ref = repo / ".git/refs/heads/main"
    intact = ref.read_text()
    ref.write_text("1" * 40 + "\n")
    assert "git fsck" in board(code=2)[2]
    ref.write_text(intact)
    print("ok dashboard tells a failed count or inspection from missing evidence")

    # A plain folder of this repository is no other copy, even if Git cannot say so.
    (repo / "sub").mkdir()
    (repo / "sub/file").write_text("text\n")
    git("add", ".")
    git("commit", "-q", "-m", "folder")
    git("remote", "remove", "origin")
    git("remote", "add", "inner", str(repo / "sub"))
    git("update-ref", "refs/remotes/inner/main", "HEAD")
    departure = ["departure"]
    assert details(departure)["current_branch"] == ("UNKNOWN", "no usable cached remote upstream")
    expect(departure, "current_branch", f"-C {repo}/sub rev-parse", 1, ALL)
    print("ok an unfinished lookup of a folder remote proves no other copy")
