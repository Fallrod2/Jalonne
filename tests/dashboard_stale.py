"""Views opened after another process changed saved history show no replaced entry."""
import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import FRAME, assert_restored, screen, settings

if not __debug__:
    raise RuntimeError("Run with assertions enabled")
binary = str(Path(sys.argv[1]).resolve())
ENTER, ESC = b"\r", b"\x1b"
REMOVED = "Saved entry was removed."
UNREADABLE = "Saved history cannot be read."


def run(cwd, *args):
    return sp.run(args, cwd=cwd, env=env, capture_output=True, check=True, timeout=15).stdout


def project(name):
    path = home / name
    run(home, "git", "init", "-b", "main", name)
    run(path, "git", "commit", "--allow-empty", "-m", "baseline")
    run(path, binary, "pause", f"first-{name}")
    return path


def session(steps, rows=24, columns=80):
    master, slave = pty.openpty()
    original = settings(slave)
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))

    def frame(key=b""):
        if key:
            os.write(master, key)
        data, deadline = b"", time.monotonic() + 20
        while not FRAME.search(data):
            assert select.select([master], [], [], max(0, deadline - time.monotonic()))[0], data
            data += os.read(master, 8192)
        lines = screen(data, rows, columns)[0]
        return "\n".join(lines)

    try:
        with sp.Popen([binary, "-i"], cwd=home, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                steps(frame, frame())
                os.write(master, b"q")
                assert proc.wait(timeout=10) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)


def marked(text, name):
    lines = [line for line in text.splitlines() if line.lstrip().startswith(">")]
    assert len(lines) == 1 and f" {name} " in lines[0] + " ", (name, text)


def replaced(frame, first):
    marked(first, "api")
    (api / "parser.c").touch()
    run(api, "git", "add", "parser.c")
    run(api, "git", "commit", "-m", "parser")
    run(api, binary, "pause", "second-api")
    head = run(api, "git", "rev-parse", "HEAD").decode()[:10]
    detail = frame(ENTER)
    assert "second-api" in detail and "first-api" not in detail, detail
    assert f"Saved    main  {head}" in detail and "changed since" not in detail, detail
    marked(frame(ESC), "api")
    paths = frame(b"c")
    assert "No committed path changes" in paths and "parser.c" not in paths, paths
    marked(frame(ESC), "api")
    sweep = frame(b"s")
    assert "unchanged" in sweep and "->" not in sweep, sweep
    note = frame(ENTER)
    assert "second-api" in note and "first-api" not in note, note
    frame(ENTER)
    # A rescan inside the sweep reads the history again too.
    run(api, binary, "pause", "third-api")
    frame(b"r")
    note = frame(ENTER)
    assert "third-api" in note, note
    frame(ENTER)
    marked(frame(ESC), "api")


def moved(frame, first):
    marked(first, "api")
    marked(frame(b"j"), "web")
    # A new entry moves every other one down by one position.
    project("cli")
    detail = frame(ENTER)
    assert "RESUME   web" in detail and "first-web" in detail, detail
    marked(frame(ESC), "web")
    paths = frame(b"c")
    assert "COMMITTED PATHS / web" in paths, paths
    marked(frame(ESC), "web")
    sweep = frame(b"s")
    marked(sweep, "web")
    assert "> 3 " in sweep, sweep
    note = frame(ENTER)
    assert "first-web" in note and "j resume 3" in note, note
    frame(ENTER)
    marked(frame(ESC), "web")
    after = frame(b"r")
    marked(after, "web")
    assert "3 of 3" in after and ">  3" in after, after


def removed(frame, first):
    marked(frame(b"j"), "web")
    run(web, binary, "forget", "--project", "web")
    for key in (ENTER, b"c", b"s"):
        view = " ".join(frame(key).split())
        assert REMOVED in view and "r reloads" in view, (key, view)
        assert "first-web" not in view and "changed since" not in view, (key, view)
        marked(frame(ESC), "web")
    after = frame(b"r")
    assert " web " not in after, after


def cleared(frame, first):
    run(home, binary, "forget", "--all")
    for key in (ENTER, b"c", b"s"):
        view = " ".join(frame(key).split())
        assert REMOVED in view and "first-" not in view, (key, view)
        frame(ESC)


def damaged(frame, first):
    stored = state.read_bytes()
    state.write_bytes(b"damaged")
    for key in (ENTER, b"c", b"s"):
        view = " ".join(frame(key).split())
        assert UNREADABLE in view and REMOVED not in view, (key, view)
        assert "first-" not in view, (key, view)
        marked(frame(ESC), "api")
    state.write_bytes(stored)
    detail = frame(ENTER)
    assert "first-api" in detail, detail
    frame(ESC)


def rescanned(frame, first):
    assert "1 of 2" in frame(b"s")
    run(api, binary, "forget", "--project", "api")
    view = " ".join(frame(b"r").split())
    assert REMOVED in view and "first-api" not in view, view
    marked(frame(ESC), "api")


for steps, size in ((replaced, {}), (rescanned, {}), (moved, {}), (removed, dict(rows=14, columns=38)),
                    (cleared, {}), (damaged, dict(rows=14, columns=38))):
    with tempfile.TemporaryDirectory(prefix="jalonne-stale-") as directory:
        home = Path(directory).resolve()
        env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
                   XDG_STATE_HOME=str(home / "state"), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1", GIT_ALLOW_PROTOCOL="file",
                   GIT_CEILING_DIRECTORIES=str(home), GIT_AUTHOR_NAME="Sample",
                   GIT_AUTHOR_EMAIL="a@example.invalid", GIT_COMMITTER_NAME="Sample",
                   GIT_COMMITTER_EMAIL="a@example.invalid")
        state = home / "state/jarvis/sessions.v1"
        web = project("web")
        api = project("api")
        session(steps, **size)
print("ok dashboard views after history was replaced, moved, removed or damaged elsewhere")
