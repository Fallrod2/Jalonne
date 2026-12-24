"""Probe incomplete history, repository programs and Git bounds in an offline fixture."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def git(*args):
    sp.run(["git", *args], cwd=tmp, env=env, check=True, capture_output=True, timeout=15)


def inspect(repo, *args, code=2):
    result = sp.run([binary, *args, "--json"], cwd=repo, env=env, capture_output=True,
                    timeout=16, check=False)
    assert result.returncode == code, (result.returncode, result.stdout[:200])
    return {c["id"]: c["status"] for c in json.loads(result.stdout)["checks"]}


def program(name):
    """Write a harmless program that only records that it ran."""
    path = tmp / "programs" / name
    path.write_text(f"#!/bin/sh\n: > {shlex.quote(str(tmp / 'ran' / name))}\nexit 1\n")
    path.chmod(0o700)
    return shlex.quote(str(path))


def programs_run():
    ran = {path.name for path in (tmp / "ran").iterdir()}
    for name in ran:
        (tmp / "ran" / name).unlink()
    return ran


def make_stale(repo):
    # Same bytes, new timestamp: status must read the file again and can refresh the index.
    global stamp
    stamp += 1
    os.utime(repo / "Makefile", (stamp, stamp))
    return (repo / ".git" / "index").read_bytes()


def passive_checks(repo, filtered=False, refresh=False):
    """Run each passive command. No configured program may start."""
    commands = {
        "pause": (("pause",), 0),
        "resume": (("resume",), 2 if filtered else 0),
        "departure": (("departure",), 2 if filtered else 0),
        "named departure": (("departure", "--project", repo.name), 2 if filtered else 0),
        "sweep": (("sweep",), 2 if filtered else 0),
        "doctor": (("doctor",), 1 if filtered else 0),
        "offline receipt": (("receipt", "--offline"), 2),
    }
    for name, (args, code) in commands.items():
        before = make_stale(repo)
        result = sp.run([binary, *args, "--json"], cwd=repo, env=env, capture_output=True,
                        timeout=16, check=False)
        ran = programs_run()
        assert not ran, (name, ran)
        assert result.returncode == code, (name, result.returncode, result.stdout[:300])
        # Doctor never reads the worktree status, so it has no index to refresh.
        refreshed = (repo / ".git" / "index").read_bytes() != before
        assert refreshed == (refresh and name != "doctor"), (name, "index", refreshed)
        report = json.loads(result.stdout)
        if name == "sweep":
            modified = report["projects"][0]["current"]["modified"]
        elif name in ("pause", "resume"):
            modified = report["session" if name == "pause" else "current"]["modified"]
        else:
            continue
        assert modified == (-1 if filtered else 0), (name, modified)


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

    # A path that resembles pathspec magic must stay a literal file name.
    magic = ":(top)Makefile"
    (src / magic).write_text("literal\n")
    git("-C", src, "add", ".")
    git("-C", src, "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "-m", "literal path")
    replaced = tmp / "replaced"
    git("clone", src, replaced)
    assert inspect(replaced, "receipt", "--require", magic, code=0)["required_file"] == "PASS"

    # A local replacement commit adds a file that the remote commit lacks.
    (replaced / "missing").touch()
    git("-C", replaced, "add", "missing")
    git("-C", replaced, "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "-m", "replacement")
    git("-C", replaced, "branch", "replacement")
    git("-C", replaced, "reset", "--hard", "HEAD^")
    git("-C", replaced, "replace", "HEAD", "replacement")
    git("-C", replaced, "cat-file", "-e", "HEAD:missing")
    checks = inspect(replaced, "receipt", "--require", "missing", code=1)
    assert checks["required_file"] == "FAIL" and checks["staged"] == "PASS", checks
    print("ok literal paths and ignored replacement objects")

    stamp = 1_000_000_000
    hostile = tmp / "hostile"
    git("clone", src, hostile)
    (tmp / "programs").mkdir()
    (tmp / "ran").mkdir()
    program("post-index-change")
    git("-C", hostile, "config", "core.hooksPath", tmp / "programs")
    git("-C", hostile, "config", "core.fsmonitor", program("fsmonitor"))
    (hostile / ".git" / "info" / "attributes").write_text("* filter=fixture\n")
    # Filters stop the status scan. Without them, status runs and must still be passive.
    for kind in ("clean", "process", None):
        if kind:
            git("-C", hostile, "config", f"filter.fixture.{kind}", program(kind))
        # Plain Git must start every program, or their absence below proves nothing.
        # It can fail when the process filter exits, before it writes the index.
        make_stale(hostile)
        sp.run(["git", "status"], cwd=hostile, env=env, capture_output=True, timeout=15)
        expected = {"fsmonitor", kind or "post-index-change"}
        ran = programs_run()
        assert expected <= ran, (expected, ran)
        passive_checks(hostile, filtered=kind is not None)
        if kind:
            git("-C", hostile, "config", "--unset", f"filter.fixture.{kind}")

    # Without an index write there is no hook to block. Drop --no-optional-locks in
    # a stand-in, so status refreshes the index, and check that hooks stay disabled.
    original_path = env["PATH"]
    (tmp / "locks").mkdir()
    helper = tmp / "locks" / "git"
    helper.write_text(f"""#!/bin/sh
for arg do
    shift
    [ "$arg" = --no-optional-locks ] || set -- "$@" "$arg"
done
exec {shlex.quote(shutil.which("git"))} "$@"
""")
    helper.chmod(0o700)
    env["PATH"] = str(tmp / "locks") + os.pathsep + original_path
    passive_checks(hostile, refresh=True)
    env["PATH"] = original_path
    print("ok passive checks start no configured filter, hook or fsmonitor program")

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
