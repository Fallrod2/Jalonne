"""Keep a sweep on the paused worktree when its saved path is replaced."""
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
    return proc.stdout


def git(cwd, *args):
    run(cwd, real_git, "-c", "maintenance.auto=false", *args)


with tempfile.TemporaryDirectory(prefix="jalonne-sweep-drift-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "remote"
    target = root / "saved-worktree"
    replacement = root / "private-replacement"
    parked = root / "private-parked"
    caller = root / "private-caller"
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "base")
    git(root, "clone", "--bare", seed, remote)
    for repo in (target, replacement, caller):
        git(root, "clone", remote, repo)
    run(target, binary, "pause", "secret-note")
    (target / "private-original-work").touch()
    (caller / "caller-one").touch()
    (caller / "caller-two").touch()

    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    swapped = root / "swap-complete"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "import os\n"
        "from pathlib import Path\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        f"target = Path({str(target)!r})\n"
        f"replacement = Path({str(replacement)!r})\n"
        f"parked = Path({str(parked)!r})\n"
        f"swapped = Path({str(swapped)!r})\n"
        "if 'status' in sys.argv and not swapped.exists():\n"
        "    target.rename(parked)\n"
        "    replacement.rename(target)\n"
        "    swapped.write_text('done')\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    path = f"{wrapper_dir}{os.pathsep}{env['PATH']}"
    raw = run(caller, binary, "sweep", "--json", code=2, PATH=path)
    report = json.loads(raw)
    assert report["schema"] == 1 and report["offline"] and report["exit_code"] == 2
    row, = report["projects"]
    assert row["status"] == "UNKNOWN"
    # A completed observation may be retained, but it must describe the pinned
    # original (one untracked file), never the clean replacement or caller.
    if row["current"] is not None:
        assert row["current"]["untracked"] == 1, row
    assert swapped.exists()
    assert (parked / "private-original-work").is_file()
    assert not (target / "private-original-work").exists()
    for marker in (b"secret-note", b"private-replacement", b"private-parked",
                   b"private-caller", b"caller-one", b"caller-two"):
        assert marker not in raw

    # Plain output names the selected project, but omits its absolute root,
    # note and all details from the replacement and caller repositories.
    target.rename(replacement)
    parked.rename(target)
    swapped.unlink()
    plain = run(caller, binary, "sweep", code=2, PATH=path)
    assert b"saved-worktree" in plain and os.fsencode(root) not in plain
    for marker in (b"secret-note", b"private-replacement", b"private-parked",
                   b"private-caller", b"caller-one", b"caller-two"):
        assert marker not in plain
    assert swapped.exists() and (parked / "private-original-work").is_file()
    print("ok sweep pins a saved worktree across path replacement")
