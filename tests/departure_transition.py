"""Reject a departure assembled across a persistent branch transition."""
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
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).stdout.decode().strip()


with tempfile.TemporaryDirectory(prefix="jalonne-departure-transition-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "remote.git"
    repo = root / "private-saved-worktree"
    caller = root / "private-caller"
    caller.mkdir()
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "base")
    git(root, "clone", "--bare", seed, remote)
    git(root, "clone", remote, repo)
    git(repo, "switch", "-c", "private-side")
    git(repo, "commit", "--allow-empty", "-m", "private side")
    side = git(repo, "rev-parse", "HEAD")
    git(repo, "switch", "main")
    git(repo, "branch", "-D", "private-side")
    run(repo, binary, "pause", "private-note")

    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    transitioned = root / "private-transition-complete"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import os\n"
        "from pathlib import Path\n"
        "import subprocess\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        f"side = {side!r}\n"
        f"done = Path({str(transitioned)!r})\n"
        "late = 'refs/stash' in sys.argv and not done.exists()\n"
        "if late and 'LATE_CONFLICT' in os.environ:\n"
        "    subprocess.run([real, 'update-index', '--index-info'], check=True,\n"
        "                   input=os.environ['LATE_CONFLICT'].encode())\n"
        "    done.write_text('done')\n"
        "elif late:\n"
        "    subprocess.run([real, 'update-ref', 'refs/heads/private-side', side],\n"
        "                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "    subprocess.run([real, 'symbolic-ref', 'HEAD', 'refs/heads/private-side'],\n"
        "                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "    done.write_text('done')\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    wrapped_path = f"{wrapper_dir}{os.pathsep}{env['PATH']}"

    def restore():
        git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
        git(repo, "reset", "--hard", "main")
        git(repo, "update-ref", "-d", "refs/heads/private-side")
        transitioned.unlink()

    def departure(cwd, *args):
        proc = run(cwd, binary, "departure", "--json", *args, code=2, PATH=wrapped_path)
        for marker in (os.fsencode(root), b"private-note", b"private-side"):
            assert marker not in proc.stdout + proc.stderr
        report = json.loads(proc.stdout)
        assert report["schema"] == 1 and report["exit_code"] == 2
        checks = {item["id"]: item["status"] for item in report["checks"]}
        assert checks["snapshot"] == "UNKNOWN", checks
        assert checks["current_branch"] == checks["other_branches"] == "PASS", checks
        assert transitioned.exists()
        assert git(repo, "symbolic-ref", "--short", "HEAD") == "private-side"
        assert git(repo, "rev-parse", "HEAD") == side

    departure(repo)
    restore()
    departure(caller, "--project", "private-saved-worktree")
    restore()

    # With filters configured, only the index can show a late conflict.
    git(repo, "config", "filter.fixture.clean", "cat")
    (repo / "file").touch()
    blob = git(repo, "hash-object", "-w", "--no-filters", "file")
    late = "".join(f"100644 {blob} {stage}\tfile\n" for stage in (1, 2, 3))
    proc = run(repo, binary, "departure", "--json", code=2, PATH=wrapped_path, LATE_CONFLICT=late)
    checks = {item["id"]: item["status"] for item in json.loads(proc.stdout)["checks"]}
    assert checks["conflicts"] == "PASS" and checks["snapshot"] == "UNKNOWN", checks
    print("ok departure rejects a persistent branch, HEAD or conflict transition")
