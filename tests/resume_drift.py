"""Reject resume results when the saved worktree path changes mid-check."""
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


with tempfile.TemporaryDirectory(prefix="jalonne-resume-drift-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", LC_ALL="C", GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "remote"
    target = root / "saved-worktree"
    replacement = root / "private-replacement"
    parked = root / "private-parked"
    caller = root / "caller"
    caller.mkdir()
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "base")
    git(root, "clone", "--bare", seed, remote)
    for repo in (target, replacement):
        git(root, "clone", remote, repo)
    run(target, binary, "pause", "private-note")
    (target / "private-original-work").touch()
    (replacement / "private-replacement-file").touch()
    git(replacement, "add", "private-replacement-file")
    git(replacement, "commit", "-m", "replacement")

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
        "trigger = os.environ.get('SWAP_TRIGGER')\n"
        "hit = (trigger == 'status' and 'status' in sys.argv) or (\n"
        "    trigger == 'head' and 'HEAD^{commit}' in sys.argv)\n"
        "if hit and not swapped.exists():\n"
        "    target.rename(parked)\n"
        "    replacement.rename(target)\n"
        "    swapped.write_text('done')\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    path = f"{wrapper_dir}{os.pathsep}{env['PATH']}"

    def restore():
        target.rename(replacement)
        parked.rename(target)
        swapped.unlink()

    raw = run(caller, binary, "resume", "--json", code=1, PATH=path,
              SWAP_TRIGGER="status")
    report = json.loads(raw)
    assert report["schema"] == 1 and report["current"] is None
    assert report["changed"] is None and report["session"]["note"] == "private-note"
    assert swapped.exists() and (parked / "private-original-work").is_file()
    assert b"private-replacement-file" not in raw
    restore()

    # Path lookup stops at the commit and must not print a path once
    # that inspection observes a persistent replacement.
    raw = run(caller, binary, "resume", "--path", code=1, PATH=path,
              SWAP_TRIGGER="head")
    assert not raw and swapped.exists() and (parked / "private-original-work").is_file()
    restore()

    # An unreadable commit relaxes path lookup only while the saved root keeps
    # its identity. A replacement during that inspection still prints nothing.
    head = run(target, real_git, "rev-parse", "HEAD").decode().strip()
    commit = target / ".git" / "objects" / head[:2] / head[2:]
    lost = root / "lost-commit"
    commit.rename(lost)
    assert run(caller, binary, "resume", "--path") == os.fsencode(target) + b"\n"
    raw = run(caller, binary, "resume", "--path", code=1, PATH=path,
              SWAP_TRIGGER="head")
    assert not raw and swapped.exists()
    restore()
    lost.rename(commit)

    # The replacement has a committed path absent from the pinned original.
    # A comparison must discard the complete in-memory list when the final
    # saved-path identity check detects the rename.
    raw = run(caller, binary, "resume", "--changes", "--json", code=2,
              PATH=path, SWAP_TRIGGER="head")
    report = json.loads(raw)
    assert set(report) == {"schema", "error", "error_code"} and report["schema"] == 1
    assert report["error_code"] == "changed_during_inspection"
    assert b"private-replacement-file" not in raw
    assert b"private-note" not in raw and os.fsencode(root) not in raw
    assert swapped.exists() and (parked / "private-original-work").is_file()
    print("ok resume pins saved worktree state, path and committed comparison")
