"""Conditions that must keep a paused project from being reported CLEAN."""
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


def run(cwd, *args, code=0, **overrides):
    proc = sp.run(args, cwd=cwd, env={**env, **overrides}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr, proc.stdout[:600])
    return proc


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).stdout.decode().strip()


def sweep(case, code, **overrides):
    """Inspect the only project paused in this case's private state."""
    proc = run(root, binary, "sweep", "--json", code=code, HOME=str(case), **overrides)
    for marker in (b"private-note", b"private-twin", b"private-filter"):
        assert marker not in proc.stdout + proc.stderr
    report = json.loads(proc.stdout)
    assert report["exit_code"] == code and report["offline"]
    row, = report["projects"]
    assert row["status"] == {0: "CLEAN", 1: "REVIEW", 2: "UNKNOWN"}[code], row
    return row


def paused(name, *clone_options):
    case = root / name
    case.mkdir()
    repo = case / "worktree"
    git(root, "clone", *clone_options, remote.as_uri(), repo)
    run(repo, binary, "pause", "private-note", HOME=str(case))
    return case, repo


def child_commit(repo):
    """Return an unreferenced child of HEAD with the same tree."""
    return git(repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "child")


def clean(name):
    case, repo = paused(name)
    row = sweep(case, 0)
    assert not row["changed"] and row["cached_upstream"] == {"ahead": 0, "behind": 0}, row
    return case, repo


with tempfile.TemporaryDirectory(prefix="jalonne-sweep-guards-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "remote.git"
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "base")
    git(seed, "commit", "--allow-empty", "-m", "next")
    git(root, "clone", "--bare", seed, remote)

    # A selected filter leaves the worktree status unknown.
    case, repo = clean("filter")
    (repo / ".git/info/attributes").write_text("* filter=private-filter\n")
    (repo / "selected").touch()
    git(repo, "config", "filter.private-filter.clean", "touch FILTER_RAN")
    row = sweep(case, 2)
    assert not row["changed"] and row["cached_upstream"] == {"ahead": 0, "behind": 0}, row
    assert not (repo / "FILTER_RAN").exists()
    print("ok sweep reports an unknown worktree status")

    # A new commit already in the cached upstream still changed since the pause.
    case, repo = clean("revision")
    git(repo, "commit", "--allow-empty", "-m", "published")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    row = sweep(case, 1)
    assert row["changed"] and row["cached_upstream"] == {"ahead": 0, "behind": 0}, row
    assert [row["current"][key] for key in ("staged", "modified", "untracked")] == [0, 0, 0]
    print("ok sweep reviews a revision change with a clean tree")

    case, repo = clean("behind")
    git(repo, "update-ref", "refs/remotes/origin/main", child_commit(repo))
    row = sweep(case, 1)
    assert not row["changed"] and row["cached_upstream"] == {"ahead": 0, "behind": 1}, row
    print("ok sweep reviews a project that is only behind")

    case, repo = paused("shallow", "--depth", "1")
    assert git(repo, "rev-parse", "--is-shallow-repository") == "true"
    # Equal commits need no history. Any other relation does.
    row = sweep(case, 0)
    assert not row["changed"] and row["cached_upstream"] == {"ahead": 0, "behind": 0}, row
    git(repo, "update-ref", "refs/remotes/origin/main", child_commit(repo))
    row = sweep(case, 2)
    assert not row["changed"] and row["cached_upstream"] is None, row
    print("ok sweep suppresses cached counts on shallow history")

    # Move the branch or commit just after the counts, before the final recheck.
    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "import subprocess\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        "if 'rev-list' in sys.argv and '--count' in sys.argv:\n"
        "    code = subprocess.run([real, *sys.argv[1:]]).returncode\n"
        "    subprocess.run([real, *os.environ['MOVE'].split()], check=True,\n"
        "                   stdout=subprocess.DEVNULL)\n"
        "    raise SystemExit(code)\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    wrapped = str(wrapper_dir) + os.pathsep + env["PATH"]

    for kind in ("branch", "head"):
        case, repo = clean(f"moving-{kind}")
        head = git(repo, "rev-parse", "HEAD")
        if kind == "branch":
            # Same length and commit as main, so only the name comparison can differ.
            git(repo, "branch", "twin")
            move, after = "symbolic-ref HEAD refs/heads/twin", ("twin", head)
        else:
            following = child_commit(repo)
            move, after = f"update-ref refs/heads/main {following}", ("main", following)
        row = sweep(case, 2, PATH=wrapped, MOVE=move)
        assert not row["changed"] and row["cached_upstream"] is None, row
        assert (git(repo, "symbolic-ref", "--short", "HEAD"),
                git(repo, "rev-parse", "HEAD")) == after
        print("ok sweep rechecks a", kind, "move during inspection")
