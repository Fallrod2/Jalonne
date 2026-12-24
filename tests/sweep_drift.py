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
    assert row["status"] == "UNKNOWN" and row["reason"] == "changed_during_inspection"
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
    # The row shows nothing observed during the change, only the reason.
    assert b"saved-worktree   worktree changed during inspection\n" in plain
    for marker in (b"secret-note", b"private-replacement", b"private-parked",
                   b"private-caller", b"caller-one", b"caller-two"):
        assert marker not in plain
    assert swapped.exists() and (parked / "private-original-work").is_file()
    print("ok sweep pins a saved worktree across path replacement")

    # An edit saved after the first scan, while the rest of the row is being
    # collected, must not be reported with the earlier clean counts.
    def shim(name, body):
        folder = root / name
        folder.mkdir()
        script = folder / "git"
        script.write_text("#!/usr/bin/env python3\nimport os\nfrom pathlib import Path\n"
                          "import subprocess\nimport sys\n"
                          f"real = {real_git!r}\n" + body)
        script.chmod(0o700)
        return f"{folder}{os.pathsep}{env['PATH']}"

    def sweep_row(code, **overrides):
        report = json.loads(run(root, binary, "sweep", "--json", code=code, **overrides))
        assert report["schema"] == 1 and report["exit_code"] == code
        row, = report["projects"]
        assert row["status"] == ("CLEAN", "REVIEW", "UNKNOWN")[code], row
        return row

    (seed / "tracked").write_text("base\n")
    git(seed, "add", "tracked")
    git(seed, "commit", "-m", "tracked")
    edited_remote = root / "edited-remote"
    git(root, "clone", "--bare", seed, edited_remote)
    edits = {
        "modified": "(repo / 'tracked').write_text('late edit')\n",
        "untracked": "(repo / 'late-file').touch()\n",
        "staged": "(repo / 'tracked').write_text('late edit')\n"
                  "subprocess.run([real, '-C', str(repo), 'add', 'tracked'], check=True)\n",
    }
    for kind, edit in edits.items():
        repo = root / f"late-{kind}"
        git(root, "clone", edited_remote, repo)
        state = dict(XDG_STATE_HOME=str(root / f"state-{kind}"))
        run(repo, binary, "pause", **state)
        assert sweep_row(0, **state)["current"][kind] == 0
        body = f"repo = Path({str(repo)!r})\nif 'rev-list' in sys.argv:\n"
        body += "".join(f"    {line}\n" for line in edit.splitlines())
        late = shim(f"wrapper-{kind}", body + "os.execv(real, [real, *sys.argv[1:]])\n")
        row = sweep_row(2, PATH=late, **state)
        assert all(row["current"][key] == -1 for key in edits), row
        assert row["changed"] is False
        if kind == "untracked":
            (repo / "late-file").unlink()
            plain = run(root, binary, "sweep", code=2, PATH=late, **state)
            assert b"changes unknown (files changed during inspection)" in plain
        # Without further drift, the next sweep reports the edit itself.
        assert sweep_row(1, **state)["current"][kind] == 1
    print("ok sweep rechecks worktree counts before a clean result")

    # In a linked worktree .git is a file naming the real Git directory. An
    # in-place rewrite keeps its inode but sends later Git children to another
    # repository, here a twin whose cached upstream has the unpushed commit.
    linked = root / "linked"
    git(target, "worktree", "add", "-b", "topic", linked)
    git(linked, "push", "-u", "origin", "topic")
    git(linked, "commit", "--allow-empty", "-m", "unpushed")
    twin_remote = root / "twin-remote"
    twin = root / "twin"
    twin_linked = root / "twin-linked"
    git(root, "init", "--bare", "-b", "main", twin_remote)
    git(linked, "push", twin_remote, "topic")
    git(root, "clone", "--no-checkout", twin_remote, twin)
    git(twin, "worktree", "add", "--track", "-b", "topic", twin_linked, "origin/topic")
    state = dict(XDG_STATE_HOME=str(root / "state-linked"))
    run(linked, binary, "pause", **state)
    assert sweep_row(1, **state)["cached_upstream"] == {"ahead": 1, "behind": 0}
    marker = linked / ".git"
    original, inode = marker.read_bytes(), marker.stat().st_ino
    rewrite = shim("wrapper-gitfile",
                   "code = subprocess.run([real, *sys.argv[1:]]).returncode\n"
                   "if 'status' in sys.argv:\n"
                   f"    Path({str(marker)!r}).write_bytes("
                   f"Path({str(twin_linked / '.git')!r}).read_bytes())\n"
                   "sys.exit(code)\n")
    assert sweep_row(2, PATH=rewrite, **state)["cached_upstream"] is None
    assert marker.stat().st_ino == inode and marker.read_bytes() != original
    marker.write_bytes(original)
    assert sweep_row(1, **state)["cached_upstream"] == {"ahead": 1, "behind": 0}
    print("ok sweep detects a gitfile rewritten in place")
