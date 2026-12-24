"""Overlap state reads with a commit and check directory synchronization."""
import fcntl
import json
import os
import signal
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0, **faults):
    proc = sp.run(args, cwd=cwd, env=dict(env, **faults), stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, faults, code, proc)
    return proc.stdout


def report(cwd, *args, code=0, **faults):
    result = json.loads(run(cwd, binary, *args, "--json", code=code, **faults))
    assert result["schema"] == 1
    return result


def stable(value):
    """Drop observation times, which can differ between two live inspections."""
    if isinstance(value, dict):
        return {key: stable(item) for key, item in value.items() if key != "saved"}
    return [stable(item) for item in value] if isinstance(value, list) else value


def names(result):
    return [Path(session["root"]).name for session in result["sessions"]]


def events(cwd, *args, code=0, **faults):
    log = home / "events"
    log.unlink(missing_ok=True)
    run(cwd, binary, *args, code=code, FAULT_LOG=str(log), **faults)
    return log.read_text().splitlines() if log.exists() else []


def synced(path):
    return f"sync-directory {path.stat().st_ino}"


def private(path, data):
    path.write_bytes(data)
    path.chmod(0o600)


def overlapping_reads():
    sessions, index = state / "sessions.v1", state / "projects.v1"
    run(first, binary, "pause", "old note")
    old = sessions.read_bytes()
    run(second, binary, "pause", "new note")
    new = sessions.read_bytes()
    commands = ((("recent",), lambda r: names(r) == ["first"]),
                (("resume",), lambda r: r["session"]["note"] == "old note"),
                (("sweep",), lambda r: len(r["projects"]) == 1),
                (("departure", "--project", "first"), None))
    for args, expected in commands:
        private(sessions, old)
        baseline = sp.run([binary, *args, "--json"], cwd=first, env=env,
                          capture_output=True, timeout=15)
        for fault in ("FAULT_REPLACE", "FAULT_UNLINK"):
            private(sessions, old)
            if fault == "FAULT_REPLACE":
                private(state / "sessions.v1.next", new)
            result = report(first, *args, code=baseline.returncode, **{fault: "sessions.v1"})
            assert stable(result) == stable(json.loads(baseline.stdout)), (args, fault, result)
            assert expected is None or expected(result), (args, fault, result)
            if fault == "FAULT_REPLACE":
                assert names(report(first, "recent")) == ["second", "first"]
            else:
                assert not sessions.exists()

    old_index = report(home, "scan", first)
    data = index.read_bytes()
    report(home, "scan", second)
    next_data = index.read_bytes()
    for fault in ("FAULT_REPLACE", "FAULT_UNLINK"):
        private(index, data)
        if fault == "FAULT_REPLACE":
            private(state / "projects.v1.next", next_data)
        assert report(home, "find", **{fault: "projects.v1"}) == old_index
        assert index.exists() == (fault == "FAULT_REPLACE")

    # A second name is still unsafe, for every read and write of both files.
    private(sessions, old)
    private(index, data)
    for path, commands in ((sessions, (("recent",), ("pause",), ("forget", "1"))),
                           (index, (("find",), ("scan", first), ("scan", "--clear")))):
        extra = home / "extra-link"
        os.link(path, extra)
        before = path.read_bytes()
        for args in commands:
            run(first, binary, *args, code=2)
        assert path.read_bytes() == before and path.samefile(extra)
        extra.unlink()
        run(first, binary, *commands[0])
    # A writer must never proceed with a lock file that lost its name.
    run(first, binary, "pause", code=2, FAULT_UNLINK=".lock")
    assert sessions.read_bytes() == old


def directory_sync():
    sessions = state / "sessions.v1"
    saved = ["rename sessions.v1", synced(state)]
    log = events(first, "pause", "one")
    assert log[0].startswith("sync-file ") and log[1:] == saved, log
    events(second, "pause", "two")
    log = events(first, "forget", "1")
    assert log[0].startswith("sync-file ") and log[1:] == saved, log
    assert events(first, "forget", "--all") == ["unlink sessions.v1", synced(state)]
    # Retry after an unconfirmed removal: nothing to unlink, but sync again.
    assert events(first, "forget", "--all") == [synced(state)]
    assert events(first, "recent") == []

    for code in ("EINVAL", "ENOTSUP", "EINTR"):
        log = events(first, "pause", code, FAULT_SYNC=code)
        assert log[1:] == saved + [synced(state)] * (code == "EINTR"), log
        assert report(first, "resume")["session"]["note"] == code

    # The change is visible but unconfirmed, so report exit 2 and keep it.
    for code in ("EIO", "ENOSPC"):
        failed = report(first, "pause", f"unconfirmed {code}", code=2, FAULT_SYNC=code)
        assert set(failed) == {"schema", "error", "error_code"}
        assert failed["error_code"] == "saved_unconfirmed"
        assert "visible but may not survive a power loss" in failed["error"], failed
        assert report(first, "resume")["session"]["note"] == f"unconfirmed {code}"
    run(first, binary, "forget", "1", code=2, FAULT_SYNC="EIO")
    assert not sessions.exists() and not list(state.glob(".sessions.*"))

    # Every directory created for the first save is recorded in its parent.
    base = home / "fresh"
    base.mkdir()
    fresh = base / "one" / "two" / "jarvis"
    log = events(first, "pause", XDG_STATE_HOME=str(fresh.parent))
    assert log[:3] == [synced(base), synced(base / "one"), synced(base / "one" / "two")], log
    assert log[-1] == synced(fresh)
    denied = home / "denied"
    run(first, binary, "pause", code=2, FAULT_SYNC="EIO", XDG_STATE_HOME=str(denied))
    assert not (denied / "jarvis").exists()

    # A parent without read permission cannot be synced. Only that is tolerated.
    if os.geteuid():  # Root ignores these permission bits.
        locked = home / "locked"
        locked.mkdir()
        locked.chmod(0o311)
        try:
            base = locked / "one"
            log = events(first, "pause", XDG_STATE_HOME=str(base))
            assert log[0] == synced(base) and log[1].startswith("sync-file "), log
            assert log[2:] == ["rename sessions.v1", synced(base / "jarvis")], log
            run(first, binary, "pause", code=2, FAULT_REOPEN="EMFILE",
                XDG_STATE_HOME=str(locked / "two"))
            assert not (locked / "two" / "jarvis").exists()
        finally:
            locked.chmod(0o700)


def missing_locks():
    sessions, lock = state / "sessions.v1", state / ".lock"
    advice = "does not support file locks. Set XDG_STATE_HOME to a directory on a local disk."

    def doctor(code=0, **faults):
        result = report(home, "doctor", code=code, **faults)
        return next(c for c in result["checks"] if c["id"] == "state")

    run(first, binary, "pause", "kept")
    saved = sessions.read_bytes()
    for fault in ("ENOLCK", "ENOTSUP", "EOPNOTSUPP", "EINVAL", "EIO"):
        faults = {"FAULT_LOCK": fault}
        unsupported = fault != "EIO"
        failed = report(first, "pause", "two", code=2, **faults)
        assert failed["error_code"] == ("no_locks" if unsupported else "other"), failed
        assert failed["error"].endswith(advice) == unsupported, failed
        for args in (("pause", "two"), ("forget", "1"), ("forget", "--project", "first"),
                     ("forget", "--all")):
            proc = sp.run((binary, *args), cwd=first, env=dict(env, **faults),
                          stdin=sp.DEVNULL, capture_output=True, timeout=15)
            assert proc.returncode == 2 and not proc.stdout, (args, fault, proc)
            assert (advice.encode() in proc.stderr) == unsupported, (args, fault, proc)
            assert os.fsencode(home) not in proc.stderr
        check = doctor(1 if unsupported else 2, **faults)
        assert check["status"] == ("FAIL" if unsupported else "UNKNOWN"), check
        assert ("local disk" in check["detail"]) == unsupported, check
        assert str(home) not in check["detail"]
        assert sessions.read_bytes() == saved and not list(state.glob(".sessions.*"))
        run(first, binary, "resume", **faults)

    # A lock held elsewhere works, and doctor neither waits for it nor creates one.
    with lock.open("r+b") as held:
        fcntl.lockf(held, fcntl.LOCK_EX)
        started = time.monotonic()
        assert doctor()["status"] == "PASS"
        assert time.monotonic() - started < 8  # Writers wait 10 seconds.
    lock.unlink()
    assert doctor(FAULT_LOCK="ENOLCK")["status"] == "PASS" and not lock.exists()
    run(first, binary, "forget", "--all")


def interrupted_saves():
    sessions = state / "sessions.v1"

    def forget(*args, code=0, **faults):
        proc = sp.run((binary, "forget", *args), cwd=home, env=dict(env, **faults),
                      stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert proc.returncode == code, (args, proc)
        output = proc.stdout + proc.stderr
        assert b"PRIVATE" not in output and b".sessions" not in output
        assert os.fsencode(home) not in output
        return output

    def interrupt(call):
        """Leave the complete copy of a pause killed before this call."""
        before = set(state.iterdir())
        run(first, binary, "pause", "PRIVATE_SECRET", code=-signal.SIGKILL, FAULT_KILL=call)
        copy, = set(state.iterdir()) - before
        assert b"PRIVATE_SECRET" in copy.read_bytes()
        return copy

    erased = b"Also erased %d leftover session file%s from interrupted saves."
    run(second, binary, "pause", "PRIVATE_OTHER")
    for selector in (("1",), ("--project", "first")):
        run(first, binary, "pause", "clean")
        copies = [interrupt("fsync"), interrupt("rename")]
        assert report(first, "resume")["session"]["note"] == "clean"
        assert erased % (2, b"s") in forget(*selector)
        assert not any(copy.exists() for copy in copies)
        assert b"PRIVATE_SECRET" not in sessions.read_bytes()
        kept = report(home, "resume", "--project", "second")["session"]
        assert kept["note"] == "PRIVATE_OTHER"

    # A copy that cannot be removed leaves the entry listed, never a success.
    run(first, binary, "pause", "clean")
    copy, before = interrupt("rename"), sessions.read_bytes()
    output = forget("1", code=2, FAULT_KEEP=copy.name)
    assert b"Cannot remove entry." in output and b"removed" not in output
    assert copy.exists() and sessions.read_bytes() == before
    # Nor does a failed selection touch it.
    forget("--project", "absent", code=1)
    assert copy.exists()
    assert erased % (1, b"") in forget("1") and not copy.exists()
    forget("--all")


def storage_errors():
    sessions = state / "sessions.v1"
    run(first, binary, "pause", "PRIVATE_NOTE")
    saved = sessions.read_bytes()

    def failed(*args, **faults):
        proc = sp.run((binary, *args), cwd=home, env=dict(env, **faults),
                      stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert proc.returncode == 2 and not proc.stdout, (args, faults, proc)
        assert sessions.read_bytes() == saved, (args, faults)
        assert b"PRIVATE" not in proc.stderr and os.fsencode(home) not in proc.stderr
        return proc.stderr

    # An entry that stays on disk is never reported as removed.
    for selector in (("1",), ("--project", "first"), ("--all",)):
        message = failed("forget", *selector, FAULT_KEEP=sessions.name)
        assert b"removed" not in message.lower(), (selector, message)

    # A device error is not damage, so never suggest erasing the history.
    message = failed("recent", FAULT_READ=sessions.name)
    assert b"damaged" not in message and b"forget --all" not in message, message
    result = report(home, "recent", code=2, FAULT_READ=sessions.name)
    assert result["error_code"] == "other", result
    assert names(report(home, "recent")) == ["first"]
    run(home, binary, "forget", "--all")


def scan_lookups():
    root = home / "tree"
    project = root / "team" / "project"
    (project / ".git").mkdir(parents=True)
    names = ["notes.txt", "link"]
    (root / names[0]).write_text("file")
    (root / names[1]).symlink_to(project)
    for kind in ("native", "unknown"):
        log = events(home, "scan", str(root), FAULT_DTYPE=kind)
        # A file system can omit entry types even without fault injection.
        for name in names:
            unknown = f"unknown {name}" in log
            assert kind != "unknown" or unknown, log
            assert (f"lookup {name}" in log) == unknown, log
        assert {"lookup team", "lookup project"} <= set(log), (kind, log)
        # The index does not depend on where the type came from.
        assert report(home, "find")["projects"] == [str(project)]


with tempfile.TemporaryDirectory(prefix="jalonne-state-faults-") as directory:
    home = Path(directory).resolve()
    state = home / "state" / "jarvis"
    first, second = home / "first", home / "second"
    env = dict(PATH=os.environ["PATH"], HOME=str(home),
               XDG_STATE_HOME=str(state.parent), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    env.update((key, value) for key, value in os.environ.items()
               if key in ("ASAN_OPTIONS", "UBSAN_OPTIONS"))
    for repo in (first, second):
        run(home, "git", "init", "-b", "main", repo)
        run(repo, "git", "commit", "--allow-empty", "-m", "fixture")
    overlapping_reads()
    print("ok reads overlapping a commit stay complete and hard links are refused")
    directory_sync()
    print("ok state directory synchronization follows each commit")
    missing_locks()
    print("ok a filesystem without locks is named and changes nothing")
    interrupted_saves()
    print("ok forgetting one project erases copies left by interrupted saves")
    scan_lookups()
    print("ok scan looks up only directories and entries of unknown type")
    storage_errors()
    print("ok a failed removal or read of the history is reported as such")
