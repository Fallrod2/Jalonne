"""Scroll the opened interactive views with the arrows a mouse wheel sends."""
import fcntl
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

if not __debug__:
    raise RuntimeError("Run with assertions enabled")
binary = str(Path(sys.argv[1]).resolve())
RANGE = re.compile(rb"(\d+)-(\d+) of (\d+)")


def exercise(master, slave, view, height, width):
    output = b""

    def read(done):
        """Drain the terminal until done accepts what arrived since the call."""
        nonlocal output
        data, deadline = b"", time.monotonic() + 10
        while not done(data):
            if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
                raise AssertionError((view, data[-300:]))
            data += os.read(master, 8192)
        output += data
        return data

    def frames(keys, count=1):
        os.write(master, keys)
        data = read(lambda seen: len(FRAME.findall(seen)) >= count)
        shown = [tuple(map(int, RANGE.search(part).groups()))
                 for part in FRAME.split(data)[:-1]]
        assert len(shown) == count, (view, keys, shown)
        return shown

    def resize(rows):
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, width, 0, 0))

    original = settings(slave)
    resize(height)
    with sp.Popen([binary, "-i"], cwd=repo, env=env, stdin=slave, stdout=slave,
                  stderr=slave) as proc:
        try:
            read(FRAME.search)
            top = first, last, total = frames(view)[0]
            room = last
            assert first == 1 and total > room + 3, (view, top)
            for prefix in (b"\x1b[", b"\x1bO"):
                # Each notch is one write. Every row is on screen in some frame.
                previous = top
                while previous[1] < total:
                    for shown in frames((prefix + b"B") * 3, 3):
                        step = int(previous[1] < total)
                        assert shown == (previous[0] + step, previous[1] + step, total), (
                            view, previous, shown)
                        previous = shown
                assert frames(prefix + b"B") == [previous], "scrolled past the end"
                while previous[0] > 1:
                    for shown in frames((prefix + b"A") * 3, 3):
                        step = int(previous[0] > 1)
                        assert shown == (previous[0] - step, previous[1] - step, total), (
                            view, previous, shown)
                        previous = shown
                assert previous == top
            # j and k still turn a page, also from a row between two pages.
            second = room + 1, min(2 * room, total), total
            assert frames(b"j") == [second] and frames(b"k") == [top]
            frames(b"\x1b[B" * 3, 3)
            assert frames(b"j") == [(room + 4, min(2 * room + 3, total), total)]
            assert frames(b"k") == [(4, room + 3, total)]
            # A resize starts on a whole page again.
            resize(height + 1)
            proc.send_signal(signal.SIGWINCH)
            assert frames(b"") == [(1, room + 1, total)]
            assert frames(b"\x1b[B") == [(2, room + 2, total)]
            os.write(master, b"q")
            read(lambda seen: b"\x1b[?1049l" in seen)
            assert proc.wait(timeout=10) == 0
            assert_restored(slave, original)
        finally:
            if proc.poll() is None:
                proc.kill()
    # Nothing asks the terminal to report or translate the wheel differently.
    assert set(re.findall(rb"\x1b\[\?(\d+)[hl]", output)) == {b"1049", b"25", b"2004"}


with tempfile.TemporaryDirectory(prefix="jalonne-scroll-") as directory:
    home = Path(directory).resolve()
    repo = home / "project"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color", NO_COLOR="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home))
    for role in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{role}_NAME": "Fixture", f"GIT_{role}_EMAIL": "a@example.invalid"})

    def run(*args):
        sp.run(args, cwd=repo if repo.exists() else home, env=env, check=True,
               capture_output=True, timeout=15)

    run("git", "init", "-q", "-b", "main", repo)
    run("git", "commit", "-q", "--allow-empty", "-m", "one")
    run(binary, "pause", "\n".join(f"line {n}" for n in range(60)))
    for n in range(62):
        (repo / f"file{n:02}").touch()
    run("git", "add", ".")
    run("git", "commit", "-q", "-m", "two")
    master, slave = pty.openpty()
    try:
        for view, height, width in ((b"c", 24, 80), (b"c", 14, 38), (b"\r", 24, 80),
                                    (b"\r", 14, 38), (b"d", 14, 40)):
            exercise(master, slave, view, height, width)
    finally:
        os.close(slave)
        os.close(master)
    print("ok wheel bursts, single rows, pages and resize in the opened views")
