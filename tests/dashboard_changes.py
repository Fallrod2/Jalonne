"""Compare the highlighted pause in an actual interactive dashboard."""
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
from unicodedata import east_asian_width

from pty_checks import FRAME, assert_restored, settings

if not __debug__:
    raise RuntimeError("Run with assertions enabled")
binary = str(Path(sys.argv[1]).resolve())
ESC = b"\x1b"


def run(cwd, *args):
    return sp.run(args, cwd=cwd, env=env, capture_output=True, check=True, timeout=15).stdout


def size(slave, height, width):
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))


def exercise(blocked=False):
    master, slave = pty.openpty()
    original = settings(slave)
    size(slave, 14, 38)

    def frame(key=b"", end=FRAME):
        if key:
            os.write(master, key)
        data = b""
        deadline = time.monotonic() + 10
        while not re.search(end, data):
            if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
                raise AssertionError((key, end, data[-350:]))
            data += os.read(master, 8192)
        assert not any(word in data for word in
                       (b"secret-", b"draft-only", b"index-only", b"\x1b[31m", b"hidden-content"))
        # The final cursor movement is not a line of the frame.
        return re.sub(rb"\x1b\[\d+;\d+H", b"", data.rsplit(b"\x1b[2J", 1)[-1]).decode()

    def check_error():
        message = frame(b"c")
        assert "Comparison unavailable" in message
        assert "Esc then c to retry" in message and "j resume" not in message, message
        assert max(map(len, message.splitlines())) < 38

    try:
        with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                initial = frame()
                for hint in ("j/k move", "Enter", "c paths", "s sweep", "d depart", "r reload", "q quit"):
                    assert hint in initial, (hint, initial)
                assert ">  1" in initial, initial
                assert len(initial.splitlines()) <= 14 and max(map(len, initial.splitlines())) < 38, initial
                if blocked:
                    check_error()
                else:
                    assert "No committed path changes" in frame(b"c")
                    assert ">  1" in frame(b"\r")
                    assert ">  2" in frame(b"j")
                    # Cancel before the first Git subprocess, then retry.
                    assert ">  2" in frame(b"c" + ESC)
                    first = frame(b"c")
                    assert "COMMITTED PATHS / beta" in first, first
                    assert "1-6 of 15" in first and "A  00?[31m?" in first, first
                    assert "D  01" in first and "M  02" in first
                    # Long common prefixes leave both names visible at 38 columns.
                    rows = [line for line in first.splitlines() if line.startswith(("  M  ~", "  D  ~"))]
                    assert len(rows) == 2 and rows[0].endswith("/keep.c") and rows[1].endswith("/lost.c"), first
                    # A wide character and a control character at the visible end of
                    # a single long filename remain intact and sanitized.
                    assert "終?.c" in first
                    assert len(first.splitlines()) < 14
                    assert all(sum(2 if east_asian_width(c) in ("W", "F") else 1 for c in line) < 38
                               for line in first.splitlines()), first
                    # A page turn must not re-read even a worktree that has disappeared.
                    beta.rename(home / "moved")
                    assert "7-12 of 15" in frame(ESC + b"[B")
                    assert "13-15 of 15" in frame(b"j")
                    assert "A  14" in frame(b"j")
                    assert "7-12 of 15" in frame(ESC + b"[A")
                    size(slave, 10, 32)
                    proc.send_signal(signal.SIGWINCH)
                    for key in (b"", b"j"):
                        small = frame(key)
                        assert "Resize" in small
                        assert all(len(line) < 32 for line in small.splitlines()), small
                    size(slave, 24, 80)
                    proc.send_signal(signal.SIGWINCH)
                    assert "1-15 of 15" in frame()
                    assert ">  2" in frame(ESC)
                    size(slave, 14, 38)
                    proc.send_signal(signal.SIGWINCH)
                    assert ">  2" in frame()
                    check_error()
                    assert ">  2" in frame(ESC)
                    (home / "moved").rename(beta)
                    retry = frame(b"c")
                    assert "1-6 of 15" in retry and "COMMITTED PATHS / beta" in retry
                    assert ">  2" in frame(ESC)
                    os.write(master, b"c")
                frame(b"\x03", end=re.escape(b"\x1b[?1049l"))
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


with tempfile.TemporaryDirectory(prefix="jalonne-paths-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home),
               GIT_AUTHOR_NAME="Sample", GIT_AUTHOR_EMAIL="a@example.invalid",
               GIT_COMMITTER_NAME="Sample", GIT_COMMITTER_EMAIL="a@example.invalid")
    beta = home / "beta"
    run(home, "git", "init", "-b", "main", "beta")
    long_directory = beta / "03-shared-prefix-long-component" / ("界" * 16)
    long_directory.mkdir(parents=True)
    (long_directory / "keep.c").touch()
    (long_directory / "lost.c").touch()
    for path in ("01", "02"):
        (beta / path).touch()
    run(beta, "git", "add", ".")
    run(beta, "git", "commit", "-m", "baseline")
    run(beta, binary, "pause", "secret-beta")
    run(home, "git", "clone", "beta", "alpha")
    run(home / "alpha", binary, "pause", "secret-alpha")
    (beta / "00\x1b[31m\n").touch()
    (beta / "01").unlink()
    (beta / "02").write_text("hidden-content")
    (long_directory / "keep.c").write_text("hidden-content")
    (long_directory / "lost.c").unlink()
    (beta / ("05" + "x" * 100 + "終\n.c")).touch()
    for i in range(6, 15):
        (beta / f"{i:02}").touch()
    run(beta, "git", "add", ".")
    run(beta, "git", "commit", "-m", "update")
    (beta / "index-only").touch()
    run(beta, "git", "add", "index-only")
    (beta / "draft-only").touch()
    before = run(home, binary, "recent", "--json")
    exercise()
    assert run(home, binary, "recent", "--json") == before
    env["GIT_DIR"] = str(beta / ".git")
    exercise(blocked=True)
    print("ok dashboard path comparison, paging, resize, selection, privacy, overrides and Ctrl-C")
