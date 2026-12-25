"""Bound the Git processes of departure and the dashboard without losing any evidence."""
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

# Logs each call. Changes every reply to a call that contains DAMAGE, or runs ACT, a shell
# command, once after a call that contains WHEN.
WRAPPER = """#!/bin/sh
echo "$*" >>"$LOG"
case " $* " in
*" $WHEN "*)
    if [ ! -e "$LOG.done" ]; then
        "$REAL_GIT" "$@"
        code=$?
        : >"$LOG.done"
        eval "$ACT" >/dev/null
        exit $code
    fi ;;
*" $DAMAGE "*) "$REAL_GIT" "$@" | sed "$EDIT"; exit 0 ;;
esac
exec "$REAL_GIT" "$@"
"""
COMBINED = "--is-shallow-repository HEAD^{commit}"


def run(cwd, *args, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, real_git, *args).decode().strip()


def inspect(cwd, *args, code=0, **extra):
    """Return the output and the number of Git calls."""
    log = home / "log"
    log.write_text("")
    (home / "log.done").unlink(missing_ok=True)
    text = run(cwd, binary, *args, code=code, LOG=str(log),
               PATH=f"{tools}{os.pathsep}{env['PATH']}",
               **{"WHEN": "-", "DAMAGE": "-", **extra}).decode()
    return text, len(log.read_text().splitlines())


def rows(cwd, code, **extra):
    report = json.loads(inspect(cwd, "departure", "--json", code=code, **extra)[0])
    return {row["id"]: (row["status"], row["detail"]) for row in report["checks"]}


with tempfile.TemporaryDirectory(prefix="jalonne-departure-processes-") as directory:
    home = Path(directory).resolve()
    real_git = shutil.which("git")
    tools = home / "bin"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C", REAL_GIT=real_git,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               XDG_STATE_HOME=str(home / "state"),
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    tools.mkdir()
    (tools / "git").write_text(WRAPPER)
    (tools / "git").chmod(0o700)
    seed, remote, repo = home / "seed", home / "remote", home / "work"
    git(home, "init", "-q", "-b", "main", seed)
    (seed / "sub").mkdir()
    (seed / "sub/file").write_text("one")
    git(seed, "add", ".")
    git(seed, "commit", "-q", "-m", "one")
    git(home, "clone", "-q", "--bare", seed, remote)
    git(home, "clone", "-q", remote.as_uri(), repo)
    git(repo, "remote", "set-url", "origin", "ssh://git@example.invalid/project")
    git(home, "clone", "-q", "--depth", "1", remote.as_uri(), home / "shallow")

    calls = {args: inspect(repo, *args)[1] for args in (
        ("departure",), ("--plain",), ("--json",), ("pause", "note"),
        ("departure", "--project", "work"))}
    assert calls == {("departure",): 18, ("--plain",): 7, ("--json",): 7, ("pause", "note"): 7,
                     ("departure", "--project", "work"): 17}, calls
    print("ok departure needs 18 Git processes in an ordinary clone and the dashboard 7")

    # The combined reply is used whole or not at all. Without it, separate queries give the
    # same report, even in a shallow clone and below the top.
    edits = ("$d", "1d", "2d", "4d", "1s/true/false/", "2s,^/,,", "s/^false$/maybe/",
             "s/^true$/maybe/", "$s/$/\\nextra/", "s/^[0-9a-f]\\{40\\}$/short/",
             "s,^refs/heads/,refs/,", "d")
    for cwd, code in ((repo, 0), (repo / "sub", 0), (home / "shallow", 2)):
        expected = inspect(cwd, "departure", "--json", code=code)[0]
        for edit in edits:
            found, count = inspect(cwd, "departure", "--json", code=code, DAMAGE=COMBINED,
                                   EDIT=edit)
            assert found == expected and count > 18, (cwd, edit, found, count)
    current = json.loads(inspect(repo, "--json")[0])["current"]
    for edit in edits:
        found = json.loads(inspect(repo, "--json", DAMAGE=COMBINED, EDIT=edit)[0])["current"]
        assert {**found, "saved": 0} == {**current, "saved": 0}, (edit, found)
        # With no other reply to replace it, the worktree stays unknown.
        found = rows(repo, 2, DAMAGE="rev-parse", EDIT="s/^/x/;" + edit)
        assert found["repository"] == ("UNKNOWN", "Git worktree unavailable"), (edit, found)
    print("ok departure and the dashboard never use part of a combined reply")

    # Facts read once must still hold at the end.
    CHANGED = ("UNKNOWN", "worktree changed during inspection")
    head = git(repo, "rev-parse", "HEAD")
    boundary = repo / ".git/shallow"
    found = rows(repo, 2, WHEN="worktree", ACT=f"echo {head} >'{boundary}'")
    assert found["snapshot"] == CHANGED, found
    boundary.unlink()
    # The index holds an undeclared repository, except while it is first listed.
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},inner")
    git(repo, "commit", "-q", "-m", "link")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "inner").mkdir()
    assert rows(repo, 1)["embedded_repos"][0] == "WARNING"
    git(repo, "update-index", "--force-remove", "inner")
    found = rows(repo, 2, WHEN="ls-files",
                 ACT=f"'{real_git}' update-index --add --cacheinfo 160000,{head},inner")
    assert found["snapshot"] == CHANGED, found
    assert rows(repo, 1)["embedded_repos"][0] == "WARNING"
    print("ok departure rechecks the evidence it reads once")
