"""Departure and receipt explain staged deletions that come from a missing index."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")
RESTORE = "git restore --source=HEAD --staged --worktree :/"


def git(cwd, *args, code=0):
    proc = sp.run(["git", "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stderr)
    return proc.stdout.decode()


def report(cwd, *args, **extra):
    """The checks by ID and the exit code, after comparing the hints of both reports."""
    json_run, plain = (sp.run([binary, *args, *option], cwd=cwd, env=env | extra,
                              stdin=sp.DEVNULL, capture_output=True, timeout=30)
                       for option in (("--json",), ()))
    assert not json_run.stderr + plain.stderr, (json_run.stderr, plain.stderr)
    assert json_run.returncode == plain.returncode
    data = json.loads(json_run.stdout)
    assert data["exit_code"] == plain.returncode
    text = plain.stdout.decode()
    for row in data["checks"]:
        for line in filter(None, row.get("hint", "").split("\n")):
            assert f"  {line}\n" in text or f"hint: {line}\n" in text, (line, text)
    return {row["id"]: row for row in data["checks"]}, plain.returncode


def advised(cwd, expected, *departure, **extra):
    """Whether each command advises not to commit, on the row that counts staged files."""
    for args in (("departure", *departure), ("receipt", "--offline")):
        checks, _ = report(cwd, *args, **extra)
        found = [i for i, row in checks.items() if RESTORE in row.get("hint", "")]
        if not expected:
            assert not found, (args, found)
            continue
        row = "worktree" if "worktree" in checks else "staged"
        assert found == [row] and checks[row]["status"] == expected, (args, checks)
        hint = checks[row]["hint"].lower()
        assert hint.startswith("do not commit"), hint
        assert hint.index("save any file") < hint.index(RESTORE.lower()), hint


def staged(cwd, count, untracked):
    checks, code = report(cwd, "departure")
    assert checks["staged"]["detail"] == str(count), checks
    assert untracked in (None, int(checks["untracked"]["detail"])), checks
    assert checks["staged"]["status"] == ("WARNING" if count else "PASS")
    checks, exit_code = report(cwd, "receipt")
    assert checks["staged"]["detail"] == ("changes staged" if count else "none"), checks
    return code, exit_code


with tempfile.TemporaryDirectory(prefix="jalonne-index-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), XDG_STATE_HOME=str(tmp / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_CEILING_DIRECTORIES=str(tmp.parent), LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    server, author, clone = tmp / "server.git", tmp / "author", tmp / "clone"
    git(tmp, "init", "--bare", "-b", "main", str(server))
    git(tmp, "init", "-b", "main", str(author))
    (author / "src").mkdir()
    for name, text in ((".gitattributes", "*.x filter=big\n"), ("a.x", "1\n"), ("src/main.c", "2\n")):
        (author / name).write_text(text)
    git(author, "remote", "add", "origin", str(server))
    git(author, "add", ".")
    git(author, "commit", "-m", "base")
    git(author, "push", "-u", "origin", "main")
    assert staged(author, 0, 0) == (0, 0)
    advised(author, None)

    # The checkout at the end of this clone fails, as after a failed Git LFS download.
    failing = ("-c", "filter.big.required=true", "-c", "filter.big.smudge=false")
    git(tmp, *failing, "clone", str(server), str(clone), code=128)
    index = clone / ".git/index"
    assert not index.exists()
    assert staged(clone, 3, None) == (1, 1)  # Git can write some files before it stops.
    advised(clone, "WARNING")
    # While the filter still fails, so does the advice, and the alert stays.
    git(clone, *failing, *RESTORE.split()[1:], code=128)
    assert not index.exists()
    advised(clone, "WARNING")
    # The command that Git suggests brings the files back without an index.
    git(clone, "restore", "--source=HEAD", ":/")
    assert not index.exists() and (clone / "src/main.c").exists()
    assert staged(clone, 3, 3) == (1, 1)
    advised(clone, "WARNING")
    advised(clone / "src", "WARNING")
    # Now a configured filter keeps the changes from being counted.
    git(clone, "config", "filter.big.clean", "cat")
    advised(clone, "UNKNOWN")
    git(clone, "config", "--unset", "filter.big.clean")
    # A saved project gets the same advice from another folder.
    assert sp.run([binary, "pause"], cwd=clone, env=env, stdin=sp.DEVNULL, capture_output=True,
                  timeout=30).returncode == 0
    checks, _ = report(tmp, "departure", "--project", "clone")
    assert RESTORE in checks["staged"]["hint"], checks
    # A variable that names another index says nothing about this clone.
    advised(clone, None, GIT_INDEX_FILE=str(tmp / "no-index"))

    # Follow the advice from a subfolder.
    git(clone / "src", *RESTORE.split()[1:])
    assert index.exists() and staged(clone, 0, 0) == (0, 0)
    advised(clone, None)
    print("ok a clone whose checkout failed gets advice that repairs it")

    # Deletions that somebody staged leave an index, even an empty one.
    git(clone, "rm", "-r", "--cached", ".")
    assert index.exists() and staged(clone, 3, 3) == (1, 1)
    advised(clone, None)
    git(clone, "reset")
    print("ok staged deletions keep their text")

    # Each linked worktree has its own index, and its .git is a file.
    linked = tmp / "linked"
    git(clone, "worktree", "add", "--no-checkout", "-b", "linked", str(linked))
    assert (linked / ".git").is_file() and not (clone / ".git/worktrees/linked/index").exists()
    advised(linked, "WARNING")
    advised(clone, None)
    git(linked, *RESTORE.split()[1:])
    git(linked, "rm", "--cached", "a.x")
    index.unlink()
    advised(linked, None)
    advised(clone, "WARNING")
    # A bare repository has no index, and neither has it any worktree to compare.
    advised(server, None)
    beside = tmp / "beside"
    git(server, "worktree", "add", str(beside), "main")
    git(beside, "rm", "--cached", "a.x")
    advised(beside, None)
    # Without a commit, a missing index is normal.
    empty = tmp / "empty"
    git(tmp, "init", "-b", "main", str(empty))
    (empty / "file").write_text("x\n")
    advised(empty, None)
    git(empty, "config", "filter.big.clean", "cat")
    (empty / ".gitattributes").write_text("* filter=big\n")
    advised(empty, None)
    assert not (empty / ".git/index").exists()
    git(clone, "symbolic-ref", "HEAD", "refs/heads/unborn")
    advised(clone, None)
    print("ok linked worktrees, bare repositories and unborn branches")
