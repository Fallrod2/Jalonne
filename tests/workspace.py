"""Workspace integration tests with isolated local Git repositories and state."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import stat
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *argv, code=0):
    proc = sp.run(argv, cwd=cwd, env=env, capture_output=True, timeout=30)
    assert proc.returncode == code, (argv, proc.returncode, proc.stderr)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, "git", *args).decode().strip()


def report(*args, cwd=None, code=0):
    data = json.loads(run(cwd or home, BIN, *args, "--json", code=code))
    assert data["schema"] == 1
    return data


def files(root):
    # Cover the index, refs and worktree contents, including previously absent files.
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


with tempfile.TemporaryDirectory(prefix="jarvis-workspace-") as directory:
    home = Path(directory).resolve()
    state = home / "state" / "jarvis"
    db = state / "sessions.v1"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_ALLOW_PROTOCOL="file", XDG_STATE_HOME=str(state.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    assert report("recent")["sessions"] == []
    run(home, BIN, "resume", code=1)
    run(home, BIN, "pause", code=2)
    for args in (("resume", "0"), ("resume", "1a"), ("forget", "0"),
                 ("forget",), ("pause", "a", "b"), ("recent", "--bad")):
        run(home, BIN, *args, code=64)
    assert not state.exists()

    repo = home / 'one "project"'
    git(home, "init", "-b", "main", repo)
    env["XDG_STATE_HOME"] = f"{home}//./{repo.name}/private"
    run(repo, BIN, "pause", "secret", code=2)
    assert not (repo / "private").exists()
    env["XDG_STATE_HOME"] = str(state.parent)
    assert report("pause", cwd=repo)["session"]["head"] == ""
    src = repo / "src"
    src.mkdir()
    tracked = src / "tracked"
    tracked.write_text("baseline")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "baseline")
    head = git(repo, "rev-parse", "HEAD")
    tracked.write_text("staged")
    git(repo, "add", ".")
    tracked.write_text("modified")
    (src / "scratch").write_text("PRIVATE_FILE_CONTENT")
    before = files(repo)
    note = 'Next step "parser" \\ check'
    saved = report("pause", note, cwd=src)["session"]
    assert saved["saved"] > 0
    assert (saved["root"], saved["branch"], saved["head"]) == (str(repo), "main", head)
    assert (saved["staged"], saved["modified"], saved["untracked"]) == (1, 1, 1)
    assert saved["note"] == note
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    assert stat.S_IMODE(db.stat().st_mode) == 0o600
    assert b"PRIVATE_FILE_CONTENT" not in db.read_bytes()
    recent = report("recent")["sessions"]
    assert len(recent) == 1 and "note" not in recent[0]
    assert b"parser" not in run(home, BIN, "recent")
    resumed = report("resume")
    assert resumed["changed"] is False and resumed["session"] == saved
    assert run(home, BIN, "resume", "--path") == os.fsencode(repo) + b"\n"
    assert files(repo) == before

    git(repo, "switch", "-c", "experiment")
    before = files(repo)
    resumed = report("resume", "1")
    assert resumed["changed"] is True and resumed["current"]["branch"] == "experiment"
    assert files(repo) == before
    report("pause", "revisit", cwd=repo)
    git(repo, "commit", "-m", "advance")
    resumed = report("resume")
    assert resumed["changed"] is True and resumed["current"]["head"] != head
    git(repo, "switch", "--detach")
    assert report("pause", cwd=repo)["session"]["branch"] == ""
    git(repo, "config", "filter.fixture.clean", "false")
    filtered = report("pause", cwd=repo)["session"]
    assert all(filtered[k] == -1 for k in ("staged", "modified", "untracked"))

    # Unique roots make any dropped concurrent update observable.
    roots = [home / f"project-{i}" for i in range(6)]
    for root in roots:
        git(home, "init", "-b", "main", root)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda p: report("pause", p.name, cwd=p), roots))
    recent = report("recent")["sessions"]
    assert len(recent) == 7 and {s["root"] for s in recent} == set(map(str, [repo, *roots]))
    for root in roots[:2]:
        report("pause", root.name, cwd=root)
    assert report("resume", "2")["session"]["root"] == str(roots[0])
    run(home, BIN, "forget", "2")
    recent = report("recent")["sessions"]
    assert len(recent) == 6 and all(s["root"] != str(roots[0]) for s in recent)
    roots[1].rename(home / "moved")
    missing = report("resume", code=1)
    assert missing["current"] is None and missing["changed"] is None
    run(home, BIN, "forget", "--all")
    assert report("recent")["sessions"] == []

    # A branch without any commit is unborn, including through the saved root.
    damaged = home / "damaged"
    git(home, "init", "-b", "main", damaged)
    assert b"unborn" in run(damaged, BIN, "pause", "first step")
    resumed = report("resume")
    assert resumed["session"]["head"] == resumed["current"]["head"] == ""
    assert resumed["changed"] is False
    assert b"unborn" in run(damaged, BIN, "dashboard", "--plain")

    # A branch naming an unreadable commit is not. Keep the saved reference point.
    git(damaged, "commit", "--allow-empty", "-m", "base")
    git(damaged, "commit", "--allow-empty", "-m", "advance")
    head = git(damaged, "rev-parse", "HEAD")
    # Add a stash and an unpushed commit that stay readable without that commit.
    remote = home / "damaged.git"
    git(home, "init", "--bare", remote)
    git(damaged, "remote", "add", "origin", remote)
    git(damaged, "push", "-u", "origin", "main")
    git(damaged, "switch", "-c", "side", "HEAD~1")
    git(damaged, "commit", "--allow-empty", "-m", "pushed")
    git(damaged, "push", "-u", "origin", "side")
    git(damaged, "commit", "--allow-empty", "-m", "unpushed")
    git(damaged, "switch", "main")
    (damaged / "draft").touch()
    git(damaged, "add", "draft")
    git(damaged, "stash", "push")
    departures = ((("departure",), damaged), (("departure", "--project", "damaged"), home))
    edits = ("staged", "modified", "untracked")
    assert report("pause", "next step", cwd=damaged)["session"]["head"] == head
    original = db.read_bytes()
    commit = damaged / ".git" / "objects" / head[:2] / head[2:]
    parked = home / "parked-commit"
    commit.rename(parked)
    for contents in (None, b""):
        if contents is not None:
            commit.write_bytes(contents)
        assert git(damaged, "rev-parse", "--verify", "--quiet", "HEAD") == head
        for args in (("pause",), ("pause", "replacement"), ("pause", "--keep-note")):
            error = report(*args, cwd=damaged, code=2)
            assert set(error) == {"schema", "error"} and "unchanged" in error["error"]
            assert not run(damaged, BIN, *args, code=2)
            assert db.read_bytes() == original
        resumed = report("resume", code=2)
        assert resumed["current"] is None and resumed["changed"] is None
        assert resumed["session"]["head"] == head
        assert b"unborn" not in run(home, BIN, "resume", code=2)
        # The directory is intact and is where git fsck must run.
        located = sp.run([BIN, "resume", "--path"], cwd=home, env=env,
                         capture_output=True, timeout=30)
        assert located.returncode == 0 and located.stdout == os.fsencode(damaged) + b"\n"
        assert b"Cannot read" in located.stderr and os.fsencode(home) not in located.stderr
        assert report("dashboard", cwd=damaged)["current"] is None
        shown = run(damaged, BIN, "dashboard", "--plain")
        assert b"Git worktree unavailable" in shown and b"unborn" not in shown
        for args, cwd in departures:
            found = report(*args, cwd=cwd, code=2)["checks"]
            checks = {c["id"]: c["status"] for c in found}
            assert all(checks[k] == "UNKNOWN" for k in ("repository", *edits)), checks
            assert {c["detail"] for c in found if c["id"] in edits} == {
                "not scanned, current commit unreadable"}, found
            assert checks["stash"] == "WARNING" and checks["conflicts"] == "PASS", checks
            # Git cannot list branches at all when an object is corrupt.
            if contents is None:
                assert checks["current_branch"] == "UNKNOWN", checks
                assert checks["other_branches"] == "WARNING", checks
            else:
                assert checks.get("branches", checks.get("current_branch")) == "UNKNOWN", checks
        project = report("sweep", code=2)["projects"][0]
        assert project["status"] == "UNKNOWN" and project["current"] is None
    parked.replace(commit)
    assert report("resume")["changed"] is False
    assert b"0 changed paths" in run(home, BIN, "resume", "--changes")
    assert db.read_bytes() == original

    # Git skips damaged refs, so finding no branch or stash is not evidence.
    refs = [damaged / ".git" / "refs" / name for name in ("heads/main", "heads/side", "stash")]
    intact = [ref.read_bytes() for ref in refs]
    for ref in refs:
        ref.write_bytes(b"")
    for args, cwd in departures:
        checks = {c["id"]: c["status"] for c in report(*args, cwd=cwd, code=2)["checks"]}
        assert all(checks[k] == "UNKNOWN" for k in ("repository", *edits, "stash")), checks
        assert checks.get("branches", checks.get("other_branches")) == "UNKNOWN", checks
    for ref, contents in zip(refs, intact):
        ref.write_bytes(contents)
    assert report("resume")["changed"] is False
    run(home, BIN, "forget", "--all")

    report("pause", "preserve", cwd=roots[0])
    original = db.read_bytes()
    # A copied checkout can keep an absolute core.worktree naming the original.
    git(roots[2], "config", "core.worktree", roots[0])
    (roots[2] / "new").touch()
    for options in ((), ("--keep-note",)):
        refused = sp.run([BIN, "pause", *options], cwd=roots[2], env=env,
                         capture_output=True, timeout=30)
        assert refused.returncode == 2 and not refused.stdout
        assert refused.stderr == b"j: Run j pause in a trusted Git worktree.\n"
        assert db.read_bytes() == original
    assert json.loads(run(roots[2], BIN, "--json"))["current"] is None
    assert b"git fsck" not in run(roots[2], BIN)
    # GIT_DIR can select a second repository in a root that has its own .git.
    # Resume and sweep would later inspect that .git instead.
    shared = {**env, "GIT_DIR": str(roots[2] / ".git"), "GIT_WORK_TREE": str(roots[0])}
    refused = sp.run([BIN, "pause"], cwd=roots[0], env=shared, capture_output=True, timeout=30)
    assert refused.returncode == 2 and not refused.stdout
    assert refused.stderr == b"j: Run j pause in a trusted Git worktree.\n"
    assert db.read_bytes() == original
    db.chmod(0o644)
    run(home, BIN, "recent", code=2)
    run(roots[0], BIN, "pause", code=2)
    assert db.read_bytes() == original
    db.chmod(0o600)
    state.chmod(0o755)
    run(home, BIN, "recent", code=2)
    state.chmod(0o700)
    db.write_bytes(original[:3])
    run(home, BIN, "recent", code=2)
    run(roots[0], BIN, "pause", code=2)
    assert db.read_bytes() == original[:3]
    target = home / "outside"
    db.rename(target)
    target.write_bytes(original)
    db.symlink_to(target)
    run(home, BIN, "recent", code=2)
    run(roots[0], BIN, "pause", code=2)
    assert db.is_symlink() and target.read_bytes() == original

    del env["XDG_STATE_HOME"]
    report("pause", "fallback", cwd=roots[0])
    assert (home / ".local/state/jarvis/sessions.v1").is_file()
    assert report("resume")["session"]["note"] == "fallback"
    unsafe = home / "tab\tname"
    git(home, "init", "-b", "main", unsafe)
    report("pause", "Réviser l'entrée", cwd=unsafe)
    assert report("resume")["session"]["note"] == "Réviser l'entrée"
    run(home, BIN, "resume", "--path", code=2)
    print("ok workspace snapshots, privacy, concurrent saves and unsafe state")
