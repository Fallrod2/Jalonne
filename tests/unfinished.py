"""Unfinished Git work in pause, resume and the dashboard. Synthetic and offline."""
import fcntl
import json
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

from pty_checks import FRAME, screen

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")
NONE = {"kind": "none", "autostash": False}
WORDS = (b"unfinished", b"autostash", b"operation")


def run(*args, code=0, cwd=None):
    if args[0] == "git":
        args = ("git", "-c", "maintenance.auto=false", *args[1:])
    proc = sp.run(args, cwd=cwd or repo, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert code is None or proc.returncode == code, (args, proc.returncode, proc.stderr)
    return proc.stdout


def frames(columns, keys):
    """Return the screen after start and after each key, at the smallest height."""
    master, slave = pty.openpty()
    shown = []
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 14, columns, 0, 0))
        with sp.Popen([binary, "-i"], cwd=repo, env=env, stdin=slave, stdout=slave,
                      stderr=slave) as proc:
            try:
                for key in (b"", *keys):
                    os.write(master, key)
                    data, deadline = b"", time.monotonic() + 10
                    while not FRAME.search(data):
                        left = max(0, deadline - time.monotonic())
                        assert select.select([master], [], [], left)[0], data
                        data += os.read(master, 8192)
                    shown.append(data)
                os.write(master, b"q")
                assert proc.wait(timeout=5) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(slave)
        os.close(master)
    return shown


def check(detail, operation, narrow, *, following):
    """Every command agrees with departure and no exit code changes."""
    departure = json.loads(run(binary, "departure", "--json", code=None))
    details = [c["detail"] for c in departure["checks"] if c["id"] == "operation"]
    assert details == [detail], details
    warning = f"Warning  {detail}\n".encode()
    plain = [run(binary, "pause", "--keep-note"), run(binary, "resume", "1")]
    board = run(binary, "--plain")
    reports = [json.loads(run(binary, *args, "--json")) for args in
               (("pause", "--keep-note"), ("resume", "1"), ("dashboard",))]
    assert [r["operation"] for r in reports] == [operation] * 3, reports
    assert "operation" not in reports[0]["session"], reports[0]
    assert b"operation" not in (state / "jarvis/sessions.v1").read_bytes()
    assert following in board.split(b"NEXT")[1].splitlines()[0], board
    if operation == NONE:
        assert not any(word in out for word in WORDS for out in (*plain, board)), (plain, board)
        return
    assert all(out.count(warning) == 1 for out in plain), plain
    assert f"            {detail}\n".encode() in board, board
    for columns, text in ((38, narrow), (80, detail)):
        listed, opened, _, swept = frames(columns, (b"\r", b"\r", b"s"))
        lines, cursor = screen(listed, 14, columns)
        assert "JALONNE" in lines[0] and "            " + text in lines, lines
        assert lines[cursor[0]][cursor[1]] == ">", (lines, cursor)
        lines, _ = screen(opened, 14, columns)
        # This view has three more columns, which can fit a longer form.
        shown = [line for line in lines if line.startswith("Warning  ")]
        assert lines[0].startswith("RESUME") and len(shown) == 1, lines
        assert shown[0].removeprefix("Warning  ") in (text, detail), lines
        lines, _ = screen(swept, 14, columns)
        assert "JALONNE" in lines[0] and any(
            line.startswith("  WORKTREE") and line.endswith(text) for line in lines), lines


with tempfile.TemporaryDirectory(prefix="jarvis-pending-") as directory:
    tmp = Path(directory).resolve()
    repo, state = tmp / "work", tmp / "state"
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), XDG_STATE_HOME=str(state),
               TERM="xterm-256color", LC_ALL="C", NO_COLOR="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_EDITOR="true",
               GIT_ALLOW_PROTOCOL="file", GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    run("git", "init", "-q", "-b", "main", repo, cwd=tmp)
    source, other = repo / "a.c", repo / "b.c"

    def commit(text):
        source.write_text(text)
        run("git", "add", ".")
        run("git", "commit", "-qm", text)

    other.write_text("base\n")
    commit("one")
    run("git", "switch", "-qc", "topic")
    commit("topic")
    run("git", "switch", "-q", "main")
    commit("two")
    run(binary, "pause", "Private note")
    check("none", NONE, "", following=b"read note")

    # Resolved with the version already here, so nothing looks modified.
    other.write_text("unsaved edit\n")
    run("git", "merge", "--autostash", "topic", code=1)
    run("git", "checkout", "-q", "--ours", "a.c")
    run("git", "add", "a.c")
    assert not run("git", "status", "--porcelain")
    check("unfinished merge, edits held in autostash", {"kind": "merge", "autostash": True},
          "autostash pending, merge", following=b"git status")
    run("git", "merge", "--abort")
    assert other.read_text() == "unsaved edit\n"

    run("git", "rebase", "--autostash", "--root", "--exec", "false", code=1)
    check("unfinished rebase, edits held in autostash", {"kind": "rebase", "autostash": True},
          "autostash pending, rebase", following=b"git status")
    run("git", "rebase", "--abort")
    run("git", "restore", "b.c")

    run("git", "merge", "--no-commit", "-s", "ours", "topic")
    check("unfinished merge, review git status", {"kind": "merge", "autostash": False},
          "unfinished merge", following=b"git status")
    run("git", "merge", "--abort")

    # Git refuses to leave a rebase, and a pause would save its temporary commit.
    leave = b"First    Return to the saved branch if the note belongs there.\nRecord   j pause"
    finish = b"First    Finish or abort the rebase, then run j resume again.\n"
    for start in (("topic",), ("--detach", "topic")):
        run("git", "switch", "-q", *start)
        run(binary, "pause", "Private note")
        run("git", "rebase", "main", code=1)
        out = run(binary, "resume")
        assert b"Warning  unfinished rebase, review git status\n" in out and finish in out, out
        assert out.count(b"First ") == 1 and b"Return to" not in out, out
        assert b"Record" not in out and b"j pause" not in out and b"NEW_NAME" not in out, out
        run("git", "switch", "-q", "main", code=128)
        run("git", "rebase", "--abort")
        run("git", "switch", "-q", "main")
        out = run(binary, "resume")
        assert finish not in out and b"Record   j pause --keep-note" in out, out
        assert (leave in out) == (len(start) == 1), out
    # Another operation keeps the current branch, so the usual steps stay.
    run("git", "switch", "-q", "topic")
    run(binary, "pause", "Private note")
    run("git", "switch", "-q", "main")
    run("git", "merge", "topic", code=1)
    out = run(binary, "resume")
    assert b"unfinished merge" in out and leave in out and finish not in out, out
    run("git", "merge", "--abort")
    run(binary, "pause", "Private note")

    # Unreadable state is missing evidence, never a finished operation.
    damaged = repo / ".git/CHERRY_PICK_HEAD"
    damaged.touch()
    check("operation state unavailable", None, "operation unknown", following=b"j departure")
    damaged.unlink()
    check("none", NONE, "", following=b"read note")

    outside = json.loads(run(binary, "--json", cwd=tmp))
    assert outside["current"] is None and outside["operation"] is None
    assert not any(word in run(binary, "--plain", cwd=tmp) for word in WORDS)
    repo.rename(tmp / "moved")
    gone = json.loads(run(binary, "resume", "1", "--json", code=1, cwd=tmp))
    assert gone["current"] is None and gone["operation"] is None
    print("unfinished operations")
