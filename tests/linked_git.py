"""Inspect saved worktrees whose .git is a symbolic link, and refuse replaced ones."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0, **overrides):
    proc = sp.run(args, cwd=cwd, env={**env, **overrides}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def git(cwd, *args):
    run(cwd, real_git, "-c", "maintenance.auto=false", *args)


def report(*args, code=0, **overrides):
    result = json.loads(run(root, binary, *args, "--json", code=code, **overrides))
    assert result["schema"] == 1
    return result


def relink(link, target):
    link.unlink()
    link.symlink_to(target)


def refused(code, **overrides):
    """No command may accept the saved worktree or keep part of an inspection."""
    resumed = report("resume", code=code, **overrides)
    assert resumed["current"] is None and resumed["changed"] is None
    assert resumed["session"]["note"] == "private-note"
    if overrides:
        restore()
    assert not run(root, binary, "resume", "--path", code=code, **overrides)
    if overrides:
        restore()
    error = report("resume", "--changes", code=2, **overrides)
    assert set(error) == {"schema", "error", "error_code"}
    # Without overrides the worktree is unusable before the command starts.
    assert error["error_code"] == ("changed_during_inspection" if overrides else
                                   "worktree_unavailable"), error
    if overrides:
        restore()
    row, = report("sweep", code=2, **overrides)["projects"]
    assert row["status"] == "UNKNOWN" and row["current"] is None
    assert row["changed"] is None and row["cached_upstream"] is None
    if overrides:
        restore()
    checks = report("departure", "--project", "saved", code=2, **overrides)["checks"]
    assert {"id": "repository", "status": "UNKNOWN"}.items() <= checks[-1].items()
    if overrides:
        restore()


with tempfile.TemporaryDirectory(prefix="jalonne-linked-git-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed, saved, other = root / "seed", root / "saved", root / "other"
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "base")
    for repo in (saved, other):
        git(root, "clone", seed, repo)
        (repo / ".git").rename(root / f"{repo.name}-git")
        (repo / ".git").symlink_to(f"../{repo.name}-git")
    marker, data = saved / ".git", root / "saved-git"
    run(saved, binary, "pause", "private-note")

    def accepted():
        resumed = report("resume")
        assert resumed["changed"] is False
        assert resumed["current"] == {**resumed["current"], "root": str(saved),
                                      "staged": 0, "modified": 0, "untracked": 0}
        assert run(root, binary, "resume", "--path") == os.fsencode(saved) + b"\n"
        assert report("resume", "--changes")["changes"] == []
        assert report("sweep")["projects"][0]["status"] == "CLEAN"
        assert report("departure", "--project", "saved")["exit_code"] == 0

    # Relative, absolute and chained links, and a link to a .git file.
    hop, gitfile = root / "hop", root / "gitfile"
    hop.symlink_to("saved-git")
    gitfile.write_text(f"gitdir: {data}\n")
    accepted()
    for target in (data, "../hop", gitfile):
        relink(marker, target)
        accepted()

    (saved / "work").touch()
    assert report("resume")["current"]["untracked"] == 1
    assert report("sweep", code=1)["projects"][0]["status"] == "REVIEW"
    git(saved, "add", "work")
    git(saved, "commit", "-m", "later")
    assert report("resume")["changed"] is True
    assert report("resume", "--changes")["changes"] == [{"status": "A", "path": "work"}]
    git(saved, "reset", "--hard", "HEAD~1")

    # Dangling and circular links, and a link to neither a directory nor a file.
    for target in ("../absent", ".git", os.devnull):
        relink(marker, target)
        refused(1)
    relink(marker, "../hop")
    accepted()

    # Replace one element at the first Git command, so that every query sees the
    # replacement, or at the first HEAD query, so that only later ones do. The
    # other repository is clean, while the saved worktree has a file that a
    # mixed result could hide.
    (saved / "work").touch()
    bin_dir, done = root / "bin", root / "done"
    bin_dir.mkdir()
    replace = root / "replace.py"
    replace.write_text(
        "from pathlib import Path\n"
        "import sys\n"
        "case, root = sys.argv[1], Path(sys.argv[2])\n"
        "saved, marker, away = root / 'saved', root / 'saved/.git', root / 'away'\n"
        "def swap(one, two):\n"
        "    (root / one).rename(root / 'parked')\n"
        "    (root / two).rename(root / one)\n"
        "    (root / 'parked').rename(root / two)\n"
        "if case == 'link':\n"
        "    swap('saved/.git', 'other/.git')\n"
        "elif case == 'same':\n"
        "    swap('saved/.git', 'twin')\n"
        "elif case == 'hop':\n"
        "    (root / 'hop').unlink()\n"
        "    (root / 'hop').symlink_to('other-git')\n"
        "elif case == 'target':\n"
        "    swap('saved-git', 'other-git')\n"
        "elif case == 'worktree':\n"
        "    swap('saved', 'other')\n"
        "elif case == 'root':\n"
        "    saved.rename(away)\n"
        "    saved.mkdir()\n"
        "    (away / '.git').rename(marker)\n"
        "elif case == 'directory':\n"
        "    marker.unlink()\n"
        "    (root / 'other-git').rename(marker)\n"
        "elif case == 'dangling':\n"
        "    (root / 'saved-git').rename(away)\n"
        "(root / 'done').touch()\n"
    )
    wrapper = bin_dir / "git"
    wrapper.write_text(
        "#!/bin/sh\n"
        "case \" $* \" in *\" $QUERY \"*)\n"
        f"    [ -e {shlex.quote(str(done))} ] || {shlex.join([sys.executable, '-B', str(replace)])}"
        f" \"$SWAP\" {shlex.quote(str(root))} || exit 99;;\n"
        "esac\n"
        f"exec {shlex.quote(real_git)} \"$@\"\n"
    )
    wrapper.chmod(0o700)
    path = f"{bin_dir}{os.pathsep}{env['PATH']}"
    # Moved into the worktree, this link leads to the same repository. That is
    # harmless, but still a replacement.
    (root / "twin").symlink_to("../saved-git")

    def swap_back(one, two):
        one.rename(root / "parked")
        two.rename(one)
        (root / "parked").rename(two)

    def root_back():
        marker.rename(root / "away/.git")
        saved.rmdir()
        (root / "away").rename(saved)

    undo = {
        "link": lambda: swap_back(marker, other / ".git"),
        "same": lambda: swap_back(marker, root / "twin"),
        "hop": lambda: relink(hop, "saved-git"),
        "target": lambda: swap_back(data, root / "other-git"),
        "worktree": lambda: swap_back(saved, other),
        "root": root_back,
        "directory": lambda: (marker.rename(root / "other-git"), marker.symlink_to("../hop")),
        "dangling": lambda: (root / "away").rename(data),
    }
    for case, action in undo.items():
        def restore():
            done.unlink()
            action()
        for query in ("--show-toplevel", "HEAD^{commit}"):
            refused(1, PATH=path, SWAP=case, QUERY=query)
    assert report("resume")["current"]["untracked"] == 1
    print("ok saved worktrees with a linked .git open, and replaced links are refused")
