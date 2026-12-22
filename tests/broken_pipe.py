"""Broken stdout pipes must fail cleanly without disclosing fixture data."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
MARKER = "PRIVATE_BROKEN_PIPE_MARKER"
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *args):
    return sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)


def git(cwd, *args):
    proc = run(cwd, "git", "-c", "maintenance.auto=false", *args)
    proc.check_returncode()


def broken_pipe(cwd, *args):
    reader, writer = os.pipe()
    os.close(reader)
    try:
        proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, stdout=writer,
                      stderr=sp.PIPE, restore_signals=True, timeout=15)
    finally:
        os.close(writer)
    assert proc.returncode == 2, (args, proc.returncode, proc.stderr)
    assert not proc.stderr and MARKER.encode() not in proc.stderr


with tempfile.TemporaryDirectory(prefix="jalonne-broken-pipe-") as directory:
    tmp = Path(directory).resolve()
    repo, remote = tmp / "work", tmp / "remote.git"
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_EMAIL="test@example.invalid")

    # The reader is closed before exec, so success requires Jalonne to handle EPIPE.
    broken_pipe(tmp, BIN, "--version")

    git(tmp, "init", "--bare", "-b", "main", remote)
    git(tmp, "init", "-b", "main", repo)
    (repo / "tracked").write_text("fixture\n")
    git(repo, "add", "tracked")
    git(repo, "commit", "-m", "fixture")
    git(repo, "remote", "add", "origin", remote)
    git(repo, "push", "-u", "origin", "main")
    (repo / MARKER).write_text("private fixture data\n")

    baseline = run(repo, BIN, "receipt", "--offline", "--json")
    assert baseline.returncode == 2 and not baseline.stderr
    assert json.loads(baseline.stdout)["exit_code"] == 2
    assert MARKER.encode() not in baseline.stdout + baseline.stderr
    broken_pipe(repo, BIN, "receipt", "--offline", "--json")

    print("ok static and receipt JSON broken pipes")
