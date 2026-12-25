"""Give every UNKNOWN sweep row one cause, in JSON and in the plain report."""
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

# Fails the Git calls of one checkout whose arguments contain a word, or the word
# of the optional FAIL_TOO. MOVE is a Git command to run after the counts, so HEAD
# differs at the final check.
WRAPPER = """#!/bin/sh
case "$PWD " in
*"/$FAIL_IN "*)
    case " $* " in *" $FAIL_ON "*|*" ${FAIL_TOO:-$FAIL_ON} "*) echo PRIVATE_REPLY; exit 77 ;; esac ;;
*"/$MOVE_IN "*)
    case " $* " in *" rev-list "*)
        "$REAL_GIT" "$@" || exit
        exec "$REAL_GIT" $MOVE ;;
    esac ;;
esac
exec "$REAL_GIT" "$@"
"""


def run(cwd, *args, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, "git", *args).decode().strip()


def sweep(code=2, **extra):
    """Return {name: (status, reason)} and {name: plain row} from two sweeps."""
    raw = run(home, binary, "sweep", "--json", code=code, **extra)
    text = run(home, binary, "sweep", code=code, **extra).decode()
    for marker in ("PRIVATE_", "refs/"):
        assert marker not in raw.decode() + text, (marker, raw, text)
    rows = {}
    for row in json.loads(raw)["projects"]:
        assert (row["reason"] is not None) == (row["status"] == "UNKNOWN"), row
        rows[Path(row["saved"]["root"]).name] = row["status"], row["reason"]
    assert str(home) not in text
    plain = {name: line for line in text.splitlines() for name in rows
             if f"  {name}   " in line}
    assert plain.keys() == rows.keys(), text
    return rows, plain


def check(name, reason, text, **extra):
    if "address unknown" not in text: # The fixture tracks a remote that is a path.
        text = text.replace("0 behind", "0 behind   upstream is a local path")
    rows, plain = sweep(**extra)
    assert rows[name] == ("UNKNOWN", reason), rows
    assert plain[name].endswith(f"  {name}   {text}"), plain[name]
    assert all(row == ("CLEAN", None) for other, row in rows.items() if other != name), rows


with tempfile.TemporaryDirectory(prefix="jalonne-sweep-reason-") as directory:
    home = Path(directory).resolve()
    real_git = shutil.which("git")
    tools = home / "bin"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C", REAL_GIT=real_git,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    tools.mkdir()
    (tools / "git").write_text(WRAPPER)
    (tools / "git").chmod(0o700)
    wrapped = {"PATH": f"{tools}{os.pathsep}{env['PATH']}"}
    seed, remote = home / "seed", home / "remote"
    git(home, "init", "-q", "-b", "main", seed)
    git(seed, "commit", "-q", "--allow-empty", "-m", "base")
    git(seed, "commit", "-q", "--allow-empty", "-m", "next")
    git(home, "clone", "-q", "--bare", seed, remote)
    names = ("noupstream", "deleted", "failing")
    for name in names:
        git(home, "clone", "-q", remote, home / name)
        run(home / name, binary, "pause", "PRIVATE_NOTE")
    assert set(sweep(0)[0].values()) == {("CLEAN", None)}

    # Three rows that used to be identical.
    git(home / "noupstream", "branch", "--unset-upstream")
    git(home / "deleted", "update-ref", "-d", "refs/remotes/origin/main")
    rows, plain = sweep(**wrapped, FAIL_IN="failing", FAIL_ON="rev-list")
    assert rows == {"noupstream": ("UNKNOWN", "no_cached_upstream"),
                    "deleted": ("UNKNOWN", "no_cached_upstream"),
                    "failing": ("UNKNOWN", "query_failed")}
    for name, text in (("noupstream", "no cached remote upstream"),
                       ("deleted", "no cached remote upstream"), ("failing", "Git query failed")):
        assert plain[name].endswith(f"  {name}   upstream unknown ({text})"), plain[name]
    git(home / "deleted", "fetch", "-q")
    git(home / "noupstream", "branch", "--set-upstream-to=origin/main")
    assert set(sweep(0)[0].values()) == {("CLEAN", None)}
    print("ok sweep separates a missing upstream, a deleted cached ref and a failed query")

    # A failed diagnosis is a failed query, never a missing upstream.
    repo = home / "deleted"
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    for word in ("for-each-ref", "show-ref", "--is-shallow-repository"):
        check("deleted", "query_failed", "upstream unknown (Git query failed)",
              **wrapped, FAIL_IN="deleted", FAIL_ON=word)
    git(repo, "fetch", "-q")
    git(repo, "branch", "local")
    git(repo, "branch", "--set-upstream-to=local")
    check("deleted", "no_cached_upstream", "upstream unknown (no cached remote upstream)")
    git(repo, "branch", "--set-upstream-to=origin/main")

    # The counts are known but nothing says whether the upstream is on this machine.
    check("deleted", "query_failed", "0 ahead, 0 behind   upstream address unknown",
          **wrapped, FAIL_IN="deleted", FAIL_ON="remote")
    store = repo / ".git/objects/info/alternates"
    store.write_text("/PRIVATE_STORE/absent\n")
    # Newer Git versions fail or warn when they list the index too. A warning
    # already makes that evidence incomplete, so more is unknown.
    probe = sp.run([real_git, "ls-files", "--sparse", "--format=%(objectname) %(path)"],
                   cwd=repo, env=env, capture_output=True, timeout=15)
    listed = not probe.returncode and not probe.stderr
    check("deleted", "objects_unavailable", "changes unknown (Git scan failed, check git status)"
          + ("" if listed else "   embedded repositories unknown   submodule folders unknown")
          + "   upstream unknown (alternate store unavailable)")
    store.unlink()

    # Equal commits need no history. Different ones do.
    head = git(repo, "rev-parse", "HEAD")
    (repo / ".git/shallow").write_text(head + "\n")
    assert set(sweep(0)[0].values()) == {("CLEAN", None)}
    git(repo, "commit", "-q", "--allow-empty", "-m", "cut")
    check("deleted", "shallow_history", "revision changed   upstream unknown (shallow history)")
    git(repo, "reset", "-q", "--hard", head)
    (repo / ".git/shallow").unlink()

    git(repo, "switch", "-q", "--detach")
    check("deleted", "detached_head", "revision changed   upstream unknown (detached HEAD)")
    git(repo, "switch", "-q", "--orphan", "fresh")
    check("deleted", "no_commit", "revision changed   upstream unknown (no local commit)")
    check("deleted", "query_failed", "revision changed   upstream unknown (Git query failed)",
          **wrapped, FAIL_IN="deleted", FAIL_ON="show-ref")
    git(repo, "switch", "-q", "main")

    # Unknown changes come before the upstream. The plain report shows both.
    git(repo, "config", "filter.PRIVATE_FILTER.clean", "false")
    attributes = repo / ".git/info/attributes"
    attributes.write_text("* filter=PRIVATE_FILTER\n")
    (repo / "filtered").touch()
    check("deleted", "git_filters",
          "changes unknown (Git filters block the scan, run git status if you trust the filter)   0 ahead, 0 behind")
    git(repo, "branch", "--unset-upstream")
    check("deleted", "git_filters", "changes unknown (Git filters block the scan, run git status if you trust the filter)"
          "   upstream unknown (no cached remote upstream)")
    git(repo, "config", "--unset", "filter.PRIVATE_FILTER.clean")
    attributes.unlink()
    (repo / "filtered").unlink()
    git(repo, "branch", "--set-upstream-to=origin/main")
    # The counts mean something only if the fetch settings were read.
    for word, upstream in (("status", "0 ahead, 0 behind"),
                           ("config", "upstream unknown (Git query failed)")):
        check("deleted", "changes_unknown",
              f"changes unknown (Git scan failed, check git status)   {upstream}",
              **wrapped, FAIL_IN="deleted", FAIL_ON=word)

    (repo / "tracked").touch()
    git(repo, "add", "tracked")
    git(repo, "commit", "-q", "-m", "file")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    run(repo, binary, "pause", "PRIVATE_NOTE")
    git(repo, "update-index", "--assume-unchanged", "tracked")
    check("deleted", "index_flags",
          "changes unknown (index flags may hide edits, check git ls-files -v :/)   0 ahead, 0 behind")
    git(repo, "update-index", "--no-assume-unchanged", "tracked")
    # An edit between the two scans.
    for args in (("--json",), ()):
        out = run(home, binary, "sweep", *args, code=2, **wrapped, MOVE_IN="deleted",
                  MOVE="archive -o late HEAD")
        assert (b'"reason":"changed_during_inspection"' if args else
                b"changes unknown (files changed during inspection)") in out, out
        (repo / "late").unlink()
    check("deleted", "query_failed", "0 ahead, 0 behind   operation unknown",
          **wrapped, FAIL_IN="deleted", FAIL_ON="--show-ref-format")
    # The declarations of a recorded repository are read separately from its entry.
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},inner")
    (repo / "inner").mkdir()
    (repo / ".gitmodules").write_text('[submodule "inner"]\n\tpath = inner\n\turl = https://example.invalid/inner\n')
    git(repo, "add", ".gitmodules")
    git(repo, "commit", "-q", "-m", "inner")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    run(repo, binary, "pause", "PRIVATE_NOTE")
    assert set(sweep(0)[0].values()) == {("CLEAN", None)}
    check("deleted", "changes_unknown", "changes unknown (Git scan failed, check git status)"
          "   embedded repositories unknown   submodule folders unknown   0 ahead, 0 behind",
          **wrapped, FAIL_IN="deleted", FAIL_ON="ls-files")
    check("deleted", "query_failed", "embedded repositories unknown   0 ahead, 0 behind",
          **wrapped, FAIL_IN="deleted", FAIL_ON="--no-includes")
    (repo / "inner/.git").mkdir()
    (repo / "inner/.git/HEAD").touch()
    check("deleted", "query_failed", "submodule folders unknown   0 ahead, 0 behind",
          **wrapped, FAIL_IN="deleted", FAIL_ON="--resolve-git-dir")
    (repo / "inner/.git/HEAD").unlink()
    (repo / "inner/.git").rmdir()
    git(repo, "reset", "-q", "--hard", head)
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    run(repo, binary, "pause", "PRIVATE_NOTE")

    # The directory is there but Git cannot describe it. Nothing says it moved.
    # The first query asks for everything at once. The branch is only asked for
    # separately after that one failed.
    for word, too in (("--show-toplevel", ""), ("symbolic-ref", "--symbolic-full-name"),
                      ("HEAD^{commit}", "")):
        check("deleted", "query_failed", "worktree unavailable (Git query failed)",
              **wrapped, FAIL_IN="deleted", FAIL_ON=word, FAIL_TOO=too)
    for move in ("commit -q --allow-empty -m moved", "switch -q --detach"):
        for args in (("--json",), ()):
            out = run(home, binary, "sweep", *args, code=2, **wrapped, MOVE_IN="deleted", MOVE=move)
            assert (b'"reason":"changed_during_inspection"' if args else
                    b"upstream unknown (HEAD changed during inspection)") in out, out
            git(repo, "switch", "-q", "main")
            git(repo, "reset", "-q", "--hard", head)
    repo.rename(home / "elsewhere")
    check("deleted", "worktree_unavailable", "worktree unavailable")
    (home / "elsewhere").rename(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "ahead")
    assert sweep(1)[0]["deleted"] == ("REVIEW", None)
    print("ok sweep names one established cause for every unknown row")
