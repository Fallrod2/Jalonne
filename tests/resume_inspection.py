"""Distinguish a failed saved-worktree inspection from an unavailable root."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
diagnostic = b"PRIVATE_GIT_DIAGNOSTIC_MARKER"
replacement_marker = b"PRIVATE_REPLACEMENT_MARKER"
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0, **overrides):
    proc = sp.run(args, cwd=cwd, env={**env, **overrides}, stdin=sp.DEVNULL,
                  stdout=sp.PIPE, stderr=sp.PIPE, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc


def git(cwd, *args):
    run(cwd, real_git, "-c", "maintenance.auto=false", *args)


def check_modes(code, path, warning=b"Saved worktree unavailable"):
    for mode in ((), ("--json",), ("--path",)):
        proc = run(caller, binary, "resume", *mode, code=code, PATH=path)
        for marker in (diagnostic, replacement_marker):
            assert marker not in proc.stdout + proc.stderr
        if mode == ("--json",):
            report = json.loads(proc.stdout)
            assert report["schema"] == 1
            assert report["current"] is None and report["changed"] is None
            assert not proc.stderr
        elif mode == ("--path",):
            assert not proc.stdout and proc.stderr
        else:
            assert b"RESUME" in proc.stdout and b"Warning  " + warning in proc.stdout
            assert not proc.stderr


with tempfile.TemporaryDirectory(prefix="jalonne-resume-inspection-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    caller = root / "caller"
    target = root / "saved-worktree"
    replacement = root / "replacement"
    parked = root / "parked"
    caller.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(root),
               XDG_STATE_HOME=str(root / "state"), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    for repo in (target, replacement):
        git(root, "init", "-b", "main", repo)
        git(repo, "commit", "--allow-empty", "-m", "fixture")
    (replacement / replacement_marker.decode()).touch()
    run(target, binary, "pause", "synthetic note")

    failed_git = root / "failed-git"
    failed_git.mkdir()
    (failed_git / "git").write_text(
        "#!/bin/sh\nprintf '%s\\n' PRIVATE_GIT_DIAGNOSTIC_MARKER >&2\nexit 125\n"
    )
    (failed_git / "git").chmod(0o700)
    check_modes(2, str(failed_git), b"Git could not start")

    # A root absent before inspection remains an unavailable-worktree result.
    target.rename(parked)
    check_modes(1, env["PATH"])
    parked.rename(target)

    # A parent replaced by a symlink no longer names the saved worktree, even
    # though the same directory is still reachable through it.
    db = root / "state/jarvis/sessions.v1"
    history = db.read_bytes()
    above, moved = root / "linked-parent", root / "moved-parent"
    nested = above / "nested-worktree"
    above.mkdir()
    git(root, "init", "-b", "main", nested)
    git(nested, "commit", "--allow-empty", "-m", "fixture")
    run(nested, binary, "pause", "synthetic note")
    above.rename(moved)
    above.symlink_to(moved)
    assert nested.is_dir()
    check_modes(1, env["PATH"])
    db.write_bytes(history)

    # A persistent replacement during inspection is also unavailable, not a
    # Git execution failure. Restore the disposable repositories after each mode.
    wrapper_dir = root / "swap-git"
    wrapper_dir.mkdir()
    swapped = root / "swapped"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "from pathlib import Path\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        f"target = Path({str(target)!r})\n"
        f"replacement = Path({str(replacement)!r})\n"
        f"parked = Path({str(parked)!r})\n"
        f"swapped = Path({str(swapped)!r})\n"
        "if not swapped.exists():\n"
        "    target.rename(parked)\n"
        "    replacement.rename(target)\n"
        "    swapped.touch()\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    swap_path = str(wrapper_dir) + os.pathsep + env["PATH"]
    for mode in ((), ("--json",), ("--path",)):
        proc = run(caller, binary, "resume", *mode, code=1, PATH=swap_path)
        assert replacement_marker not in proc.stdout + proc.stderr
        if mode == ("--json",):
            report = json.loads(proc.stdout)
            assert report["schema"] == 1
            assert report["current"] is None and report["changed"] is None
            assert not proc.stderr
        elif mode == ("--path",):
            assert not proc.stdout and proc.stderr
        else:
            assert b"Saved worktree unavailable" in proc.stdout and not proc.stderr
        assert swapped.exists()
        target.rename(replacement)
        parked.rename(target)
        swapped.unlink()

    # A readable revision with unreadable changes is incomplete evidence. The
    # report still carries the note and revision; path lookup needs neither count.
    def unknown_counts():
        plain = run(caller, binary, "resume", code=2)
        assert (b"changes unknown\nWarning  Git " in plain.stdout and
                b"\nNote     synthetic note" in plain.stdout and not plain.stderr), plain
        proc = run(caller, binary, "resume", "--json", code=2)
        report = json.loads(proc.stdout)
        assert report["session"]["note"] == "synthetic note" and not proc.stderr
        assert report["current"]["head"] == report["session"]["head"]
        assert all(report["current"][k] == -1 for k in ("staged", "modified", "untracked"))
        assert report["changed"] is False
        assert run(caller, binary, "resume", "--path").stdout == os.fsencode(target) + b"\n"

    (target / ".git/info/attributes").write_text("* filter=fixture\n")
    (target / "selected").touch()
    git(target, "config", "filter.fixture.clean", "false")
    unknown_counts()
    git(target, "config", "--unset", "filter.fixture.clean")
    (target / "selected").unlink()
    run(caller, binary, "resume")
    (target / ".git/index").write_bytes(b"corrupt")
    unknown_counts()

    # Path lookup never starts the scan, so a stalled one cannot delay it. Every
    # other form still reports the counts, or their absence.
    (target / ".git/index").unlink()
    git(target, "reset", "-q")
    (target / "edit").touch()
    calls = root / "calls"
    slow_dir = root / "slow-git"
    slow_dir.mkdir()
    (slow_dir / "git").write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' \"$*\" >> {shlex.quote(str(calls))}\n"
        "case \" $* \" in *' status '*) sleep 30;; esac\n"
        f"exec {shlex.quote(real_git)} \"$@\"\n")
    (slow_dir / "git").chmod(0o700)
    slow_path = str(slow_dir) + os.pathsep + env["PATH"]
    assert run(caller, binary, "resume", "--path", PATH=slow_path).stdout == \
        os.fsencode(target) + b"\n"
    commands = calls.read_text()
    assert "--show-toplevel" in commands and "HEAD^{commit}" in commands, commands
    assert "status" not in commands and "config" not in commands, commands
    assert json.loads(run(caller, binary, "resume", "--json").stdout)["current"]["untracked"] == 1
    assert b"0 staged  0 modified  1 untracked" in run(caller, binary, "resume").stdout

    # If the final identity check itself fails, the root is no longer confirmed.
    # Permission bits do not restrict root, so skip this case there.
    if os.geteuid():
        parent = root / "parent"
        parent.mkdir()
        guarded = parent / "guarded"
        git(root, "init", "-b", "main", guarded)
        git(guarded, "commit", "--allow-empty", "-m", "fixture")
        run(guarded, binary, "pause", "synthetic note")
        lock_dir = root / "lock-git"
        lock_dir.mkdir()
        (lock_dir / "git").write_text(
            f"#!{sys.executable}\n"
            "import os\n"
            "import sys\n"
            "if 'HEAD^{commit}' in sys.argv:\n"
            f"    os.chmod({str(parent)!r}, 0)\n"
            "    sys.exit(125)\n"
            f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n"
        )
        (lock_dir / "git").chmod(0o700)
        try:
            proc = run(caller, binary, "resume", "--path", code=2,
                       PATH=str(lock_dir) + os.pathsep + env["PATH"])
            assert not proc.stdout and proc.stderr
            assert not parent.stat().st_mode & 0o777
        finally:
            parent.chmod(0o700)

    print("ok resume distinguishes Git failure from unavailable saved roots")
