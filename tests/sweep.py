"""Cross-project evidence remains local and does not reopen the discovery index."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (proc.returncode, proc.stderr, proc.stdout[:300])
    return proc.stdout


def sweep(code):
    raw = run(tmp, binary, "sweep", "--json", code=code)
    assert b"secret-note" not in raw
    report = json.loads(raw)
    assert report["exit_code"] == code and report["offline"]
    return report["projects"]


with tempfile.TemporaryDirectory(prefix="jarvis-sweep-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    assert sweep(0) == []
    run(tmp, binary, "sweep", "--online", code=64)
    repo, peer, remote = tmp/"one", tmp/"two", tmp/"remote"
    run(tmp, "git", "init", "-b", "main", repo)
    run(repo, "git", "commit", "--allow-empty", "-m", "baseline")
    run(tmp, "git", "clone", "--bare", repo, remote)
    run(tmp, "git", "clone", remote, peer)
    run(peer, binary, "pause", "secret-note")
    remote.rename(tmp/"disconnected")
    assert sweep(0)[0]["status"] == "CLEAN"
    run(peer, "git", "commit", "--allow-empty", "-m", "local")
    (peer / "local file").touch()
    row = sweep(1)[0]
    assert row["changed"] and row["current"]["untracked"] == 1
    assert row["cached_upstream"] == {"ahead": 1, "behind": 0}
    assert b"secret-note" not in run(tmp, binary, "sweep", code=1)
    run(repo, binary, "pause")
    both = sweep(2)
    assert both[0]["status"] == "UNKNOWN" and both[1]["number"] == 2
    assert both[1]["status"] == "REVIEW" and both[1]["saved"] == row["saved"]
    run(repo, "git", "branch", "local")
    run(repo, "git", "branch", "--set-upstream-to=local")
    assert sweep(2)[0]["cached_upstream"] is None
    repo.rename(tmp / "moved")
    repo.symlink_to(peer)
    assert sweep(2)[0]["current"] is None
    print("ok sweep clean, offline edits, unknown upstream, replaced root and note privacy")
