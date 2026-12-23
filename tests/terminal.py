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

from pty_checks import assert_restored, visible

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
    os.close(master)
    os.close(slave)
    print("ok terminal movement, private detail, resize, refresh and signal cleanup")


def frame(size, key=b""):
    if key:
        os.write(master, key)
    data = until(b"q quit\r\n")
    return visible(data, *size)


def pages(size, shown, pinned):
    """Read every page forward, then return to the first one."""
    body = []
    for step in range(200):
        text = "\n".join(shown)
        assert "q quit" in text and all(line in text for line in pinned), (size, text)
        body += [line for line in shown[len(pinned) + 1:] if line and "q quit" not in line]
        if "  MORE  " not in text:
            break
        assert "  MORE  " in body.pop()
        shown = frame(size, b"j")
    if step:
        assert "  END   " in body.pop()
        assert frame(size, b"j") == shown, "paged past the end"
        for _ in range(step):
            shown = frame(size, b"k")
        assert frame(size, b"k") == shown, "paged before the start"
    return " ".join(" ".join(body).split()), step + 1


SIZES = (14, 38), (14, 80), (24, 80), (15, 39), (18, 47), (40, 120)

with tempfile.TemporaryDirectory(prefix="jarvis-pages-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", NO_COLOR="1")
    for role in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{role}_NAME": "Fixture", f"GIT_{role}_EMAIL": "a@example.invalid"})
    repo = home / "project"

    def run(*args):
        return sp.run(args, cwd=repo if repo.exists() else home, env=env, check=True,
                      capture_output=True, timeout=15).stdout.decode()

    def git(*args):
        return run("git", *args).strip()

    git("init", "-q", "--bare", "-b", "main", home / "origin.git")
    git("clone", "-q", home / "origin.git", repo)
    (repo / "f").write_text("0")
    git("add", "f")
    git("commit", "-qm", "one")
    git("push", "-qu", "origin", "HEAD:main")
    old = git("rev-parse", "--short=10", "HEAD")
    words = " ".join(f"word{n:03}" for n in range(1, 114))
    # Exactly 1024 bytes, with wide and combining characters and a control.
    note = words + " \u754c\u754c e\u0301\x1b[31m "
    note += "z" * (1024 - len(note.encode()))
    escaped = note.replace("\x1b", "\\u001b")
    run(binary, "pause", note)
    (repo / "f").write_text("1")
    git("add", "f")

    master, slave = pty.openpty()
    original = termios.tcgetattr(slave)

    def browse(size, check):
        resize(*size)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=repo, env=env) as proc:
            try:
                frame(size)
                check(proc)
                os.write(master, b"q")
                assert proc.wait(timeout=5) == 0
                until(b"\x1b[?1049l")
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()

    def staged(proc):
        shown = frame(size, b"d")
        assert "WARNING  staged           1" in shown, (size, shown)
        text, count = pages(size, shown, ("Departure check", "1 alert   0 unknown"))
        # Every line of the command remains reachable, whatever the width.
        report = sp.run([binary, "departure"], cwd=repo, env=env, capture_output=True, timeout=15)
        assert report.returncode == 1
        for line in report.stdout.decode().splitlines()[1:]:
            assert " ".join(line.split()) in text, (size, line, text)
        assert (count > 1) == (size[0] < 20), (size, count)

    for size in SIZES:
        browse(size, staged)

    # Conflicting evidence stays first and counted on every page.
    git("stash", "-q")
    git("branch", "alone")

    def mixed(proc):
        shown = frame(size, b"d")
        assert any(line.startswith("UNKNOWN  other_branches") for line in shown)
        assert any(line.startswith("WARNING  stash") for line in shown)
        text, _ = pages(size, shown, ("Departure check", "1 alert   1 unknown"))
        assert "Review individual branches with git branch -vv" in text

    for size in SIZES:
        browse(size, mixed)

    branch = "topic/" + "long-" * 20 + "end"
    git("checkout", "-qb", branch)
    git("commit", "-q", "--allow-empty", "-m", "two")
    new = git("rev-parse", "--short=10", "HEAD")
    pinned = "RESUME   project", old, new, "Warning  Branch or commit changed"

    def detail(proc):
        shown = frame(size, b"\r")
        text, count = pages(size, shown, pinned)
        packed = text.replace(" ", "")
        assert escaped.replace(" ", "") in packed, (size, text)
        assert str(repo) in packed and "word001 word002" in text
        assert "Branchmain" in packed and "Nowon" + branch in packed
        assert (count > 1) == (size[0] < 40), (size, count)

    for size in SIZES:
        browse(size, detail)

    def resized(proc):
        def change(rows, columns):
            resize(rows, columns)
            proc.send_signal(signal.SIGWINCH)
            return frame((rows, columns))

        for key, fixed in ((b"\r", pinned), (b"d", ("Departure check", "1 alert   2 unknown"))):
            frame((14, 38), key)
            assert any("  MORE  7-" in line or "  MORE  9-" in line
                       for line in frame((14, 38), b"j"))
            # Growing past the current page must not leave an empty body.
            for new_size in ((24, 80), (50, 200), (14, 38), (10, 32), (14, 80), (14, 38)):
                shown = change(*new_size)
                if new_size == (10, 32):
                    for ignored in (b"j", b"k"):
                        assert "Resize" in "\n".join(shown), shown
                        shown = frame(new_size, ignored)
                    continue
                assert all(any(line in row for row in shown) for line in fixed), shown
                assert len([line for line in shown if line]) > len(fixed) + 3, shown
            while "  MORE  1-" not in "\n".join(shown):
                shown = frame((14, 38), b"k")
            pages((14, 38), shown, fixed)
            frame((14, 38), b"\x1b")

    browse((14, 38), resized)

    # A missing worktree keeps its warning above the same note.
    repo.rename(home / "moved")
    repo = home / "moved"

    def missing(proc):
        pages(size, frame(size, b"\r"),
              ("RESUME   project", old, "Warning  Saved worktree unavailable."))

    for size in SIZES[:3]:
        browse(size, missing)
    os.close(master)
    os.close(slave)
    print("ok paged departure and detail views at small sizes, during resize and with long notes")
