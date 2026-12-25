"""Bound the Git processes of a sweep without losing any evidence."""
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

# Logs one line per call, then damages the reply that answers several questions or
# runs ACT, a shell command, once after the first call that contains the word WHEN.
WRAPPER = """#!/bin/sh
echo call >>"$LOG"
case " $* " in
*" $WHEN "*)
    if [ ! -e "$LOG.done" ]; then
        [ -z "$BEFORE" ] || eval "$BEFORE"
        "$REAL_GIT" "$@"
        code=$?
        : >"$LOG.done"
        eval "$ACT"
        exit $code
    fi ;;
*" $DAMAGE "*) "$REAL_GIT" "$@" | sed "$EDIT"; exit 0 ;;
esac
exec "$REAL_GIT" "$@"
"""


def run(cwd, *args, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, real_git, *args).decode().strip()


def project(name, *options):
    repo = home / name
    git(home, "clone", "-q", *options, remote.as_uri(), repo)
    # Sweep contacts no server, so an address on another machine needs none.
    git(repo, "remote", "set-url", "origin", "https://example.invalid/project")
    run(repo, binary, "pause", XDG_STATE_HOME=str(home / f"{name}.state"))
    return repo


def sweep(repo, code, **extra):
    """Return the row of the only project in this state and the number of Git calls."""
    log = home / "log"
    log.write_text("")
    (home / "log.done").unlink(missing_ok=True)
    raw = run(home, binary, "sweep", "--json", code=code, LOG=str(log),
              XDG_STATE_HOME=str(home / f"{repo.name}.state"),
              PATH=f"{tools}{os.pathsep}{env['PATH']}",
              **{"WHEN": "-", "DAMAGE": "-", "BEFORE": "", **extra})
    row, = json.loads(raw)["projects"]
    return row, len(log.read_text().splitlines())


def check(repo, code, reason=None, counts=None, limit=13, **current):
    row, calls = sweep(repo, code)
    assert row["reason"] == reason, row
    assert row["cached_upstream"] == (counts and dict(zip(("ahead", "behind"), counts))), row
    assert all(row["current"][key] == value for key, value in current.items()), row
    assert calls <= limit, (repo.name, calls)


with tempfile.TemporaryDirectory(prefix="jalonne-sweep-processes-") as directory:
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
    seed, remote = home / "seed", home / "remote"
    git(home, "init", "-q", "-b", "main", seed)
    for text in ("one", "two"):
        (seed / "file").write_text(text)
        git(seed, "add", "file")
        git(seed, "commit", "-q", "-m", text)
    git(home, "clone", "-q", "--bare", seed, remote)

    repo = project("plain")
    check(repo, 0, counts=(0, 0), branch="main", head=git(seed, "rev-parse", "HEAD"))
    # A local path takes two more, to compare it with this same repository.
    git(repo, "remote", "set-url", "origin", remote.as_uri())
    check(repo, 0, counts=(0, 0), limit=15)
    git(repo, "remote", "set-url", "origin", repo)
    row, calls = sweep(repo, 1)
    assert row["upstream_same_repository"] is True and calls <= 11, (row, calls)
    git(repo, "remote", "set-url", "origin", "https://example.invalid/project")
    git(repo, "commit", "-q", "--allow-empty", "-m", "ahead")
    check(repo, 1, counts=(1, 0), limit=9)
    git(repo, "config", "status.aheadBehind", "false")
    check(repo, 1, counts=(1, 0), limit=9)
    git(repo, "reset", "-q", "--hard", "HEAD^")
    git(repo, "checkout", "-q", "-b", "(detached)", "--track", "origin/main")
    check(repo, 1, counts=(0, 0), limit=9, branch="(detached)")
    git(repo, "checkout", "-q", "--detach")
    check(repo, 2, "detached_head", branch="", limit=9)
    git(repo, "checkout", "-q", "--orphan", "fresh")
    check(repo, 2, "no_commit", branch="fresh", head="", staged=1, limit=16)
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "local")
    git(repo, "branch", "-q", "--set-upstream-to=local")
    check(repo, 2, "no_cached_upstream", limit=9)
    # A remote-tracking name that only leads to a local branch proves nothing either.
    git(repo, "branch", "-q", "--set-upstream-to=origin/main")
    git(repo, "symbolic-ref", "refs/remotes/origin/main", "refs/heads/local")
    assert sweep(repo, 2)[0]["cached_upstream"] is None
    git(repo, "symbolic-ref", "--delete", "refs/remotes/origin/main")
    check(repo, 2, "no_cached_upstream", limit=11)
    git(repo, "fetch", "-q", remote.as_uri(), "+refs/heads/*:refs/remotes/origin/*")
    git(repo, "branch", "--unset-upstream")
    check(repo, 2, "no_cached_upstream", limit=11)

    repo = project("conflict")
    git(repo, "checkout", "-q", "-b", "side", "HEAD^")
    (repo / "file").write_text("side")
    git(repo, "commit", "-q", "-am", "side")
    git(repo, "checkout", "-q", "main")
    run(repo, real_git, "merge", "-q", "side", code=1)
    check(repo, 1, counts=(0, 0), limit=9, conflicts=1)
    repo = project("shallow", "--depth", "1")
    check(repo, 0, counts=(0, 0))
    git(repo, "commit", "-q", "--allow-empty", "-m", "cut")
    check(repo, 2, "shallow_history", limit=12)
    print("ok sweep needs at most 13 Git processes for a clean project")

    # The combined reply is used whole or not at all.
    repo = project("damaged")
    git(repo, "commit", "-q", "--allow-empty", "-m", "ahead")
    expected = sweep(repo, 1)[0]
    for edit in ("$d", "1d", "3d", "s/^false$/maybe/", "$s/$/\\nextra/", "s,^/,//,",
                 "s/^[0-9a-f]\\{40\\}$/short/", "s,^refs/heads/,refs/,", "d"):
        row = sweep(repo, 1, DAMAGE="--is-shallow-repository HEAD^{commit}", EDIT=edit)[0]
        expected["current"]["saved"] = row["current"]["saved"]
        assert row == expected, (edit, row)
        # With no other reply to replace it, the project stays unknown.
        row = sweep(repo, 2, DAMAGE="rev-parse", EDIT="s/^/x/;" + edit)[0]
        assert row["status"] == "UNKNOWN" and row["current"] is None, (edit, row)
    print("ok sweep never uses part of a combined reply")

    # Evidence read once must still hold at the end.
    repo = project("moving")
    other = f"'{real_git}' -C '{repo}' "
    git(repo, "branch", "local")
    for act in ("branch -q --set-upstream-to=local", "branch --unset-upstream"):
        row = sweep(repo, 2, WHEN="remote", ACT=other + act)[0]
        assert row["reason"] == "changed_during_inspection" and row["current"] is None, row
        git(repo, "branch", "-q", "--set-upstream-to=origin/main")
    head = git(repo, "rev-parse", "HEAD")
    row = sweep(repo, 2, WHEN="rev-list", ACT=f"echo {head} >'{repo}/.git/shallow'")[0]
    assert row["reason"] == "changed_during_inspection", row
    (repo / ".git/shallow").unlink()
    check(repo, 0, counts=(0, 0))

    # The index holds an undeclared repository, except while it is first listed.
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},inner")
    git(repo, "commit", "-q", "-m", "link")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "inner").mkdir()
    run(repo, binary, "pause", XDG_STATE_HOME=str(home / "moving.state"))
    assert sweep(repo, 1)[0]["embedded_repos"] is True
    row = sweep(repo, 2, WHEN="ls-files", BEFORE=other + "update-index --force-remove inner",
                ACT=other + f"update-index --add --cacheinfo 160000,{head},inner")[0]
    assert row["reason"] == "changed_during_inspection", row
    assert sweep(repo, 1)[0]["embedded_repos"] is True
    print("ok sweep rechecks the evidence it reads once")
