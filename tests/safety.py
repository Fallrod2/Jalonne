"""Probe incomplete local history and bound Git in an isolated offline fixture."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def git(*args):
    sp.run(["git", *args], cwd=tmp, env=env, check=True, capture_output=True, timeout=15)


def inspect(repo, *args):
    result = sp.run([binary, *args, "--json"], cwd=repo, env=env, capture_output=True,
                    timeout=16, check=False)
    assert result.returncode == 2, (result.returncode, result.stdout[:200])
    return {c["id"]: c["status"] for c in json.loads(result.stdout)["checks"]}


with tempfile.TemporaryDirectory(prefix="jarvis-safety-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C")
    src, partial = tmp / "source", tmp / "partial"
    git("init", "-b", "main", src)
    (src / "Makefile").write_text("all:\n\t@touch UNEXPECTED\n")
    git("-C", src, "add", ".")
    git("-C", src, "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "-m", "fixture")
    git("-C", src, "config", "uploadpack.allowFilter", "true")
    git("clone", "--no-checkout", "--filter=tree:0", src.as_uri(), partial)
    objects = partial / ".git" / "objects"
    before = set(objects.rglob("*"))
    trace = tmp / "events"
    env["GIT_TRACE2_EVENT"] = str(trace)
    checks = inspect(partial, "receipt", "--require", "Makefile")
    assert checks["required_file"] == "UNKNOWN", checks
    assert set(objects.rglob("*")) == before
    assert "fetch" not in {e.get("name") for e in map(json.loads, trace.read_text().splitlines())
                           if e["event"] == "cmd_name"}
    del env["GIT_TRACE2_EVENT"]
    print("ok partial clone without lazy fetching")

    # A disposable Git stand-in exercises the production adapter's reply bound.
    helper = tmp / "git"
    env["PATH"] = str(tmp) + os.pathsep + env["PATH"]
    helper.write_text("#!/bin/sh\nexec head -c 1048577 /dev/zero\n")
    helper.chmod(0o700)
    assert inspect(src, "receipt")["git"] == "UNKNOWN"
    print("ok oversized Git output")
    if "--slow" in sys.argv:
        helper.write_text("#!/bin/sh\nexec sleep 30\n")
        start = time.monotonic()
        assert inspect(src, "receipt")["git"] == "UNKNOWN"
        assert 9 <= time.monotonic() - start < 15
        print("ok stalled Git process timeout")
