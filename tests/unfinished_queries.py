"""One later Git call that stalls or dies is named, and a real change keeps its text."""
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

CAUSES = {"stall": "Git check timed out, see JALONNE_GIT_TIMEOUT",
          "kill": "Git process was killed", "unstarted": "Git could not start"}
STALLED, KILLED = CAUSES["stall"], CAUSES["kill"]

# Pass every call to the real Git, except the Nth whose arguments hold every word.
SHIM = r'''#!/bin/sh
all="$*" hit=1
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


def details(command, *fault, code=2, **options):
    rows = json.loads(run([*command, "--json"], *fault, code=code, **options))["checks"]
    return {row["id"]: (row["status"], row["detail"]) for row in rows}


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
    for query in ("remote get-url --all", " status --porcelain", ROOT):
        expect(receipt, "snapshot", query, 2)
    expect(receipt, "operation", "--show-ref-format --git-dir")
    expect(receipt, "directory", "check-ignore")
    # A change stays certain when another closing query does not finish.
    found = details(receipt, HEAD, "printf new > new; kill -9 $$", 2)
    assert found["snapshot"] == (
        "UNKNOWN", "worktree changed or unavailable during inspection"), found
    (repo / "new").unlink()
    found = details(receipt, "ls-remote", "\"$REAL_GIT\" commit -q --allow-empty -m two")
    assert found["snapshot"] == ("UNKNOWN", "HEAD changed during inspection"), found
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
    for row, query, nth in (("branches", LIST, 1), ("objects", OBJECTS, 1),
                            ("snapshot", COMMIT, 2)):
        expect(leave, row, query, nth, ALL)
    for row, query, nth in (
            ("directory", "check-ignore", 1), ("staged", " status --porcelain", 1),
            ("embedded_repos", "--format=%(objectmode)", 2), ("history", "--is-shallow", 1),
            ("submodule_files", "--format=%(objectmode)", 1),
            ("submodule_files", "--format=%(objectmode)", 3),
            ("outside_links", "ls-tree", 1), ("stash", "--exists refs/stash", 1),
            ("operation", "--show-ref-format --git-dir", 1), ("tags", "refs/tags", 1),
            ("worktrees", "worktree list", 1), ("snapshot", " status --porcelain", 2),
            ("snapshot", "--show-toplevel", 2), ("snapshot", "--show-toplevel", 3)):
        expect(leave, row, query, nth)
    # The index is asked again only after the scan failed.
    index = repo / ".git/index"
    intact = index.read_bytes()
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
    expect(leave, "other_branches", "rev-list --branches", 1, ("stall", "kill"), text=COMPARED)
    expect(leave, "tags", "rev-list --tags")
    expect(leave, "other_branches", "config|.*\\.fetch$", text=COMPARED)
    git("switch", "-q", "side")
    # main has its upstream on a path, so the first list leaves such remotes out.
    expect(leave, "other_remotes", "rev-list --branches", 1, status="SKIPPED", code=0)
    expect(leave, "current_branch", "rev-list --branches", 2)
    git("switch", "-q", "--detach")
    expect(leave, "current_branch", "rev-list -1")
    git("switch", "-q", "main")
    git("branch", "-q", "-D", "side")
    git("tag", "-d", "v1")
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
            ("upstream", "@{upstream}", 1), ("state", "--show-toplevel", 1)):
        expect(doctor, row, query, nth)
    git("remote", "add", "second", str(server))
    expect(doctor, "remotes", "@{upstream}", 1, status="WARNING", code=1)
    git("remote", "remove", "second")
    alternates.write_text(str(root / "missing") + "\n")
    assert details(doctor)["objects"] == (
        "UNKNOWN", "alternate store unavailable, check objects/info/alternates")
    alternates.unlink()
    print("ok doctor names a query that did not finish")
