"""Exercise the actual dashboard in a pseudo-terminal, using disposable state."""
import fcntl
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import assert_restored

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def until(needle):
    data = b""
    deadline = time.monotonic() + 6
    while needle not in data:
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            raise AssertionError((needle, data[-250:]))
        data += os.read(master, 8192)
    return data


def resize(rows, columns):
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


with tempfile.TemporaryDirectory(prefix="jarvis-pty-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", NO_COLOR="1")
    for name in ("parser", "allocator"):
        repo = home / name
        sp.run(["git", "init", "-q", "-b", "main", repo], env=env, check=True)
        sp.run([binary, "pause", "note-" + name + "\033[31m"], cwd=repo, env=env,
               capture_output=True, check=True)
    master, slave = pty.openpty()
    original = termios.tcgetattr(slave)
    for leave in ("quit", "interrupt", "signal"):
        resize(24, 80)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=repo, env=env) as proc:
            try:
                first = until(b"q quit")
                assert b"note-" not in first and b"\x1b[1;36m" not in first
                assert b"allocator" in first and b"parser" in first
                if leave == "quit":
                    os.write(master, b"\x1b[B")
                    assert b">  2" in until(b"q quit")
                    os.write(master, b"\r")
                    detail = until(b"Enter back")
                    assert b"note-parser" in detail and b"\x1b[31m" not in detail
                    resize(10, 32)
                    proc.send_signal(signal.SIGWINCH)
                    until(b"Resize")
                    os.write(master, b"\x1b")
                    until(b"Resize")
                    resize(24, 80)
                    proc.send_signal(signal.SIGWINCH)
                    until(b"j/k move")
                    os.write(master, b"d")
                    assert b"Departure check" in until(b"Enter back")
                    os.write(master, b"\r")
                    until(b"j/k move")
                    os.write(master, b"r")
                    until(b">  1")
                    os.write(master, b"q")
                elif leave == "interrupt":
                    os.write(master, b"\x03")
                else:
                    proc.terminate()
                assert proc.wait(timeout=5) == 0
                until(b"\x1b[?1049l")
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()

    # Departure stays reachable when only the current commit is unreadable.
    sp.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, env=env, check=True)
    head = sp.run(["git", "rev-parse", "HEAD"], cwd=repo, env=env, check=True,
                  capture_output=True, text=True).stdout.strip()
    (repo / ".git" / "objects" / head[:2] / head[2:]).rename(home / "lost-commit")
    with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                  cwd=repo, env=env) as proc:
        try:
            assert b"Git worktree unavailable" in until(b"q quit")
            os.write(master, b"d")
            detail = until(b"Enter back")
            assert b"Departure check" in detail and b"UNKNOWN  repository" in detail
            os.write(master, b"q")
            assert proc.wait(timeout=5) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    os.close(master)
    os.close(slave)
    print("ok terminal movement, private detail, resize, refresh and signal cleanup")
