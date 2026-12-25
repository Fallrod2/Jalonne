"""A Git reply that lost its end, although Git exits 0, is unknown evidence."""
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

# Drop the last bytes of every reply to a call whose arguments hold this text.
SHIM = '''#!/bin/sh
case "$*" in *"$QUERY"*) ;; *) exec "$REAL_GIT" "$@" ;; esac
"$REAL_GIT" "$@" > "$HOME/reply"
code=$?
size=$(wc -c < "$HOME/reply")
[ "$size" -gt "$LOST" ] || exit "$code"
echo cut >> "$HOME/cuts"
head -c "$((size - LOST))" "$HOME/reply"
exit "$code"
'''
FILTERS, FETCH = "^filter", ".mirror$"
TRACKED, ADDRESSES, HIDDEN = "(remote|merge)|remote", "remote -v", "--ignored"
MODULES = "--no-includes -z --list"


def git(*args, cwd=None):
    sp.run([real, "-c", "maintenance.auto=false", *args], cwd=cwd or repo, env=env,
           stdin=sp.DEVNULL, check=True, capture_output=True, timeout=30)


def run(command, code, query=None, lost=1, cwd=None):
    """The JSON report, with one kind of reply cut or without a fault."""
    extra = dict(PATH=f"{tools}{os.pathsep}{env['PATH']}", QUERY=query, LOST=str(lost))
    cuts.write_text("")
    proc = sp.run([binary, command, "--json"], cwd=cwd or repo, stdin=sp.DEVNULL,
                  env={**env, **extra} if query else env, capture_output=True, timeout=60)
    assert proc.returncode == code and not proc.stderr, (command, query, lost, proc)
    assert not query or cuts.read_text(), (command, query, "never cut")
    return json.loads(proc.stdout)


def rows(*args, **options):
    return {row["id"]: (row["status"], row["detail"])
            for row in run(*args, **options)["checks"]}


def project(*args, **options):
    row, = run("sweep", *args, **options)["projects"]
    return row["status"], row["reason"]


with tempfile.TemporaryDirectory(prefix="jalonne-cut-replies-") as directory:
    root = Path(directory).resolve()
    repo, server, tools, cuts = root / "work", root / "server.git", root / "tools", root / "cuts"
    real = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               REAL_GIT=real, LC_ALL="C", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    tools.mkdir()
    (tools / "git").write_text(SHIM)
    (tools / "git").chmod(0o700)
    git("init", "-q", "-b", "main", str(repo), cwd=root)
    (repo / ".gitignore").write_text("*\n!*/\n!.gitignore\n")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    git("init", "-q", "--bare", "-b", "main", str(server), cwd=root)
    git("remote", "add", "origin", str(server))
    git("push", "-q", "-u", "origin", "main")

    # The filter settings share their reply with the fetch settings.
    FAILED = ("UNKNOWN", "Git scan failed, check git status")
    unread = ("UNKNOWN", "cannot inspect filter configuration")
    for name in (None, "filter.unused.clean"):
        if name:
            git("config", name, "false")
        assert rows("doctor", 0)["filters"][0] == "PASS"
        assert rows("departure", 0)["modified"] == ("PASS", "0")
        for lost in (1, 3):
            assert rows("doctor", 2, FILTERS, lost)["filters"] == unread, (name, lost)
            assert rows("departure", 2, FILTERS, lost)["modified"] == FAILED, (name, lost)
            assert rows("receipt", 2, FILTERS, lost)["worktree"] == FAILED, (name, lost)
    git("config", "--unset", "filter.unused.clean")
    print("ok cut filter settings blame no filter")

    # Without its end, a negative refspec leaves out another branch.
    sp.run([binary, "pause"], cwd=repo, env=env, check=True, capture_output=True, timeout=30)
    assert project(0) == ("CLEAN", None)
    git("config", "--add", "remote.origin.fetch", "^refs/heads/main")
    assert rows("doctor", 1)["upstream"][0] == "WARNING"
    assert rows("departure", 2)["current_branch"][0] == "UNKNOWN"
    assert project(2)[0] == "UNKNOWN"
    for query in (FETCH, TRACKED):
        for lost in (1, 3):
            case = (query, lost)
            assert rows("doctor", 2, query, lost)["upstream"][0] == "UNKNOWN", case
            assert rows("departure", 2, query, lost)["current_branch"][0] == "UNKNOWN", case
            assert project(2, query, lost) == ("UNKNOWN", "query_failed"), case
    git("config", "--unset", "--fixed-value", "remote.origin.fetch", "^refs/heads/main")
    print("ok cut fetch and branch settings")

    # The last address can be the only one that is a path on this machine.
    git("remote", "set-url", "origin", "https://example.invalid/work.git")
    git("remote", "set-url", "--push", "origin", str(server))
    assert "local path" in rows("departure", 0)["upstream_remote"][1]
    for lost in (1, 3):
        cut = rows("departure", 2, ADDRESSES, lost)["upstream_remote"]
        assert cut == ("UNKNOWN", "cannot read the upstream remote address"), (lost, cut)
        assert project(2, ADDRESSES, lost) == ("UNKNOWN", "query_failed"), lost
    git("remote", "set-url", "--delete", "--push", "origin", ".*")
    git("remote", "set-url", "origin", str(server))
    print("ok cut addresses")

    # The hidden file is the only reason for the directory warning.
    folder = repo / "hw"
    folder.mkdir()
    (folder / "a.c").write_text("text\n")
    for command in ("departure", "receipt"):
        assert rows(command, 1, cwd=folder)["directory"][0] == "WARNING"
        for lost in (1, 3):
            assert rows(command, 2, HIDDEN, lost, cwd=folder)["directory"][0] == "UNKNOWN"
    # A complete earlier record already proves the warning.
    (folder / "b.c").write_text("text\n")
    assert rows("departure", 1, HIDDEN, cwd=folder)["directory"][0] == "WARNING"
    print("ok cut list of hidden files")

    # A cut path or url in .gitmodules would describe another submodule.
    shutil.rmtree(folder)
    (repo / ".gitmodules").write_text('[submodule "lib"]\n\turl = https://example.invalid/lib\n'
                                      "\tpath = lib\n")
    git("add", "-f", ".gitmodules")
    git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},lib")
    (repo / "lib").mkdir()
    git("commit", "-q", "-m", "submodule")
    git("push", "-q")
    for command in ("departure", "receipt"):
        assert "embedded_repos" not in rows(command, 0), command
        for lost in (1, 3):
            row = rows(command, 2, MODULES, lost)["embedded_repos"]
            assert row[0] == "UNKNOWN", (command, lost, row)
    print("ok cut submodule settings")
