"""A clean cached upstream does not confirm the configured push destination."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
warning = b"Cached upstream only. Push destination may differ."
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[1], proc.returncode, code)
    if args[0] == binary:
        assert b"private-marker" not in proc.stdout + proc.stderr
    return proc.stdout


def report(command, *args, code=0):
    raw = run(repo, binary, command, "--json", *args, code=code)
    assert warning not in raw
    data = json.loads(raw)
    assert data["schema"] == 1 and data["exit_code"] == code
    return data


def checks(*args, **kwargs):
    return {c["id"]: c["status"] for c in report(*args, **kwargs)["checks"]}


with tempfile.TemporaryDirectory(prefix="jalonne-destination-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed, origin, repo, alternate = tmp/"seed", tmp/"origin.git", tmp/"work", tmp/"alternate.git"
    run(tmp, "git", "init", "-b", "main", seed)
    run(seed, "git", "commit", "--allow-empty", "-m", "baseline")
    run(tmp, "git", "clone", "--bare", seed, origin)
    run(tmp, "git", "clone", origin, repo)
    run(tmp, "git", "init", "--bare", "-b", "main", alternate)
    run(repo, "git", "remote", "add", "publish", alternate)
    run(repo, binary, "pause", "private-marker")

    # The tracked branch matches origin but is missing on the other remote.
    assert checks("receipt")["remote_commit"] == "PASS"
    assert checks("receipt", "--remote", "publish", code=1)["remote_commit"] == "FAIL"
    for key, value, uncertain in (
        ("branch.main.pushRemote", "publish", "target"),
        ("remote.pushDefault", "publish", "target"),
        ("remote.origin.pushurl", alternate, "remote"),
    ):
        run(repo, "git", "config", key, value)
        for command in ("sweep", "departure"):
            text = run(repo, binary, command)
            assert text.count(warning) == 1
            assert all(len(line) <= 80 for line in text.splitlines() if warning in line)
        sweep = report("sweep")
        project, = sweep["projects"]
        assert sweep["offline"] and project["status"] == "CLEAN"
        assert project["cached_upstream"] == {"ahead": 0, "behind": 0}
        departure = checks("departure")
        assert departure["current_branch"] == "PASS" and departure["live_remote"] == "SKIPPED"
        assert checks("receipt", code=2)[uncertain] == "UNKNOWN"
        if uncertain == "target":
            entry, = (c for c in report("receipt", code=2)["checks"] if c["id"] == "target")
            assert entry["detail"] == "push remote differs; choose with --remote"
        run(repo, "git", "config", "--unset", key)
    print("ok cached upstream and push destination")
