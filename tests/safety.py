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


def passive_checks(repo, filtered=False, refresh=False, unused=False):
    """Run each passive command. No configured program may start."""
    commands = {
        "pause": (("pause",), 0),
        "resume": (("resume",), 2 if filtered else 0),
        "departure": (("departure",), 2 if filtered else 0),
        "named departure": (("departure", "--project", repo.name), 2 if filtered else 0),
        "sweep": (("sweep",), 2 if filtered else 0),
        "doctor": (("doctor",), 1 if filtered or unused else 0),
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


def detail(repo, name):
    result = sp.run([binary, "receipt", "--json"], cwd=repo, env=env, capture_output=True,
                    timeout=16, check=False)
    assert result.returncode == 2, (result.returncode, result.stdout[:200])
    found = {c["id"]: c for c in json.loads(result.stdout)["checks"]}[name]
    # An unread tag can only hide this row, which never changes the exit code.
    assert found["status"] == ("SKIPPED" if name == "head_tag" else "UNKNOWN"), found
    return found["detail"]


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

    # A filter that no path selects does not stop the scan. Status still starts nothing.
    for kind in ("clean", "process"):
        git("-C", hostile, "config", f"filter.unused.{kind}", program(kind))
    passive_checks(hostile, unused=True)
    git("-C", hostile, "config", "--remove-section", "filter.unused")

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

    def counts(code):
        """Read status counts through the path and the descriptor entry points."""
        result = sp.run([binary, "departure", "--json"], cwd=clone, env=env,
                        capture_output=True, timeout=30)
        assert result.returncode == code, result.stdout
        rows = {c["id"]: (c["status"], c["detail"]) for c in json.loads(result.stdout)["checks"]}
        result = sp.run([binary, "sweep", "--json"], cwd=tmp, env=env,
                        capture_output=True, timeout=30)
        assert result.returncode == code, result.stdout
        current = json.loads(result.stdout)["projects"][0]["current"]
        return ([rows[key] for key in ("staged", "modified", "untracked")],
                [current[key] for key in ("staged", "modified", "untracked")])

    flagged = ([("UNKNOWN", "index flags may hide edits, check git ls-files -v :/")] * 3, [-1] * 3)
    unknown = ([("UNKNOWN", "Git scan failed, check git status")] * 3, [-1] * 3)
    clone = tmp / "clone"
    git("clone", src.as_uri(), clone)
    sp.run([binary, "pause"], cwd=clone, env=env, check=True, capture_output=True, timeout=15)
    folder = clone / "nm"
    folder.mkdir()
    for i in range(16000):
        (folder / f"package-dependency-with-a-long-directory-name-and-file-{i:06}.js").touch()
    assert counts(1) == ([("PASS", "0"), ("PASS", "0"), ("WARNING", "16000")], [0, 0, 16000])
    print("ok exact count of 16,000 untracked files")
    # Once committed, the same files make the list of tracked files exceed 1 MiB.
    git("-C", clone, "add", ".")
    git("-C", clone, "-c", "maintenance.auto=false", "-c", "user.name=Sample",
        "-c", "user.email=a@example.invalid", "commit", "-m", "tracked")
    listing = sp.run(["git", "-C", clone, "ls-files", "-v", "-z"], env=env, check=True,
                     capture_output=True, timeout=15).stdout
    assert len(listing) > 1024 * 1024
    assert counts(1) == ([("PASS", "0")] * 3, [0, 0, 0])
    git("-C", clone, "update-index", "--assume-unchanged", "nm/" + sorted(os.listdir(folder))[-1])
    assert counts(2) == flagged
    git("-C", clone, "reset", "--hard", "HEAD~1")
    print("ok 16,000 tracked files, clean and with a late index flag")

    # Replace only the status reply. The pause splits a record across two reads.
    helper = tmp / "git"
    env["REAL_GIT"] = shutil.which("git")
    env["PATH"] = str(tmp) + os.pathsep + env["PATH"]
    helper.write_text("""#!/bin/sh
for arg in "$@"; do
    if [ "$arg" = status ]; then
        cat "$HOME/first"; sleep 0.05; cat "$HOME/second"
        exit "$STATUS_EXIT"
    fi
done
exec "$REAL_GIT" "$@"
""")
    helper.chmod(0o700)
    long = b"?? " + b"n" * 100 + b"\0"
    bulk = long * 12000
    assert len(bulk) > 1024 * 1024
    tail = b"MM both\0 M edit\0A  add\0?? a\nb\0"

    def reply(data, split, code=0):
        (tmp / "first").write_bytes(data[:split])
        (tmp / "second").write_bytes(data[split:])
        env["STATUS_EXIT"] = str(code)

    exact = ([("WARNING", "2"), ("WARNING", "2"), ("WARNING", "12001")], [2, 2, 12001])
    for offset in range(5):
        reply(bulk + tail, len(bulk) + offset)
        assert counts(1) == exact, offset
    # Each bad record follows more than 1 MiB of good ones. A complete but
    # malformed record must not merge with the good records after it either.
    for bad in (b"?", b"??", b"?? ", b"?? cut", b"\0" + tail, b"??\0" + tail,
                b"?? \0" + tail, b"??xpath\0" + tail):
        reply(bulk + bad, len(bulk) + 1)
        assert counts(2) == unknown, bad
    reply(bulk + tail, len(bulk), 1)
    assert counts(2) == unknown
    print("ok split, truncated, malformed and failed status streams")

    # A disposable Git stand-in exercises the production adapter's reply bound.
    helper.write_text("#!/bin/sh\nexec head -c 1048577 /dev/zero\n")
    helper.chmod(0o700)
    assert inspect(src, "receipt")["git"] == "UNKNOWN"
    assert detail(src, "git") == "Git output limit exceeded"
    print("ok oversized Git output")

    # Process failures must not be reported as an old Git or a bad remote.
    real = shutil.which("git", path=os.environ["PATH"])
    for body, expected in (("kill -9 $$", "Git process was killed"),
                           ("exit 127", "Git could not start"),
                           ("exit 129", "Git 2.45 or newer required")):
        helper.write_text("#!/bin/sh\n" + body + "\n")
        assert detail(src, "git") == expected
    for command, body, check, expected in (
            ("version", "kill -9 $$", "git", "Git process was killed"),
            ("ls-remote", "kill -9 $$", "remote_commit", "Git process was killed"),
            ("ls-remote", "exec sleep 30", "remote_commit", "Git check timed out, see JALONNE_GIT_TIMEOUT"),
            ("ls-remote", "exit 128", "remote_commit", "remote unavailable"),
            ("ls-files", "kill -9 $$", "worktree", "Git process was killed"),
            ("status", "kill -9 $$", "worktree", "Git process was killed"),
            ("check-ref-format", "kill -9 $$", "target", "Git process was killed"),
            ("check-ref-format", "exit 128", "target", "ref name check unavailable"),
            ("get-url", "kill -9 $$", "remote", "Git process was killed"),
            ("get-url", "exit 128", "remote", "origin"),
            ("for-each-ref", "kill -9 $$", "head_tag", "Git process was killed"),
            ("for-each-ref", "exit 128", "head_tag", "local tags unreadable"),
            ("log", "kill -9 $$", "head_tag", "Git process was killed"),
            ("log", "exit 128", "head_tag", "local tags unreadable"),
            # Git answered, so a malformed stream is not a process failure.
            ("status", "printf '??xa\\0'; exit 0", "worktree", "Git scan failed, check git status")):
        helper.write_text(f'#!/bin/sh\nfor a; do [ "$a" = {command} ] && {{ {body}; }}; done\n'
                          f'exec "{real}" "$@"\n')
        assert detail(partial, check) == expected, (command, body)
    print("ok Git timeout and killed child reasons")
    if "--slow" in sys.argv:
        helper.write_text("#!/bin/sh\nexec sleep 30\n")
        start = time.monotonic()
        assert inspect(src, "receipt")["git"] == "UNKNOWN"
        assert 9 <= time.monotonic() - start < 15
        print("ok stalled Git process timeout")
        # One endless record: neither its size nor steady output extends the deadline.
        helper.write_text("""#!/bin/sh
for arg in "$@"; do
    if [ "$arg" = status ]; then exec yes '?? x'; fi
done
exec "$REAL_GIT" "$@"
""")
        start = time.monotonic()
        assert inspect(src, "receipt")["worktree"] == "UNKNOWN"
        assert 9 <= time.monotonic() - start < 15
        print("ok endless status stream timeout")
        helper.write_text('#!/bin/sh\nfor a in "$@"; do [ "$a" = status ] && sleep 11; done\n'
                          'exec "$REAL_GIT" "$@"\n')
        result = sp.run([binary, "departure", "--json"], cwd=src, capture_output=True,
                        env=dict(env, REAL_GIT=shutil.which("git"), JALONNE_GIT_TIMEOUT="30"),
                        timeout=60)
        checks = {c["id"]: c["status"] for c in json.loads(result.stdout)["checks"]}
        assert {checks[i] for i in ("staged", "modified", "untracked")} == {"PASS"}, checks
        print("ok slow status within a raised limit")
