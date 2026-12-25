"""Unmerged paths are reported as conflicts by every local view."""
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")

CSI = re.compile(rb"\x1b\[[0-9;?]*[a-zA-Z]")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout.decode()


def git(*args, code=0):
    return run(repo, "git", "-c", "maintenance.auto=false", *args, code=code).strip()


def report(*args, code=0, cwd=None):
    return json.loads(run(cwd or repo, binary, *args, "--json", code=code))


def checks(command, code, cwd=None):
    return {c["id"]: (c["status"], c["detail"])
            for c in report(command, code=code, cwd=cwd)["checks"]}


def repository_files():
    return {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()}


def screen(width, keys=b"", rows=24):
    """Return the last interactive frame after the dashboard and each key."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, width, 0, 0))

    def frame(end):
        data = b""
        deadline = time.monotonic() + 12
        while end not in data:
            if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
                raise AssertionError((end, data[-350:]))
            data += os.read(master, 8192)
        return CSI.sub(b"", data.rsplit(b"\x1b[2J", 1)[-1]).decode()

    try:
        with sp.Popen([binary, "-i"], cwd=repo, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                text = frame(b"q quit")
                for key in keys:
                    os.write(master, bytes([key]))
                    text = frame(b"Esc q" if width < 49 and key == ord("s") else b"q quit")
                os.write(master, b"q")
                frame(b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                return text
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def saved_context(current):
    """The saved context names conflicts first, and only for the current worktree."""
    for rows, width in ((14, 38), (24, 80)):
        shown = screen(width, b"\r", rows)
        assert max(map(len, shown.splitlines())) < width, shown
        text = " ".join(shown.split())
        assert f" Current {current}" in text, (width, shown)
        assert "conflict" not in text[:text.index(" Current ")], (width, shown)


def expect(conflicts, staged, modified, saved):
    """Check every view of one conflicted worktree. Counts keep their old meaning."""
    label = f"{conflicts} conflict" + ("s" if conflicts > 1 else "")
    counts = dict(staged=staged, modified=modified, untracked=0, conflicts=conflicts)

    def observed(current):
        assert {key: current[key] for key in counts} == counts, current

    before = repository_files()
    nested = repo / "nested"
    assert checks("departure", 1)["conflicts"] == ("FAIL", "unmerged entries")
    # The whole index is checked, even from a directory without any conflict.
    for cwd in (repo, nested):
        receipt = checks("receipt", 1, cwd=cwd)
        assert receipt["conflicts"] == ("FAIL", "unmerged entries"), receipt
        assert receipt["staged"][0] == receipt["unstaged"][0] == "WARNING", receipt
    assert re.search(r"FAIL +conflicts +unmerged entries", run(repo, binary, "receipt", code=1))

    sweep = report("sweep", code=1)["projects"][0]
    observed(sweep["current"])
    assert "conflicts" not in sweep["saved"]
    line = f"{label}, {staged} staged, {modified} modified, 0 new"
    assert line in run(repo, binary, "sweep", code=1)

    board = report("dashboard")
    observed(board["current"])
    assert all("conflicts" not in s for s in board["sessions"])
    text = run(repo, binary, "--plain")
    assert f"{label}   {staged} staged   {modified} modified   0 new" in text, text
    assert "git status" in text and "git status --short" not in text, text

    resumed = report("resume")
    observed(resumed["current"])
    assert resumed["session"] == saved
    text = run(repo, binary, "resume")
    assert text.count(label) == 1, text
    assert f"{label}  {staged} staged  {modified} modified  0 untracked" in text, text
    assert label not in run(repo, binary, "recent")

    home_frame = screen(80)
    assert label in home_frame, home_frame
    narrow = screen(38)
    assert label in narrow and max(map(len, narrow.splitlines())) < 38, narrow
    for width in (80, 38):
        overview = screen(width, b"s")
        assert label in overview and "git status" in overview, overview
        assert max(map(len, overview.splitlines())) < width, overview
    assert "Merge conflicts" in screen(80, b"s")
    saved_context(f"{label} {staged} staged {modified} modified 0 untracked")
    assert repository_files() == before


with tempfile.TemporaryDirectory(prefix="jarvis-conflicts-") as directory:
    root = Path(directory).resolve()
    repo = root / "repo"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), TERM="xterm", LC_ALL="C",
               NO_COLOR="1", XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    run(root, "git", "init", "-b", "main", repo)
    (repo / "nested").mkdir()
    (repo / "nested" / "keep").write_text("keep\n")
    (repo / "content").write_text("base\n")
    (repo / "removed-there").write_text("base\n")
    (repo / "removed-here").write_text("base\n")
    (repo / "renamed").write_text("one\ntwo\nthree\nfour\nfive\n")
    git("add", ".")
    git("commit", "-m", "base")
    run(root, "git", "clone", "--bare", repo, root / "remote.git")
    git("remote", "add", "origin", str(root / "remote.git"))
    git("fetch", "origin")
    git("branch", "--set-upstream-to=origin/main")

    git("switch", "-c", "side")
    (repo / "content").write_text("side\n")
    git("rm", "-q", "removed-there")
    (repo / "removed-here").write_text("side\n")
    (repo / "clean-change").write_text("merged without conflict\n")
    git("add", ".")
    git("commit", "-m", "side")
    git("branch", "--set-upstream-to=origin/main", "side")
    git("switch", "main")
    (repo / "content").write_text("main\n")
    (repo / "removed-there").write_text("main\n")
    git("rm", "-q", "removed-here")
    git("add", ".")
    git("commit", "-m", "main")
    git("push", "origin", "main")

    clean = report("pause")["session"]
    assert "conflicts" not in clean
    assert report("resume")["current"]["conflicts"] == 0
    # Only the unpushed side branch, which tracks the same target, needs attention.
    receipt = checks("receipt", 1)
    assert receipt["conflicts"] == ("PASS", "none")
    assert [name for name, (status, _) in receipt.items()
            if status not in ("PASS", "SKIPPED")] == ["local_branch"], receipt
    assert "conflict" not in run(repo, binary, "sweep")

    # Content (UU), modify/delete (UD) and delete/modify (DU), plus one clean path.
    git("merge", "side", code=1)
    assert sorted(line[:2] for line in git("status", "--porcelain").splitlines()) == \
        ["A ", "DU", "UD", "UU"]
    paused = run(repo, binary, "pause")
    assert "3 conflicts  4 staged  3 modified  0 untracked" in paused, paused
    saved = report("pause")["session"]
    assert "conflicts" not in saved
    expect(3, 4, 3, saved)

    # Filters refuse the status scan. The index still shows the conflicts.
    git("config", "filter.fixture.clean", "touch MUST_NOT_RUN")
    attributes = repo / ".git/info/attributes"
    attributes.write_text("* filter=fixture\n")
    before = repository_files()
    assert checks("departure", 2)["conflicts"][0] == "FAIL"
    for cwd in (repo, repo / "nested"):
        receipt = checks("receipt", 2, cwd=cwd)
        assert receipt["conflicts"] == ("FAIL", "unmerged entries"), receipt
        assert receipt["worktree"][0] == "UNKNOWN" and "staged" not in receipt, receipt
    for current in (report("sweep", code=2)["projects"][0]["current"],
                    report("dashboard")["current"], report("resume", code=2)["current"]):
        assert current["staged"] == -1 and current["conflicts"] == 3, current
    assert "3 conflicts, changes unknown" in run(repo, binary, "sweep", code=2)
    assert "3 conflicts   changes unknown (Git filters)" in run(repo, binary, "--plain")
    assert "3 conflicts  changes unknown" in run(repo, binary, "resume", code=2)
    assert "3 conflicts" in screen(38)
    assert "3 conflicts   changes unknown (Git filters)" in screen(80, b"s")
    saved_context("3 conflicts changes unknown")
    assert repository_files() == before and not (repo / "MUST_NOT_RUN").exists()
    # The same conflicts and counts are available when no path selects the filter.
    attributes.unlink()
    assert checks("receipt", 1)["conflicts"] == ("FAIL", "unmerged entries")
    current = report("sweep", code=1)["projects"][0]["current"]
    assert [current[k] for k in ("conflicts", "staged", "modified")] == [3, 4, 3], current
    assert not (repo / "MUST_NOT_RUN").exists()
    git("config", "--unset", "filter.fixture.clean")

    # An index flag leaves the counts unknown, but not the unmerged entries.
    git("update-index", "--assume-unchanged", "nested/keep")
    receipt = checks("receipt", 2)
    assert receipt["conflicts"] == ("FAIL", "unmerged entries"), receipt
    assert receipt["worktree"] == ("UNKNOWN", "index flags may hide edits, check git ls-files -v :/"), receipt
    for current in (report("sweep", code=2)["projects"][0]["current"],
                    report("dashboard")["current"], report("resume", code=2)["current"]):
        assert current["staged"] == -1 and current["conflicts"] == 3, current
    git("update-index", "--no-assume-unchanged", "nested/keep")

    # A failed or incomplete status reply does not hide the conflicts either.
    shim = root / "shim"
    shim.mkdir()
    (shim / "git").write_text(
        f"#!{sys.executable}\n"
        "import os, subprocess, sys\n"
        "if 'status' in sys.argv:\n"
        "    if os.environ['STATUS'] == 'failed':\n"
        "        raise SystemExit(128)\n"
        "    if '100644' in os.environ['STATUS']:\n"
        "        try:\n"
        "            os.close(os.open(os.environ['FIRST'], os.O_CREAT | os.O_EXCL))\n"
        "        except FileExistsError:\n"
        "            subprocess.run([os.environ['REAL_GIT'], 'update-index', '--index-info'],\n"
        "                           input=os.environ['STATUS'].encode(), check=True)\n"
        "        os.execv(os.environ['REAL_GIT'], ['git', *sys.argv[1:]])\n"
        "    os.write(1, b'?? generated')\n"
        "    raise SystemExit(0)\n"
        "os.execv(os.environ['REAL_GIT'], ['git', *sys.argv[1:]])\n")
    (shim / "git").chmod(0o700)
    path = env["PATH"]
    env.update(REAL_GIT=shutil.which("git", path=path), PATH=f"{shim}{os.pathsep}{path}")
    for env["STATUS"] in ("failed", "incomplete"):
        receipt = checks("receipt", 2)
        assert receipt["conflicts"] == ("FAIL", "unmerged entries"), receipt
        assert receipt["worktree"] == ("UNKNOWN", "Git scan failed, check git status"), receipt
        for current in (report("sweep", code=2)["projects"][0]["current"],
                        report("dashboard")["current"], report("resume", code=2)["current"]):
            assert current["staged"] == -1 and current["conflicts"] == 3, current
    git("merge", "--abort")
    assert report("resume", code=2)["current"]["conflicts"] == 0

    # Sweep scans a clean project twice. A conflict found by the second scan counts.
    blob = git("rev-parse", "HEAD:nested/keep")
    # Mode 0 removes the ordinary entry, which Git never keeps beside a conflict.
    env["STATUS"] = "".join(f"{mode} {blob} {stage}\tnested/keep\n" for mode, stage in (
        ("0", 0), ("100644", 1), ("100644", 2), ("100644", 3)))
    for name in ("json", "plain"):
        env["FIRST"] = str(root / name)
        if name == "json":
            current = report("sweep", code=2)["projects"][0]["current"]
            assert current["staged"] == -1 and current["conflicts"] == 1, current
        else:
            assert "1 conflict, changes unknown (files changed during inspection)" in run(
                repo, binary, "sweep", code=2)
        git("reset", "--quiet")
    env["PATH"] = path
    del env["REAL_GIT"], env["STATUS"], env["FIRST"]

    # The other unmerged codes: both added (AA) and a rename/rename (DD, AU, UA).
    git("switch", "-c", "other", "HEAD~1")
    git("mv", "renamed", "their-name")
    (repo / "added").write_text("theirs\n")
    git("add", ".")
    git("commit", "-m", "other")
    git("branch", "--set-upstream-to=origin/main", "other")
    git("switch", "main")
    git("mv", "renamed", "our-name")
    (repo / "added").write_text("ours\n")
    git("add", ".")
    git("commit", "-m", "ours")
    git("push", "origin", "main")
    saved = report("pause")["session"]
    git("merge", "other", code=1)
    assert sorted(line[:2] for line in git("status", "--porcelain").splitlines()) == \
        ["AA", "AU", "DD", "UA"]
    expect(4, 4, 4, saved)

    # Expanding a sparse index would write a tree object for the staged file.
    git("merge", "--abort")
    (repo / "outside").mkdir()
    (repo / "outside/file").touch()
    git("add", ".")
    git("commit", "-m", "outside")
    git("push", "origin", "main")
    git("sparse-checkout", "set", "--cone", "--sparse-index", "nested")
    (repo / "outside").mkdir()
    (repo / "outside/file").write_text("draft\n")
    (repo / "nested/new").touch()
    git("-c", "sparse.expectFilesOutsideOfPatterns=true", "add", "nested/new")
    git("config", "filter.fixture.clean", "touch MUST_NOT_RUN")
    before = repository_files()
    assert checks("departure", 2)["conflicts"][0] == "PASS"
    assert checks("receipt", 2)["conflicts"][0] == "PASS"
    for current in (report("sweep", code=2)["projects"][0]["current"],
                    report("dashboard")["current"], report("resume", code=2)["current"]):
        assert current["staged"] == -1 and current["conflicts"] == 0, current
    assert repository_files() == before
    print("ok conflicts in pause, resume, sweep, receipt and both dashboards")
