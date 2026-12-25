"""Modified submodules are counted with the settings of the scan, or not at all."""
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

UNKNOWN = "cannot tell how many modified entries are submodules"
# Keep the options of the two commands that compare files.
options_shim = """#!/bin/sh
case " $* " in
    *' status '*) printf 'status %s\\n' "$*" >> "$LOG";;
    *' diff-files '*) printf 'count %s\\n' "$*" >> "$LOG";;
esac
exec "$REAL_GIT" "$@"
"""
# Change a setting just after the first scan.
shim = """#!/bin/sh
"$REAL_GIT" "$@" || exit $?
case " $* " in *' status '*)
    if [ ! -e "$ONCE" ]; then : > "$ONCE"; eval "$CHANGE"; fi;;
esac
"""


def run(cwd, *args, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode in (code if type(code) is tuple else (code,)), (
        args, code, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).decode()


def index(tree):
    return Path(git(tree, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())


def count(tree, cwd, *args, code=(1, 2), **extra):
    # The same index time in every run.
    os.utime(index(tree), (978307200, 978307200))
    found = json.loads(run(cwd, binary, *args, "--json", code=code, **extra))["checks"]
    assert not ran.exists(), (cwd, args)
    rows = {item["id"]: item for item in found}
    assert rows["staged"]["status"] == "PASS", rows
    return rows.get("submodule_changes", {}).get("detail")


def places(tree, name):
    """The commands that count, from the top, a nested folder and another directory."""
    for cwd in (tree, tree / "a/deep"):
        yield cwd, ("departure",)
        yield cwd, ("receipt", "--offline")
    yield root, ("departure", "--project", name)


def settings(line):
    """The -c options in order. Only status lists untracked files."""
    words = line.split()
    return [value for option, value in zip(words, words[1:])
            if option == "-c" and value != "core.untrackedCache=false"]


with tempfile.TemporaryDirectory(prefix="jalonne-settings-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    ran, info = root / "RAN", root / "work/.git/info/attributes"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=str(root / "gitconfig"), GIT_CONFIG_NOSYSTEM="1",
               GIT_ATTR_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    (root / "gitconfig").touch()
    work, linked, remote = root / "work", root / "linked", root / "remote.git"
    git(root, "init", "-q", "-b", "main", work)
    (work / "a/deep").mkdir(parents=True)
    for name in ("a.c", "b.txt", "a/deep/c.c"):
        (work / name).write_text("text\n")
    for name in ("one", "two"):
        git(root, "init", "-q", "-b", "main", work / name)
        git(work / name, "commit", "-q", "--allow-empty", "-m", "first")
    git(work, "-c", "advice.addEmbeddedRepo=false", "add", ".")
    git(work, "commit", "-qm", "base")
    git(root, "init", "-q", "--bare", remote)
    git(work, "remote", "add", "origin", remote)
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "worktree", "add", "-q", "-b", "side", linked, "main")
    git(linked, "push", "-q", "-u", "origin", "side")
    for tree in (work, linked):
        run(tree, binary, "pause", "note")
        (tree / "b.txt").write_text("edit\n")
    # Another commit in one of the two submodules of each worktree.
    git(work / "one", "commit", "-q", "--allow-empty", "-m", "second")
    git(root, "init", "-q", "-b", "main", linked / "one")
    git(linked / "one", "commit", "-q", "--allow-empty", "-m", "other")
    trees = (work, "work"), (linked, "linked")
    wanted = "1 of the modified entries is a submodule"

    git(work, "config", "filter.fixture.clean", f"touch '{ran}'; cat")
    for tree, name in trees:
        for cwd, args in places(tree, name):
            assert count(tree, cwd, *args) == wanted, (cwd, args)
    print("ok count with an unselected driver")

    if not (work / ".GIT").exists():
        git(work, "config", "core.ignoreCase", "true")
        info.write_text("*.C filter=fixture\n")
        for tree, name in trees:
            for cwd, args in places(tree, name):
                assert count(tree, cwd, *args) == wanted, (cwd, args)
        info.unlink()
        git(work, "config", "--unset", "core.ignoreCase")
        print("ok count with the case setting of the scan")

    helper = root / "bin/git"
    helper.parent.mkdir()
    path = f"{helper.parent}{os.pathsep}{env['PATH']}"
    helper.write_text(options_shim)
    helper.chmod(0o700)
    log = root / "log"
    spelled = linked / ".GIT"
    for same in (False, True):
        if same and not spelled.exists():
            os.link(linked / ".git", spelled) # As on a case-insensitive volume.
            git(work, "config", "core.ignoreCase", "true")
        for cwd, args in places(linked, "linked"):
            log.write_text("")
            assert count(linked, cwd, *args, PATH=path, REAL_GIT=real_git, LOG=str(log)) == wanted
            lines = log.read_text().splitlines()
            scan = next(line for line in lines if line.startswith("status "))
            counted, = (line for line in lines if line.startswith("count "))
            assert settings(scan) == settings(counted), (scan, counted)
            assert "filter.fixture.clean=" in settings(counted), counted
            assert ("core.ignoreCase=false" in counted) != spelled.exists(), counted
    if spelled.stat().st_nlink > 1:
        spelled.unlink()
        git(work, "config", "--unset", "core.ignoreCase")
    print("ok same options for the scan and the count")

    helper.write_text(shim)
    once = root / "ONCE"
    late = dict(PATH=path, REAL_GIT=real_git,
                ONCE=str(once), PROGRAM=f"touch '{ran}'; cat", INFO=str(info), WORK=str(work))
    select = "printf '*.c filter=%s\\n' {} > \"$INFO\""
    for label, change in (
            ("attributes", select.format("fixture")),
            ("driver", '"$REAL_GIT" -C "$WORK" config filter.new.clean "$PROGRAM"; ' +
             select.format("new"))):
        for tree, name in trees:
            for cwd, args in places(tree, name):
                assert count(tree, cwd, *args, CHANGE=change, **late) == UNKNOWN, (label, cwd, args)
                assert once.exists() and info.exists()
                once.unlink()
                info.unlink()
                if label == "driver":
                    git(work, "config", "--unset", "filter.new.clean")
        print("ok no count after a change of", label)
