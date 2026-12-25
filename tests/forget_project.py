"""Forget exactly one saved project without opening or changing a checkout."""
import fcntl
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


def run(*args, cwd=None, code=0):
    proc = sp.run([binary, *args], cwd=cwd or home, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode)
    if args[0] == "forget":
        assert b"private-note" not in proc.stdout + proc.stderr
        assert os.fsencode(home) not in proc.stdout + proc.stderr
        if code:
            assert not proc.stdout and proc.stderr
    return proc.stdout


def removed_line(name):
    return f"Saved context removed for {name}. Worktrees are unchanged.\n".encode()


def refused(*args, cause):
    proc = sp.run([binary, "forget", *args], cwd=home, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == 2 and not proc.stdout, (args, proc)
    assert proc.stderr.startswith(b"j: Cannot remove entry. ") and cause in proc.stderr, proc
    assert proc.stderr.count(b"\n") == 1 and os.fsencode(home) not in proc.stderr, proc


def recent():
    return json.loads(run("recent", "--json"))["sessions"]


def worktrees():
    return {p.relative_to(projects): p.read_bytes() if p.is_file() else None
            for p in projects.rglob("*")}


def has_open(pid, target):
    try:
        for entry in os.scandir(f"/proc/{pid}/fd"):
            if os.path.samestat(os.stat(entry.path), target):
                return True
    except FileNotFoundError:
        pass  # A descriptor closed while listing.
    return False


def reorder_while_waiting(db, original, target):
    # Wait until the writer holds the lock file open, never a guessed startup time.
    if not Path("/proc/self/fd").is_dir():
        print("skip waiting writer test (no /proc descriptor list)")
        return
    run("pause", "--keep-note", cwd=target)
    reordered = recent()
    assert reordered[0]["root"] == str(target)
    replacement = db.with_name("next.v1")
    db.rename(replacement)
    db.touch(mode=0o600)
    db.write_bytes(original)
    with db.with_name(".lock").open("r+b") as lock:
        held = os.fstat(lock.fileno())
        fcntl.lockf(lock, fcntl.LOCK_EX)
        with sp.Popen([binary, "forget", "--project", "lab one/api"], cwd=home, env=env,
                      stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE) as child:
            try:
                deadline = time.monotonic() + 8
                while not has_open(child.pid, held):
                    assert child.poll() is None, "forget exited before acquiring the writer lock"
                    assert time.monotonic() < deadline, "forget did not open the session lock"
                    time.sleep(0.01)
                # Give a writer that wrongly reads before locking time to do so.
                time.sleep(0.2)
                assert child.poll() is None, "forget did not wait for the writer lock"
                replacement.replace(db)
                fcntl.lockf(lock, fcntl.LOCK_UN)
                out, err = child.communicate(timeout=10)
                assert child.returncode == 0 and b"private-note" not in out + err
                assert out == removed_line("lab one/api")
            finally:
                if child.poll() is None:
                    child.kill()
    assert recent() == reordered[1:], "forget used the old position instead of the selected project"
    db.write_bytes(original)


def give_up_on_held_lock(db, original, cwd):
    # A stuck writer must neither hang other writers nor lose its lock.
    message = b"Another process is still updating saved history. Nothing changed. Try again later."
    commands = (("pause", "private-note-late"), ("pause", "--json"), ("forget", "1"),
                ("forget", "--project", "lab one/api"), ("forget", "--all"))
    with db.with_name(".lock").open("r+b") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX)
        start = time.monotonic()
        children = [sp.Popen([binary, *args], cwd=cwd, env=env, stdin=sp.DEVNULL,
                             stdout=sp.PIPE, stderr=sp.PIPE) for args in commands]
        try:
            for args, child in zip(commands, children):
                out, err = child.communicate(timeout=max(0.1, start + 20 - time.monotonic()))
                assert child.returncode == 2, (args, child.returncode, err)
                assert time.monotonic() - start >= 9.9, (args, "gave up early")
                if "--json" in args:
                    data = json.loads(out)
                    assert data["schema"] == 1 and data["error"] == message.decode() and not err
                    assert data["error_code"] == "history_busy"
                else:
                    assert not out and err == b"j: " + message + b"\n", (args, out, err)
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                child.communicate()
        # Another process still sees our lock, on the same file.
        probe = ("import fcntl, sys\n"
                 "try: fcntl.lockf(open(sys.argv[1], 'r+b'), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
                 "except OSError: sys.exit(3)\n")
        lock_path = db.with_name(".lock")
        assert sp.run([sys.executable, "-I", "-c", probe, lock_path], timeout=15).returncode == 3
        assert os.fstat(lock.fileno()).st_ino == lock_path.stat().st_ino
        assert db.read_bytes() == original


with tempfile.TemporaryDirectory(prefix="jalonne-forget-") as directory:
    home = Path(directory).resolve()
    projects = home / "projects"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C", GIT_ALLOW_PROTOCOL="file",
               XDG_STATE_HOME=str(home / "state"), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1")
    run("forget", "1", code=1)
    assert not (home / "state").exists()
    run("forget", "--project", "missing", code=1)
    assert recent() == []

    one, two, similar, numbered = (projects / p for p in ("lab one/api", "lab two/api", "myapi", "1"))
    for root in (one, two, numbered, similar):
        sp.run(["git", "init", "-q", "-b", "main", root], env=env, check=True, timeout=15)
        (root / "draft").write_text("staged")
        sp.run(["git", "add", "draft"], env=env, cwd=root, check=True, timeout=15)
        (root / "draft").write_text("local edits")
        run("pause", "private-note-" + root.name, cwd=root)
    initial = recent()
    assert [s["root"] for s in initial] == list(map(str, (similar, numbered, two, one)))
    db, = (home / "state").glob("*/sessions.v1")
    original = db.read_bytes()
    before = worktrees()

    # A missing position is a selection miss, not a storage failure.
    run("forget", str(len(initial) + 1), code=1)
    assert db.read_bytes() == original and worktrees() == before

    for query in ("api", "API", "absent", "one/api", "/lab one/api", "myap"):
        run("resume", "--project", query, code=1)
        run("forget", "--project", query, code=1)
        assert db.read_bytes() == original
    for args in (("--project",), ("--project", ""), ("--project", "--all"),
                 ("--project", "myapi", "--all"), ("--all", "--project", "myapi"),
                 ("--project", "myapi", "1"), ("1", "--project", "myapi"),
                 ("--project", "myapi", "--project", "1"), ("--project", "myapi", "--json"),
                 ("--project", "myapi", "--path"), ("--project", "myapi", "--changes")):
        run("forget", *args, code=64)
        assert db.read_bytes() == original

    db.chmod(0o644)
    for args in (("--project", "myapi"), ("1",)):
        run("forget", *args, code=2)
        assert db.read_bytes() == original
    db.chmod(0o600)
    db.write_bytes(original[:3])
    for args in (("--project", "myapi"), ("1",)):
        run("forget", *args, code=2)
        assert db.read_bytes() == original[:3]
    db.write_bytes(original)

    reorder_while_waiting(db, original, one)
    assert recent() == initial and worktrees() == before
    give_up_on_held_lock(db, original, one)
    assert recent() == initial and worktrees() == before

    # A numeric name is not a position. Matching requires complete path components.
    assert run("forget", "--project", "1") == removed_line("1")
    assert recent() == [initial[0], initial[2], initial[3]]
    assert run("forget", "--project", "lab one/api") == removed_line("lab one/api")
    assert recent() == [initial[0], initial[2]]
    assert run("resume", "--project", "api", "--path") == os.fsencode(two) + b"\n"
    run("forget", "--project", "api")
    assert recent() == [initial[0]]
    assert json.loads(run("resume", "--json"))["session"]["note"] == "private-note-myapi"
    assert worktrees() == before

    # Removing a stale entry by absolute path requires neither Git nor a live project.
    similar.rename(projects / "moved")
    env["PATH"] = str(home / "no-tools")
    before = worktrees()
    run("forget", "--project", similar)
    assert recent() == [] and worktrees() == before
    env["PATH"] = os.environ["PATH"]
    dashed, option_named = projects / "-équipe=a", projects / "--all"
    for root in (dashed, option_named):
        sp.run(["git", "init", "-q", "-b", "main", root], env=env, check=True, timeout=15)
        run("pause", "private-note-special", cwd=root)
    saved = db.read_bytes()
    for args in (("--project=",),
                 ("--project=-équipe=a", "--project=-équipe=a"),
                 ("--project=-équipe=a", "--project", str(dashed)),
                 ("--project", str(dashed), "--project=-équipe=a")):
        run("forget", *args, code=64)
        assert db.read_bytes() == saved
    run("forget", "--project=--all")
    assert [s["root"] for s in recent()] == [str(dashed)]
    assert run("forget", "--project=-équipe=a") == removed_line("-équipe=a")
    assert recent() == [] and dashed.is_dir() and option_named.is_dir()

    # Resubmitting the last removed position stays a generic, private miss.
    run("pause", "private-note-resubmitted", cwd=dashed)
    before = worktrees()
    run("forget", "1")
    assert not db.exists()
    run("forget", "1", code=1)
    assert not db.exists() and worktrees() == before

    # Only an explicit --all may discard history that no longer decodes.
    run("pause", "private-note-damaged", cwd=dashed)
    good = db.read_bytes()
    damaged = (b"", b"junk", good[:3], good[:-1], good + b"x",
               good[:12] + bytes([good[12] ^ 1]) + good[13:],
               b"JARVIS9" + good[7:], bytes(1 << 20))
    for data in damaged:
        db.write_bytes(data)
        for args in (("1",), ("--project", str(dashed))):
            refused(*args, cause=b"damaged or incompatible. Back up sessions.v1 in $XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default. "
                    b"Then use j forget --all")
            assert db.read_bytes() == data
        run("pause", "private-note-new", cwd=dashed, code=2)
        assert db.read_bytes() == data
        # The number of lost entries is unknown, so never report zero.
        assert run("forget", "--all") == (b"Removed unreadable saved history. "
                                          b"Worktrees are unchanged.\n")
        assert not db.exists()
        run("pause", "private-note-damaged", cwd=dashed)
        assert len(recent()) == 1

    # Damage never relaxes the file checks, so unsafe objects stay in place.
    db.write_bytes(b"junk")
    for mode in (0o644, 0o400, 0o660):
        db.chmod(mode)
        refused("--all", cause=b"file mode 0600 of sessions.v1 and .lock in $XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default.")
        assert db.stat().st_mode & 0o777 == mode
    db.chmod(0o600)
    other = home / "other-link"
    os.link(db, other)
    run("forget", "--all", code=2)
    assert db.read_bytes() == b"junk" and db.stat().st_nlink == 2
    db.unlink()
    db.symlink_to(other)
    refused("--all", cause=b"symbolic link")
    assert db.is_symlink() and other.read_bytes() == b"junk"
    db.unlink()
    db.mkdir(mode=0o600)
    run("forget", "--all", code=2)
    assert db.is_dir()
    db.rmdir()
    os.mkfifo(db, 0o600)
    run("forget", "--all", code=2)
    assert db.is_fifo()
    db.unlink()
    assert worktrees() == before

    # By position the name comes from the deleted entry, with controls escaped.
    env["LC_ALL"] = "C.UTF-8" if sys.platform.startswith("linux") else "en_US.UTF-8"
    odd = projects / "odd\x1b[2J\u202ename"
    sp.run(["git", "init", "-q", "-b", "main", odd], env=env, check=True, timeout=15)
    for root in (dashed, odd):
        run("pause", "private-note-odd", cwd=root)
    assert run("forget", "1") == removed_line("odd\\u001b[2J\\u202ename")
    run("pause", "private-note-odd", cwd=odd)
    assert run("forget", "--all") == b"Removed 2 saved entries. Worktrees are unchanged.\n"
    assert run("forget", "--all") == b"Removed 0 saved entries. Worktrees are unchanged.\n"
    run("pause", "private-note-odd", cwd=dashed)
    assert run("forget", "--all") == b"Removed 1 saved entry. Worktrees are unchanged.\n"
    print("ok forget by exact project, ambiguity, invalid combinations, private state and stale roots")
