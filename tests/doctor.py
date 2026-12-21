"""Read-only diagnostic checks with synthetic Git metadata and isolated state."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[1:3], proc.returncode)
    return proc


def files():
    return {p.relative_to(root): (p.stat().st_mode, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def check(code=0, **expected):
    before = files()
    proc = run(binary, "doctor", "--json", code=code)
    assert not proc.stderr and b"private-marker" not in proc.stdout
    report = json.loads(proc.stdout)
    assert report["schema"] == 1 and report["exit_code"] == code
    checks = {c["id"]: c["status"] for c in report["checks"]}
    for key, value in expected.items():
        assert checks[key] == value, checks
    assert files() == before


with tempfile.TemporaryDirectory(prefix="jarvis-doctor-") as home:
    cwd = root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root), XDG_STATE_HOME=str(root / "state"))
    check(git="PASS", state="SKIPPED", worktree="SKIPPED")
    run(binary, "doctor", "--unknown", code=64)
    run(binary, "doctor", "--help")
    project = root / "private-marker-repo"
    run("git", "init", "-b", "private-marker-branch", project)
    cwd = project
    check(1, worktree="PASS", filters="PASS", remotes="WARNING", upstream="WARNING")
    run("git", "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "private-marker")
    remote = root / "private-marker-remote"
    run("git", "clone", "--bare", ".", remote)
    run("git", "remote", "add", "origin", remote)
    run("git", "fetch", "origin")
    run("git", "branch", "--set-upstream-to=origin/private-marker-branch")
    remote.rename(root / "disconnected")
    check(remotes="PASS", upstream="PASS")
    run(binary, "pause", "private-marker-note")
    check(history="PASS", state="PASS")
    run("git", "remote", "add", "private-marker-alternate", remote)
    run("git", "config", "filter.private-marker.clean", "touch SHOULD_NOT_RUN")
    check(1, filters="WARNING", remotes="WARNING")
    plain = run(binary, "doctor", code=1)
    assert b"private-marker" not in plain.stdout and not plain.stderr
    state = root / "state" / "jarvis"
    db = state / "sessions.v1"
    db.chmod(0o644)
    check(1, history="FAIL")
    db.chmod(0o600)
    db.write_bytes(b"private-marker-invalid")
    check(1, history="FAIL")
    state.chmod(0o755)
    check(1, state="FAIL", history="SKIPPED")
    state.chmod(0o700)
    env["PATH"] = str(root)
    check(1, git="FAIL")
    helper = root / "git"
    helper.write_text("#!/bin/sh\necho 'git version 2.44.1'\n")
    helper.chmod(0o700)
    check(1, git="FAIL")
    print("ok doctor offline diagnostics, privacy and unsafe state")
