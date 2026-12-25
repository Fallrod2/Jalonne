"""Check in a pseudo-terminal that quick or repeated Escape presses are not lost."""
import contextlib
import faulthandler
import fcntl
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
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
faulthandler.dump_traceback_later(300, exit=True)

ESC = b"\x1b"
LIST, CONTEXT, SWEEP, CHECKING = b"j/k move  Enter open", b"RESUME   p1", b"Enter note", b"CHECKING"


@contextlib.contextmanager
def dashboard(cwd, env):
    """Start j -i. Give a function that sends keys and waits for the next frame."""
    master, slave = pty.openpty()
    original = settings(slave)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 90, 0, 0))

    def frame(keys, expected, held=False):
        """A held key repeats every 30 ms until the frame is there."""
        data = b""
        os.write(master, keys)
        deadline = time.monotonic() + 10
        while not (expected in data and (expected == CHECKING or FRAME.search(data))):
            assert time.monotonic() < deadline, (keys, expected, data[-160:])
            if select.select([master], [], [], 0.03)[0]:
                data += os.read(master, 8192)
            elif held:
                os.write(master, keys)
        # The last repeat can arrive after the frame. Read alone it is an Escape,
        # but the next key would join it. Wait until it has been handled.
        while held and select.select([master], [], [], 0.5)[0]:
            os.read(master, 8192)
        return data

    def begin(start):
        """Send an unfinished sequence. Over a second later it has ended, so repeat it."""
        while True:
            sent = time.monotonic()
            os.write(master, start)
            drawn = select.select([master], [], [], 0.1)[0]
            if time.monotonic() - sent < 0.7:
                assert not drawn, os.read(master, 8192)
                return
            frame(b"", SWEEP)

    def leave(keys):
        os.write(master, keys)
        deadline = time.monotonic() + 10
        while proc.poll() is None:
            assert time.monotonic() < deadline, keys
            if select.select([master], [], [], 0.03)[0]:
                with contextlib.suppress(OSError):
                    os.read(master, 8192)
        assert proc.returncode == 0, (keys, proc.returncode)
        assert_restored(slave, original)

    with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                  cwd=cwd, env=env) as proc:
        try:
            frame(b"", LIST)
            yield frame, leave, begin
            assert proc.poll() is not None
        finally:
            if proc.poll() is None:
                proc.kill()
    os.close(master)
    os.close(slave)


with tempfile.TemporaryDirectory(prefix="jarvis-escape-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color", NO_COLOR="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home))
    for name in ("p0", "p1"):
        repo = home / name
        sp.run(["git", "init", "-q", "-b", "main", repo], env=env, check=True)
        sp.run([binary, "pause"], cwd=repo, env=env, capture_output=True, check=True)
    # Git answers at once until the marker exists, then stalls far beyond any wait here.
    stalled = home / "stalled"
    wrapper = home / "bin" / "git"
    wrapper.parent.mkdir()
    wrapper.write_text(f"#!/bin/sh\n[ ! -e {shlex.quote(str(stalled))} ] || sleep 60\n"
                       f"exec {shlex.quote(shutil.which('git'))} \"$@\"\n")
    wrapper.chmod(0o700)
    slow = {**env, "PATH": f"{wrapper.parent}{os.pathsep}{env['PATH']}",
            "JALONNE_GIT_TIMEOUT": "60"}

    # Escapes received together count as one, in every view and while Git runs.
    with dashboard(repo, slow) as (frame, leave, begin):
        for presses in (ESC, ESC * 2, ESC * 5):
            frame(b"\r", CONTEXT)
            frame(presses, LIST)
            frame(b"d", b"Enter back")
            frame(presses, LIST)
            frame(b"c", b"Esc then c to retry")
            frame(presses, LIST)
            frame(b"s", SWEEP)
            frame(b"\r", b"Enter hide")
            frame(presses, SWEEP)
            frame(presses, LIST)
            stalled.touch()
            frame(b"s", CHECKING)
            frame(presses, LIST)
            stalled.unlink()
        # A held key must not wait for its release.
        frame(b"\r", CONTEXT)
        frame(ESC, LIST, held=True)
        stalled.touch()
        frame(b"s", CHECKING)
        frame(ESC, LIST, held=True)
        stalled.unlink()
        leave(b"q")

    # What follows Escape keeps its meaning, whole or in pieces. The sweep
    # view draws one frame for each key, even an ignored one.
    with dashboard(repo, env) as (frame, leave, begin):
        frame(b"s", SWEEP)
        for keys in (ESC + b"x", ESC + b"[B", ESC * 2 + b"[B", ESC + b"OA",
                     ESC + b"[200~" + ESC * 2 + b"q\x03" + ESC + b"[201~j",
                     ESC * 2 + b"[200~q" + ESC + b"[201~j"):
            frame(keys, SWEEP)
        for first, rest in ((ESC + b"[", b"B"), (ESC * 2 + b"[", b"A"),
                            (ESC * 2 + b"[20", b"0~q" + ESC + b"[201~j")):
            begin(first)
            frame(rest, SWEEP)
        leave(b"q")

    # Ctrl-C, Ctrl-D, Ctrl-Z and Ctrl-\ leave as they do alone.
    for control in (b"\x03", b"\x04", b"\x1a", b"\x1c"):
        for keys in (control, ESC + control, ESC * 2 + control):
            with dashboard(repo, env) as (frame, leave, begin):
                frame(b"\r", CONTEXT)
                leave(keys)
    with dashboard(repo, slow) as (frame, leave, begin):
        stalled.touch()
        frame(b"s", CHECKING)
        leave(ESC + b"\x03")
    print("ok repeated Escape and Escape before a control key, in views and during a sweep")
