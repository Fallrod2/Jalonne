"""Browse an offline sweep with a real PTY and three disposable worktrees."""
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import FRAME, assert_restored, settings

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

CSI = re.compile(rb"\x1b\[[0-9;?]*[a-zA-Z]")
NOTE = b"private-"
QUIT = b"q quit"
ESC = b"\x1b"


def run(cwd, *args):
    return sp.run(args, cwd=cwd, env=env, capture_output=True, check=True, timeout=15).stdout


def read_frame(key=b"", *, secret=None, end=FRAME):
    if key:
        os.write(master, key)
    data = b""
    deadline = time.monotonic() + 12
    while not (end.search(data) if end is FRAME else end in data):
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            raise AssertionError((key, end, data[-350:]))
        data += os.read(master, 8192)
    assert not re.search(rb"\x1b\[[0-9;]*m", data), "unexpected SGR or injected color"
    if secret is None:
        assert NOTE not in data, "note visible without opening detail"
    else:
        assert NOTE + secret in data, (secret, data)
        assert data.count(NOTE) == 1
    # A running sweep may have drawn several progress frames.
    return CSI.sub(b"", data.rsplit(b"\x1b[2J", 1)[-1]).decode()


def rows(frame, expected):
    assert "SWEEP" in frame, frame
    previous = -1
    for name, state in expected:
        line = next((line for line in frame.splitlines() if name in line), "")
        assert state in line, (name, state, frame)
        assert frame.index(name) > previous, frame
        previous = frame.index(name)


def paging():
    global master
    master, slave = pty.openpty()
    original = settings(slave)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 14, 38, 0, 0))
    try:
        with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                # Consume the entire two-line footer before requesting the sweep.
                read_frame()
                first = read_frame(b"s")
                assert "1 of 32" in first and "32 UNKNOWN" in first
                for n in range(2, 33):
                    frame = read_frame(b"j")
                    assert f"{n} of 32" in frame
                    assert max(map(len, frame.splitlines())) < 38
                    assert len(frame.splitlines()) < 14
                assert "item-00" in frame
                assert "32 of 32" in read_frame(b"f")
                assert "32 of 32" in read_frame(b"j")
                read_frame(b"q", end=b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def narrow_keys():
    """Below 66 columns the footer names each key and a word marks the filter."""
    global master
    master, slave = pty.openpty()
    original = settings(slave)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 14, 38, 0, 0))
    try:
        with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                read_frame()
                read_frame(b"s")
                for _ in range(31):
                    read_frame(b"j")
                for key, action in ((b"f", "all"), (b"f", "alerts")):
                    read_frame(key)
                    # Both sides of each width where the layout changes, and 50.
                    for columns in (38, 48, 49, 50, 53, 54, 58, 59, 65):
                        fcntl.ioctl(slave, termios.TIOCSWINSZ,
                                    struct.pack("HHHH", 14, columns, 0, 0))
                        proc.send_signal(signal.SIGWINCH)
                        frame = read_frame()
                        lines = frame.splitlines()
                        assert "32 of 32" in lines[0], frame
                        assert len(lines) < 14 and max(map(len, lines)) < columns, frame
                        keys = re.split(r"\s{2,}", lines[-1].strip())
                        assert {f"f {action}", "Enter note", "r scan"} <= set(keys), (columns, frame)
                        assert ("j/k move" in keys) == (columns >= 59), (columns, frame)
                        assert ("ALERTS" in frame) == (action == "all"), (columns, frame)
                read_frame(b"q", end=b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def duplicates():
    global master
    base = home / "dup"
    roots = [base / "one" / "tiger", base / "two" / "tiger",
             base / "course-algorithms" / "lion", base / "course-systems" / "lion",
             base / "solo"]
    for root in roots:
        run(home, "git", "init", "-q", "-b", "main", str(root))
        run(root, binary, "pause")
    for columns in (80, 38):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, columns, 0, 0))
        try:
            with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                          stderr=slave) as proc:
                try:
                    for frame in (read_frame(), read_frame(b"s")):
                        lines = frame.splitlines()
                        assert all(len(line) <= columns for line in lines), frame
                        labels = [re.split(r"\s{2,}", found[1])[0] for found in
                                  (re.match(r"  [> ] ?[ 0-9]\d +(.*)", line)
                                   for line in lines) if found][:5]
                        assert len(set(labels)) == 5 and "solo" in labels, frame
                        if columns == 80:
                            assert {"one/tiger", "two/tiger", "course-systems/lion"} <= set(labels), frame
                    if columns == 38:
                        # The newest session is selected. Move to two/tiger.
                        for _ in range(3):
                            read_frame(b"j")
                        os.write(master, b"\r")
                        data = b""
                        while QUIT not in data:
                            assert select.select([master], [], [], 5)[0], data
                            data += os.read(master, 8192)
                        path = next(x for x in CSI.sub(b"", data).decode().splitlines()
                                    if "PROJECT  " in x and "#" not in x)
                        assert path.endswith("two/tiger") and "~" in path, path
                        assert len(path) < columns, path
                    read_frame(b"q", end=b"\x1b[?1049l")
                    assert proc.wait(timeout=5) == 0
                finally:
                    if proc.poll() is None:
                        proc.kill()
        finally:
            os.close(slave)
            os.close(master)


def exercise(narrow):
    global master
    master, slave = pty.openpty()
    original = settings(slave)
    height, width = (14, 38) if narrow else (24, 80)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
    try:
        with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                home_frame = read_frame()
                assert "JALONNE" in home_frame
                if narrow:
                    assert max(map(len, home_frame.splitlines())) < width, home_frame
                overview = read_frame(b"s")
                expected = [("alpha", "REVIEW"), ("beta", "CLEAN"), ("gamma", "UNKNOWN")]
                rows(overview, expected)
                assert ("0 behind  local" if narrow else "0 behind   local path") in overview
                if narrow:
                    # Fixture names are ASCII. Decorative box characters occupy one cell.
                    assert len(overview.splitlines()) < height, overview
                    assert all(len(line) < width for line in overview.splitlines()), overview
                else:
                    read_frame(b"\r", secret=b"alpha")
                    rows(read_frame(b"\r"), expected)
                    rows(read_frame(b"j"), expected)
                    read_frame(b"\r", secret=b"beta")
                    rows(read_frame(ESC), expected)
                    rows(read_frame(b"k"), expected)
                    read_frame(b"\r", secret=b"alpha")
                    rows(read_frame(ESC), expected)
                    filtered = read_frame(b"f")
                    rows(filtered, [expected[0], expected[2]])
                    assert "beta" not in filtered, filtered
                    rows(read_frame(b"f"), expected)
                    run(home / "alpha", "git", "switch", "-c", "renamed", "--track", "origin/main")
                    assert "Branch changed" in read_frame(b"r")
                    run(home / "alpha", "git", "switch", "main")
                    (home / "beta").rename(home / "moved")
                    (home / "alpha" / "draft").unlink()
                    refreshed = read_frame(b"r")
                    rows(refreshed, [("alpha", "CLEAN"), ("beta", "UNKNOWN"), expected[2]])
                    # A cached match with the same repository shows no other copy.
                    seed = run(home / "alpha", "git", "remote", "get-url", "origin").decode()
                    head = run(home / "alpha", "git", "rev-parse", "HEAD").decode().strip()
                    run(home / "alpha", "git", "remote", "set-url", "origin", ".")
                    circular = read_frame(b"r")
                    rows(circular, [("alpha", "REVIEW")])
                    rows(circular, [("alpha", "Same repository")])
                    assert "0 behind   same repository" in circular, circular
                    assert "IN REPO   git remote -v" in circular, circular
                    # Ahead of a same-repository upstream must still suggest git remote -v, not receipt.
                    run(home / "alpha", "git", "-c", "user.name=Sample",
                        "-c", "user.email=a@example.invalid",
                        "commit", "--allow-empty", "-m", "ahead")
                    ahead_same = read_frame(b"r")
                    assert "1 ahead   0 behind   same repository" in ahead_same, ahead_same
                    assert "IN REPO   git remote -v" in ahead_same and "j receipt" not in ahead_same, ahead_same
                    # Another folder on this machine keeps the live receipt advice.
                    run(home / "alpha", "git", "remote", "set-url", "origin", seed.strip())
                    ahead_local = read_frame(b"r")
                    assert "1 ahead   0 behind   local path" in ahead_local, ahead_local
                    assert "IN REPO   j receipt (live)" in ahead_local, ahead_local
                    run(home / "alpha", "git", "reset", "--hard", head)
                    run(home / "alpha", "git", "update-ref", "MERGE_AUTOSTASH", head)
                    pending = read_frame(b"r")
                    rows(pending, [("alpha", "REVIEW"), ("beta", "UNKNOWN"), expected[2]])
                    assert "Operation pending" in pending and "j departure" in pending
                    assert max(map(len, pending.splitlines())) < width, pending
                    run(home / "alpha", "git", "update-ref", "-d", "MERGE_AUTOSTASH")
                    # A link without .gitmodules must show its reason beside REVIEW.
                    head = run(home / "alpha", "git", "rev-parse", "HEAD").decode().strip()
                    (home / "alpha" / "inner").mkdir()
                    run(home / "alpha", "git", "update-index", "--add", "--cacheinfo",
                        f"160000,{head},inner")
                    embedded = read_frame(b"r")
                    rows(embedded, [("alpha", "REVIEW")])
                    rows(embedded, [("alpha", "Embedded Git repo")])
                    (home / "alpha" / ".gitmodules").write_text(
                        '[submodule "inner"]\n\tpath = inner\n\turl = /srv/inner\n')
                    run(home / "alpha", "git", "add", ".gitmodules")
                    rows(read_frame(b"r"), [("alpha", "Local submodule")])
                    # A file there is invisible to Git, so the row becomes UNKNOWN.
                    (home / "alpha" / "inner" / "draft").touch()
                    unusable = read_frame(b"r")
                    rows(unusable, [("alpha", "UNKNOWN")])
                    rows(unusable, [("alpha", "Submodule unusable")])
                    assert "submodule" in unusable and "inner" not in unusable, unusable
                    assert max(map(len, unusable.splitlines())) < width, unusable
                    (home / "alpha" / "inner" / "draft").unlink()
                    assert "JALONNE" in read_frame(ESC)
                read_frame(b"q", end=b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def multiline_note():
    """Line breaks stay readable and contained in both interactive note views."""
    global master
    run(home / "alpha", binary, "pause", "private-one\033\nWarning  two")
    master, slave = pty.openpty()
    original = settings(slave)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 14, 38, 0, 0))
    try:
        with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                read_frame()
                detail = read_frame(b"\r", secret=b"one").splitlines()
                first = detail.index("Note     private-one\\u001b")
                assert detail[first + 1] == "         Warning  two", detail
                read_frame(b"\r")
                read_frame(b"s")
                preview = read_frame(b"\r", secret=b"one")
                assert "private-one? \u21b5 Warning" in preview, preview
                assert not any(line.startswith("Warning") for line in preview.splitlines())
                assert len(preview.splitlines()) < 14
                assert all(len(line) < 38 for line in preview.splitlines()), preview
                read_frame(b"q", end=b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


with tempfile.TemporaryDirectory(prefix="jarvis-overview-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home))
    run(home, "git", "init", "-b", "main", "seed")
    run(home / "seed", "git", "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "baseline")
    for name in ("gamma", "beta", "alpha"):
        run(home, "git", "clone", "seed", name)
        run(home / name, binary, "pause", "private-" + name + "\033[31m")
    (home / "seed").rename(home / "disconnected")
    (home / "gamma").rename(home / "missing")
    (home / "alpha" / "draft").touch()
    before = run(home, binary, "recent", "--json")
    assert [Path(s["root"]).name for s in json.loads(before)["sessions"]] == ["alpha", "beta", "gamma"]
    exercise(narrow=True)
    exercise(narrow=False)
    assert run(home, binary, "recent", "--json") == before
    multiline_note()
    for number in range(32):
        name = f"item-{number:02d}"
        run(home, "git", "init", "-q", "-b", "main", name)
        run(home / name, binary, "pause")
        (home / name).rename(home / f"moved-{number}")
    paging()
    narrow_keys()
    duplicates()
    print("ok 32-session paging and compact interactive sweep order, navigation, filter, privacy, refresh and compact layout")
