"""Explain a HEAD whose letter case differs from the only stored branch."""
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

HINT = "HEAD differs only by letter case from a listed local branch, switch to the listed name"
ABSENT = "ref not advertised"


def git(*args, code=0):
    proc = sp.run([real_git, "-c", "maintenance.auto=false", *args], cwd=repo, env=env,
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert code is None or proc.returncode == code, (args, proc)
    return proc.stdout.decode().strip()


def inspect(code, command, *args, hide=""):
    """Run one command while Git omits the branch called hide from its lists."""
    extra = {"PATH": f"{tools}{os.pathsep}{env['PATH']}", "HIDE": hide} if hide else {}
    proc = sp.run([binary, command, *args, "--json"], cwd=repo, env={**env, **extra},
                  stdin=sp.DEVNULL, capture_output=True, timeout=30)
    report = json.loads(proc.stdout)
    assert proc.returncode == report["exit_code"] == code and not proc.stderr, proc
    if command == "departure":
        assert b"topic" not in proc.stdout.lower(), proc
    for c in report["checks"]:
        if c["id"] == "remote_commit": # Never suggest pushing the wrong name.
            assert ("hint" in c) == (c["detail"] == ABSENT), c
    return {c["id"]: (c["status"], c["detail"]) for c in report["checks"]}


def explained(expected, receipt_code=1, hide=""):
    """HEAD names Topic, which receipt never replaces with another target."""
    current = inspect(2, "departure", hide=hide)["current_branch"]
    assert current == ("UNKNOWN", HINT if expected else "branch unavailable"), current
    checks = inspect(receipt_code, "receipt", hide=hide)
    assert checks["target"] == ("PASS", "refs/heads/Topic"), checks
    assert checks["remote_commit"] == (
        "FAIL", f"{ABSENT}; {HINT}" if expected else ABSENT), checks


with tempfile.TemporaryDirectory(prefix="jalonne-branch-case-") as directory:
    root = Path(directory).resolve()
    repo, tools = root / "work", root / "tools"
    for path in (repo, tools):
        path.mkdir()
    real_git = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    (tools / "git").write_text(
        "#!/bin/sh\n"
        'case " $* " in\n'
        f"*\" for-each-ref \"*\" refs/heads \"*) '{real_git}' \"$@\" | grep -Ev \"[/\t]$HIDE(\t|\\$)\" ;;\n"
        f"*) exec '{real_git}' \"$@\" ;;\n"
        "esac\n")
    (tools / "git").chmod(0o700)
    git("init", "-q", "--bare", root / "server.git")
    git("init", "-q", "-b", "topic", ".")
    git("commit", "-q", "--allow-empty", "-m", "one")
    git("remote", "add", "origin", root / "server.git")
    git("push", "-q", "-u", "origin", "topic")

    # Packed names stay distinct on every volume. Where both are real, nothing changes.
    git("pack-refs", "--all")
    git("branch", "--no-track", "Topic")
    git("pack-refs", "--all")
    git("symbolic-ref", "HEAD", "refs/heads/Topic")
    assert inspect(0, "departure")["current_branch"] == (
        "PASS", "commits on a cached remote branch")
    assert inspect(1, "receipt")["remote_commit"] == ("FAIL", ABSENT)
    # Then hide the active one, as when a volume ignoring case opened the other.
    explained(True, hide="Topic")
    assert inspect(1, "receipt", "--branch", "other", hide="Topic")["remote_commit"] == (
        "FAIL", ABSENT)
    # The evidence must be complete and point to a single branch.
    broken = repo / ".git/refs/heads/broken"
    broken.touch()
    explained(False, hide="Topic")
    broken.unlink()
    git("branch", "--no-track", "TOPIC")
    git("pack-refs", "--all")
    explained(False, hide="Topic")
    git("update-ref", "-d", "refs/heads/TOPIC")
    git("branch", "--no-track", "topics")
    git("branch", "-m", "topic", "tepic")
    explained(False, hide="Topic")
    git("branch", "-m", "tepic", "topic")
    print("ok departure and receipt explain one branch in another letter case")

    # Packing can remove the file that both names opened. HEAD then has no commit.
    git("pack-refs", "--all")
    git("update-ref", "-d", "refs/heads/Topic")
    explained(True, receipt_code=2)
    print("ok the explanation remains once the branch is packed")

    git("symbolic-ref", "HEAD", "refs/heads/topic")
    git("commit", "-q", "--allow-empty", "-m", "loose")
    git("push", "-q", "origin", "topic")
    if not (repo / ".git/refs/heads/TOPIC").exists():
        print("skipped git switch in another letter case: this volume is case-sensitive")
    else:
        git("switch", "-q", "Topic", code=None)
        if git("symbolic-ref", "HEAD") != "refs/heads/Topic":
            print("skipped git switch in another letter case: Git refused it")
        else:
            explained(True)
            print("ok git switch in another letter case is explained")
