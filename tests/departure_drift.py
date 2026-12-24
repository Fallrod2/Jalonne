"""Behind-only branches warn, and each kind of mid-inspection change is UNKNOWN."""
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


def git(cwd, *args):
    proc = sp.run([real_git, "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  stdin=sp.DEVNULL, check=True, capture_output=True, timeout=15)
    return proc.stdout.decode().rstrip()


def departure(cwd, code, **overrides):
    proc = sp.run([binary, "departure", "--json"], cwd=cwd, env={**env, **overrides},
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    for marker in (b"private-", os.fsencode(root)):
        assert marker not in proc.stdout + proc.stderr
    assert not proc.stderr
    report = json.loads(proc.stdout)
    assert proc.returncode == report["exit_code"] == code, report
    return {item["id"]: item["status"] for item in report["checks"]}


def alerts(checks):
    return {key: state for key, state in checks.items() if state not in ("PASS", "SKIPPED")}


def clone(name):
    repo = root / f"private-{name}"
    git(root, "clone", remote, repo)
    assert not alerts(departure(repo, 0))
    return repo


def child_commit(repo):
    """Return an unreferenced child of HEAD with the same tree."""
    return git(repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "private-child")


def observed(repo):
    return (git(repo, "symbolic-ref", "--short", "HEAD"), git(repo, "rev-parse", "HEAD"),
            git(repo, "status", "--porcelain"))


with tempfile.TemporaryDirectory(prefix="jalonne-departure-drift-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "private-remote.git"
    git(root, "init", "-b", "main", seed)
    (seed / "private-tracked").write_text("base\n")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "private-base")
    git(seed, "commit", "--allow-empty", "-m", "private-next")
    git(root, "clone", "--bare", seed, remote)

    repo = clone("behind")
    git(repo, "update-ref", "refs/remotes/origin/main", child_commit(repo))
    assert alerts(departure(repo, 1)) == {"current_branch": "WARNING"}
    print("ok departure warns when the current branch is behind its cached upstream")

    repo = clone("older")
    git(repo, "branch", "private-older", "HEAD~1")
    git(repo, "branch", "--set-upstream-to=origin/main", "private-older")
    assert alerts(departure(repo, 1)) == {"other_branches": "WARNING"}
    print("ok departure warns when another branch is only behind")

    # The worktree query runs between the two snapshots. The shim changes the
    # repository there, or makes the second snapshot fail at its first query.
    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    changed = root / "change-complete"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "from pathlib import Path\n"
        "import subprocess\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        f"changed = Path({str(changed)!r})\n"
        "kind = os.environ.get('DRIFT')\n"
        "def git(*args):\n"
        "    subprocess.run([real, *args], check=True, stdout=subprocess.DEVNULL)\n"
        "if kind == 'final' and changed.exists() and '--show-toplevel' in sys.argv:\n"
        "    raise SystemExit(128)\n"
        "if kind and 'worktree' in sys.argv and 'list' in sys.argv and not changed.exists():\n"
        "    if kind == 'staged':\n"
        "        Path('private-staged').write_text('new')\n"
        "        git('add', 'private-staged')\n"
        "    elif kind == 'modified':\n"
        "        Path('private-tracked').write_text('private-edit')\n"
        "    elif kind == 'untracked':\n"
        "        Path('private-new').write_text('new')\n"
        "    elif kind == 'branch':\n"
        "        git('symbolic-ref', 'HEAD', 'refs/heads/private-twin')\n"
        "    elif kind == 'head':\n"
        "        git('update-ref', 'refs/heads/main', os.environ['NEXT_HEAD'])\n"
        "    changed.touch()\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    wrapped = str(wrapper_dir) + os.pathsep + env["PATH"]

    for kind in ("staged", "modified", "untracked", "branch", "head", "final"):
        repo = clone(kind)
        git(repo, "branch", "private-twin", "origin/main")
        following = child_commit(repo)
        head = git(repo, "rev-parse", "HEAD")
        checks = departure(repo, 2, PATH=wrapped, DRIFT=kind, NEXT_HEAD=following)
        assert alerts(checks) == {"snapshot": "UNKNOWN"}, (kind, checks)
        # Exactly the named field moved.
        assert changed.exists(), kind
        assert observed(repo) == (
            "private-twin" if kind == "branch" else "main",
            following if kind == "head" else head,
            {"staged": "A  private-staged", "modified": " M private-tracked",
             "untracked": "?? private-new"}.get(kind, ""),
        ), (kind, observed(repo))
        changed.unlink()
        print("ok departure reports snapshot UNKNOWN after drift:", kind)
