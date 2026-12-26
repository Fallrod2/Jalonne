"""Exercise the actual dashboard in a pseudo-terminal, using disposable state."""
import contextlib
import faulthandler
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import shlex
import signal
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import FRAME, assert_restored, screen, settings, visible

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")
# A blocked wait shows where it is before the time limit of the whole suite.
faulthandler.dump_traceback_later(600, exit=True)


def until(needle):
    data = b""
    deadline = time.monotonic() + 20
    while not (needle.search(data) if needle is FRAME else needle in data):
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            raise AssertionError((needle, data[-250:]))
        data += os.read(master, 8192)
    return data


def drain(proc, seconds):
    """Read until the process ends. An unread screen would block it on macOS."""
    data = b""
    deadline = time.monotonic() + seconds
    while proc.poll() is None and time.monotonic() < deadline:
        try:
            if select.select([master], [], [], 0.05)[0]:
                data += os.read(master, 8192)
        except OSError:
            break
    return data


def stop(proc, session=False):
    """End a process that a failed check left behind, so that the failure is shown."""
    if proc.poll() is None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL) if session else proc.kill()
        drain(proc, 5)


def styles(data, *names):
    """Apply SGR codes as a terminal does. Return the bold and color of each name.
    Reverse video counts as a color."""
    bold, color, cells = False, None, []
    for i, part in enumerate(re.split(rb"\x1b\[([0-9;]*)m", data)):
        if i % 2 == 0:
            cells.extend((char, bold, color) for char in part)
            continue
        for code in (int(code or 0) for code in part.split(b";")):
            if code == 0:
                bold, color = False, None
            elif code == 1:
                bold = True
            else:
                color = code
    text = bytes(cell[0] for cell in cells)
    found = []
    for name in names:
        start = text.rindex(name)
        style = {cell[1:] for cell in cells[start:start + len(name)]}
        assert len(style) == 1, (name, style)
        found.append(style.pop())
    return found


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
    original = settings(slave)
    # An inspection failure fits a narrow list. Quitting the view stays normal.
    resize(14, 38)
    with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave, cwd=repo,
                  env={**env, "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}) as proc:
        try:
            first = until(b"q quit")
            assert b"Git inspection failed." in first and b"j doctor" in first, first
            os.write(master, b"q")
            assert proc.wait(timeout=5) == 0
            until(b"\x1b[?1049l")
        finally:
            stop(proc)
    # Without a usable TERM, no escape sequence is sent and the message says why.
    texts = set()
    for term in (None, "", "dumb"):
        bare = {name: value for name, value in env.items() if name not in ("TERM", "NO_COLOR")}
        if term is not None:
            bare["TERM"] = term
        for streams, named in (((slave, slave), True), ((sp.DEVNULL, slave), False),
                               ((slave, sp.DEVNULL), False)):
            refused = sp.run([binary, "-i"], stdin=streams[0], stdout=streams[1], stderr=sp.PIPE,
                             cwd=repo, env=bare, timeout=15)
            assert refused.returncode == 64, (term, refused)
            assert (b"TERM" in refused.stderr and b"j --plain" in refused.stderr) == named, refused
            assert (b"needs a terminal. See" in refused.stderr) != named, refused
        sp.run([binary], stdin=slave, stdout=slave, cwd=repo, env=bare, check=True, timeout=15)
        os.write(slave, b"end of output")
        text = until(b"end of output")
        assert text.count(b"JALONNE") == 1 and b"\x1b" not in text, (term, text)
        texts.add(re.sub(rb"\d\d:\d\d", b"", text))
    assert len(texts) == 1, texts
    for leave in ("quit", "interrupt", "signal"):
        resize(24, 80)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=repo, env=env) as proc:
            try:
                first = until(b"q quit")
                assert b"note-" not in first and not re.search(rb"\x1b\[[0-9;]*m", first)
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
                    # The list highlights parser, but d inspects the current directory.
                    os.write(master, b"d")
                    departed = until(b"Enter back")
                    name = b"Current worktree: allocator\r\n"
                    assert departed.index(name) < departed.index(b"Departure check"), departed
                    assert b"parser" not in departed
                    os.write(master, b"\r")
                    until(b"j/k move")
                    os.write(master, b"r")
                    until(b">  2")
                    os.write(master, b"q")
                elif leave == "interrupt":
                    os.write(master, b"\x03")
                else:
                    proc.terminate()
                assert proc.wait(timeout=5) == 0
                until(b"\x1b[?1049l")
                assert_restored(slave, original)
            finally:
                stop(proc)

    # Redraws reuse the startup snapshot, so they must keep its time, not the clock.
    # Crossing a real minute is too slow here; the label ties the time to the data.
    late = home / ("late\033[31m" + "x" * 80)
    sp.run(["git", "init", "-q", "-b", "main", late], env=env, check=True)
    for columns, pattern in ((80, rb"as of \d{4}-\d\d-\d\d \d\d:\d\d\r\n"),
                             (38, rb"as of \d\d-\d\d \d\d:\d\d\r\n")):
        resize(24, columns)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=late, env=env) as proc:
            try:
                first = until(b"q quit\r\n")
                stamp = re.search(pattern, first)
                assert stamp and b"clean" in first, first
                (late / "added").touch()
                os.write(master, b"j")
                redrawn = until(b"q quit\r\n")
                assert stamp[0] in redrawn and b"clean" in redrawn, redrawn
                os.write(master, b"d")
                departed = until(b"q quit\r\n")
                names = [line for line in departed.split(b"\r\n") if b"worktree: " in line]
                assert len(names) == 1 and b"late?[31mx" in names[0], departed
                assert names[0].endswith(b"~") and len(names[0].split(b"\x1b[2J")[-1]) < columns
                os.write(master, b"\r")
                back = until(b"q quit\r\n")
                assert stamp[0] in back and b"clean" in back, back
                os.write(master, b"r")
                reloaded = until(b"q quit\r\n")
                assert b"clean" not in reloaded.split(b"NOW")[1].split(b"CACHED")[0], reloaded
                os.write(master, b"q")
                until(b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                (late / "added").unlink()
            finally:
                stop(proc)

    # Departure stays reachable when only the current commit is unreadable.
    sp.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
            "commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, env=env, check=True)
    head = sp.run(["git", "rev-parse", "HEAD"], cwd=repo, env=env, check=True,
                  capture_output=True, text=True).stdout.strip()
    commit = repo / ".git" / "objects" / head[:2] / head[2:]
    commit.rename(home / "lost-commit")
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
            stop(proc)
    (home / "lost-commit").rename(commit)

    resize(24, 80)
    (home / "parser" / "draft").touch()
    sp.run([binary, "pause"], cwd=home / "parser", env=env, capture_output=True, check=True)
    colored = {key: value for key, value in env.items() if key != "NO_COLOR"}
    with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                  cwd=home, env=colored) as proc:
        try:
            # Parser is selected and its bold status comes before a date.
            frame = until(FRAME)
            date = re.search(rb"\d\d-\d\d \d\d:\d\d", frame[frame.rindex(b"parser"):])[0]
            muted, bold_default = (False, 90), (True, None)
            row = frame[frame.rindex(b"parser"):frame.rindex(b"allocator")]
            assert styles(row, b"edits", date) == [bold_default, muted], row
            assert styles(frame, b">  1   parser") == [(True, 7)], frame
            assert styles(frame, b"clean") == [(False, None)], frame
            assert styles(frame, b"allocator") == [bold_default], frame
            os.write(master, b"s")
            sweep = until(FRAME).rsplit(b"\x1b[2J", 1)[-1]
            assert styles(sweep, b"allocator") == [bold_default], sweep
            assert styles(sweep, b"> 1  parser") == [(True, 7)], sweep
            assert styles(sweep, b"UNKNOWN", b"2 UNKNOWN") == [bold_default] * 2, sweep
            os.write(master, b"\x1b")
            until(FRAME)
            os.write(master, b"j")
            until(FRAME)
            os.write(master, b"\r")
            detail = until(FRAME).rsplit(b"\x1b[2J", 1)[-1]
            assert styles(detail, b"Warning  Branch or commit changed") == [bold_default], detail
            # No fixed color is readable on every background. Only secondary text
            # and the bar, which repeats the counts above it, may use one.
            for codes, text in re.findall(rb"\x1b\[([0-9;]*)m([^\x1b]*)", frame + sweep + detail):
                if codes not in (b"0", b"0;1", b"0;1;7", b"0;90"):
                    assert set(text.decode()) <= {"\u2501", "-", "!", "?"}, (codes, text)
            os.write(master, b"q")
            assert proc.wait(timeout=5) == 0
            until(b"\x1b[?1049l")
        finally:
            stop(proc)
    os.close(master)
    os.close(slave)

    # Resizing while stdout is blocked is not a write error. A closed terminal is.
    for closed in (False, True):
        master, slave = pty.openpty()
        original = settings(slave)
        resize(24, 80)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=repo, env=env) as proc:
            try:
                data = until(b"q quit")
                # Stop reading until the frames fill the PTY buffer.
                os.write(master, b"jk" * 50)
                time.sleep(0.5)
                if closed:
                    os.close(master)
                    assert proc.wait(timeout=5) == 2
                    os.close(slave)
                    continue
                for _ in range(3):
                    proc.send_signal(signal.SIGWINCH)
                    time.sleep(0.3)
                assert proc.poll() is None
                os.write(master, b"q")
                deadline = time.monotonic() + 10
                while b"\x1b[?1049l" not in data:
                    assert select.select([master], [], [], max(0, deadline - time.monotonic()))[0]
                    data += os.read(master, 8192)
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
                frames = data.split(b"\x1b[?1049l")[0].split(b"\x1b[H\x1b[2J")[1:]
                frames[-1] = frames[-1].split(b"\x1b[?2004l")[0]
                assert len(frames) > 100
                # macOS can repeat a carriage return when it resumes blocked output.
                whole = re.compile(FRAME.pattern.replace(rb"\r\n", rb"\r+\n") + rb"\Z")
                partial = [(i, f) for i, f in enumerate(frames) if not whole.search(f)]
                assert not partial, (len(frames), partial[:2])
                os.close(master)
                os.close(slave)
            finally:
                stop(proc)

    def plain(cwd):
        return sp.run([binary, "dashboard", "--plain"], cwd=cwd, env=env, check=True,
                      capture_output=True, timeout=15).stdout

    def project(name):
        repo = home / name
        sp.run(["git", "init", "-q", "-b", "main", repo], env=env, check=True)
        return repo

    # Marks follow a base. Controls, bidi overrides and unattached marks do not pass.
    for name, shown in (("cafe\u0301-nfd", "cafe\u0301-nfd"),
                        ("\u0915\u093f\u0924\u093e\u092c", "\u0915\u093f\u0924\u093e\u092c"),
                        ("\u1112\u1161\u11ab", "\u1112\u1161\u11ab"),
                        ("\u0301lead", "?lead"),
                        ("a\u202eb\u200dc\u061cd", "a?b?c?d"),
                        ("e\x1b\u0301", "e??")):
        line = next(x for x in plain(project(name)).decode().splitlines() if "NOW" in x)
        assert line.split("NOW")[1].split("  /  ")[0].strip() == shown, (name, line)
    print("ok combining marks and unsafe characters")

    def committed(path):
        sp.run(["git", "init", "-q", "-b", "main", path], env=env, check=True)
        sp.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                "commit", "-q", "--allow-empty", "-m", "base"], cwd=path, env=env, check=True)
        return path

    def departures(cwd, *changes):
        """Return the departure view as opened first and after each change, without a reload."""
        global master, slave
        master, slave = pty.openpty()
        resize(40, 80)
        frames = []
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=cwd, env=env) as proc:
            try:
                until(FRAME)
                for change in (None, *changes):
                    if change:
                        change()
                    os.write(master, b"d")
                    frames.append(visible(until(FRAME), 40, 80))
                    os.write(master, b"\r")
                    until(FRAME)
                os.write(master, b"q")
                until(b"\x1b[?1049l")
            finally:
                # Closing the terminal ends the child, even after a failed check.
                os.close(slave)
                os.close(master)
                try:
                    proc.wait(timeout=5)
                except sp.TimeoutExpired:
                    proc.kill()
                    raise
            assert proc.returncode == 0
        return frames

    # The header names the worktree that the rows describe, not the one of the list.
    moving = committed(home / "tp2")

    def replace():
        moving.rename(home / "tp2-old")
        committed(moving)
        (moving / "draft").touch()

    before, after = departures(moving, replace)
    assert before[0] == "Current worktree: tp2", before
    assert after[0] == "Current worktree: tp2-old", after
    assert any(re.match(r"PASS +untracked +0", line) for line in after), after

    outer = committed(home / "outer")
    lab = committed(outer / "lab")
    subfolder = outer / "plain"
    subfolder.mkdir()
    before, after, neither = departures(lab, lambda: (lab / ".git").rename(home / "lab-git"),
                                        lambda: (outer / ".git").rename(home / "outer-git"))
    assert before[0] == "Current worktree: lab", before
    assert after[0] == "Current worktree: outer", after
    # Without a worktree, no project is named as the inspected one.
    assert neither[0] == "Current worktree unavailable", neither
    assert any(line.startswith("UNKNOWN  repository") for line in neither), neither
    (home / "outer-git").rename(outer / ".git")
    before, after = departures(subfolder, lambda: committed(subfolder))
    assert before[0] == "Current worktree: outer", before
    assert after[0] == "Current worktree: plain", after
    print("ok departure view names the inspected worktree after a project changed")
    print("ok terminal movement, private detail, snapshot time, resize, refresh, styles and signal cleanup, blocked-output resize")


def frame(size, key=b""):
    if key:
        os.write(master, key)
    return visible(until(FRAME), *size)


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


# The inspected directory stays named on every page, not only on the first one.
CHECKED = "Current worktree: project", "Departure check"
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
    original = settings(slave)

    def browse(size, check, cwd=None):
        resize(*size)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=cwd or repo, env=env) as proc:
            try:
                frame(size)
                check(proc)
                os.write(master, b"q")
                assert proc.wait(timeout=5) == 0
                until(b"\x1b[?1049l")
                assert_restored(slave, original)
            finally:
                stop(proc)

    def staged(proc):
        shown = frame(size, b"d")
        assert "WARNING  staged           1" in shown, (size, shown)
        text, count = pages(size, shown, CHECKED + ("1 alert   0 unknown",))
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
    git("branch", "alone", git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "unpublished"))
    git("tag", "published")

    def mixed(proc):
        shown = frame(size, b"d")
        assert any(line.startswith("UNKNOWN  other_branches") for line in shown)
        assert any(line.startswith("WARNING  stash") for line in shown)
        text, _ = pages(size, shown, CHECKED + ("1 alert   1 unknown",))
        assert "Review individual branches with git branch -vv" in text
        assert "PASS tags 1 total, 0 outside cached remote branches, 0 without a commit " \
               "Uses cached remote branches only. Cannot tell if a tag was pushed." in text

    for size in SIZES:
        browse(size, mixed)

    git("update-index", "--add", "--cacheinfo", f"160000,{git('rev-parse', 'HEAD')},inner")

    def embedded(proc):
        text, _ = pages(size, frame(size, b"d"), CHECKED)
        assert "WARNING embedded_repos embedded Git repository recorded without its files " \
               "Find mode 160000 with git ls-files --stage :/" in text

    size = SIZES[0]
    browse(size, embedded)
    git("reset", "-q")

    # The advice of every row belongs to the view. Text printed while Git runs is erased.
    (repo / ".git/info/exclude").write_text("build/\n")
    (repo / "build").mkdir()

    def ignored(proc):
        os.write(master, b"d")
        data = until(FRAME)
        assert b"To include them" not in data[:data.rindex(b"\x1b[2J")], data
        text, _ = pages(size, visible(data, *size), CHECKED + ("2 alerts   1 unknown",))
        assert "files here are not in Git. Run git check-ignore -v . to see why " \
               "To include them, edit that rule. For a separate project, run git init in its " \
               "top directory. If these are only build files, check again from the project root." \
               in text, (size, text)

    for size in SIZES:
        browse(size, ignored, repo / "build")
    (repo / "build").rmdir()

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
        assert str(repo).replace(" ", "") in packed and "word001 word002" in text
        assert "Branchmain" in packed and "Nowon" + branch in packed
        assert (count > 1) == (size[0] < 40), (size, count)

    for size in SIZES:
        browse(size, detail)

    def resized(proc):
        def change(rows, columns):
            resize(rows, columns)
            proc.send_signal(signal.SIGWINCH)
            return frame((rows, columns))

        for key, fixed in ((b"\r", pinned), (b"d", CHECKED + ("1 alert   2 unknown",))):
            frame((14, 38), key)
            assert any("  MORE  7-" in line or "  MORE  8-" in line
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

    # An intact directory whose commit cannot be read is not called unavailable.
    head = repo / ".git" / "HEAD"
    intact = head.read_bytes()
    head.write_text("1" * 40 + "\n")

    def unreadable(proc):
        pages(size, frame(size, b"\r"),
              ("RESUME   project", old, "Warning  Current commit unreadable."))

    for size in SIZES[:3]:
        browse(size, unreadable)
    head.write_bytes(intact)

    # A missing worktree keeps its warning above the same note and shares resume's advice.
    old_root = repo
    repo.rename(home / "moved")
    repo = home / "moved"
    plain_missing = " ".join(sp.run([binary, "resume", "1"], cwd=home, env=env,
                                    capture_output=True, text=True).stdout.split())
    missing_cause = "Nothing exists at the saved path. The saved note is kept."
    missing_next = ("Reconnect the disk if the project is on one. If the project moved, "
                    "run j pause there with the note, then forget the old entry.")
    assert missing_cause in plain_missing and missing_next in plain_missing, plain_missing

    def missing(proc):
        text, _ = pages(size, frame(size, b"\r"),
                        ("RESUME   project", old, "Warning  Saved worktree unavailable."))
        assert missing_cause in text and missing_next in text, (size, text)
        assert "word001 word002" in text, (size, text)

    for size in SIZES[:3]:
        browse(size, missing)

    # A folder without .git also shares plain resume's cause and next step.
    old_root.mkdir()
    plain_nogit = " ".join(sp.run([binary, "resume", "1"], cwd=home, env=env,
                                  capture_output=True, text=True).stdout.split())
    nogit_cause = "The path exists, but cannot be opened as the saved repository."
    nogit_next = "Check its .git before you change anything there. This saved entry is kept."
    assert nogit_cause in plain_nogit and nogit_next in plain_nogit, plain_nogit

    def no_git(proc):
        text, _ = pages(size, frame(size, b"\r"),
                        ("RESUME   project", old, "Warning  Saved worktree unavailable."))
        assert nogit_cause in text and nogit_next in text, (size, text)
        assert "word001 word002" in text, (size, text)

    for size in SIZES[:3]:
        browse(size, no_git)
    old_root.rmdir()

    # Opened views name the right one of two equal folders. Notes that terminals
    # may draw wider than wcwidth reports must not scroll the pinned rows away.
    for name in ("one", "two"):
        repo = home / name / "tiger"
        repo.mkdir(parents=True)
        git("init", "-q", "-b", "main")
        git("commit", "-q", "--allow-empty", "-m", name)
        run(binary, "pause", "\u2764\ufe0f" * 170)
        git("commit", "-q", "--allow-empty", "-m", "later")
    repo = home / "one" / "tiger"
    (repo / "f").write_text("1")
    git("add", "f")
    # Both sides of each width where a layout changes, at the minimum height.
    WIDTHS = 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 51, 52, 59, 60, 61, 62, 63, 64, 70, 71, 92, 93, 120

    def every_width(proc):
        def follow(top, pinned):
            for columns in WIDTHS:
                resize(14, columns)
                proc.send_signal(signal.SIGWINCH)
                shown = frame((14, columns))
                assert shown[0].startswith(top), (columns, shown)
                assert all(any(line in row for row in shown) for line in pinned), (columns, shown)

        follow("  JALONNE", ("NOW       one/tiger", "at pause", "q quit"))
        # Another project is highlighted, but d inspects the current one.
        shown = frame(size, b"d")
        assert "WARNING  staged           1" in shown, shown
        follow("Current worktree: one/tiger", ("1 alert   1 unknown", "MORE", "q quit"))
        frame(size, b"\x1b")
        frame(size, b"\r")
        follow("RESUME   two/tiger", ("Saved", "Now", "Warning  Branch or commit changed", "q quit"))
        frame(size, b"\x1b")
        frame(size, b"c")
        follow("  COMMITTED PATHS / two/tiger", ("pause ", "q quit"))
        frame(size, b"\x1b")

    size = 14, WIDTHS[-1]
    browse(size, every_width)
    os.close(master)
    os.close(slave)
    print("ok paged departure and detail views at small sizes, during resize and with long notes")

# Braille displays and magnifiers can follow the hidden cursor. A finished frame
# leaves it on the selection, or on the first cell when nothing is selected.
with tempfile.TemporaryDirectory(prefix="jarvis-cursor-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home))
    master, slave = pty.openpty()
    original = settings(slave)

    def on(name, size, key=b""):
        os.write(master, key)
        lines, (row, column) = screen(until(FRAME), *size)
        assert lines[row][:column + 1] == "  >" and name in lines[row], (size, row, column, lines)
        return lines

    def corner(text, size, key=b""):
        os.write(master, key)
        lines, position = screen(until(FRAME), *size)
        assert position == (0, 0) and text in "\n".join(lines), (size, position, lines)

    def follow(cwd, check, **extra):
        resize(24, 80)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=cwd, env={**env, **extra}) as proc:
            def change(*size):
                resize(*size)
                proc.send_signal(signal.SIGWINCH)
                return size

            try:
                check((24, 80), change)
                os.write(master, b"q")
                # A terminal without an alternate screen keeps its prompt below the frame.
                assert until(b"\x1b[?1049l").endswith(b"\x1b[?2004l\x1b[?25h\x1b[999H\x1b[?1049l")
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                stop(proc)

    def empty(size, change):
        corner("No saved projects yet", size)
        corner("Use j pause in a trusted clone.", size, b"s")
        corner("No saved projects yet", size, b"\x1b")

    def moves(size, change, key=b""):
        # A page holds 11 of the 13 projects at 24 rows and a single one at 14.
        on("p12", size, key)
        for n in range(11, -1, -1):
            on(f"p{n:02}", size, b"j")
        on("p00", size, b"j")
        on("p01", size, b"\x1b[A")
        on("p02", size, b"k")
        narrow = change(14, 38)
        on("p02", narrow)
        on("p03", narrow, b"k")
        on("p02", narrow, b"j")
        # The sweep has room for its bar from 17 rows.
        for rows in (16, 17):
            on("p02", change(rows, 63))
        corner("Resize to 38 x 14.", change(10, 32))
        on("p02", change(*size))

    def views(size, change):
        moves(size, change)
        for key, text in ((b"\r", "RESUME   p02"), (b"c", "Comparison unavailable")):
            corner(text, size, key)
            corner("Resize to 38 x 14", change(10, 32))
            corner(text, change(*size))
            on("p02", size, b"\x1b")
        for n in range(3, 13):
            on(f"p{n:02}", size, b"k")
        moves(size, change, b"s")
        on("p02", size, b"\r")
        on("p02", size, b"\x1b")
        on("p02", size, b"\x1b")

    def split(size, change):
        """Send an arrow key in pieces, as a slow SSH link can."""
        on("p12", size)
        # Each frame shows that the wait for the rest of the sequence was over.
        for key in (b"\x1b", b"[", b"B", b"\x1b", b"O", b"A"):
            on("p12", size, key)
        on("p11", size, b"j")
        corner("RESUME   p11", size, b"\r")
        for key in (b"\x1b", b"[", b"B"):
            on("p11", size, key)

        # Once the prefix is complete, a missing final byte is ignored.
        for prefix in (b"\x1b[", b"\x1bO"):
            on("p11", size, prefix)
            on("p11", size, b"B")
        on("p10", size, b"\x1bOB")

    # Interrupt the wait at precise offsets without racing the PTY scheduler.
    probe = home / "terminal-wait"
    flags = ["-std=c17"]
    if sys.platform == "darwin":
        flags.append("-D_DARWIN_C_SOURCE")
    sp.run([*shlex.split(os.environ.get("CC") or "cc"), *flags,
            Path(__file__).with_name("terminal_wait.c"), "-o", probe], check=True, timeout=60)
    sp.run([probe], input=b"\x1b[B\x1bOB\x1b", check=True, timeout=5)

    follow(home, empty)
    for n in range(13):
        repo = home / f"p{n:02}"
        sp.run(["git", "init", "-q", "-b", "main", repo], env=env, check=True)
        sp.run([binary, "pause"], cwd=repo, env=env, capture_output=True, check=True)
    follow(home, views)
    follow(home, split)
    # A readable worktree adds a line above the list. Ordinary failures do not.
    follow(repo, moves)
    follow(repo, moves, GIT_TEST_ASSUME_DIFFERENT_OWNER="1")

    for replace in (False, True):
        gone = home / ("replaced" if replace else "deleted")
        sp.run(["git", "init", "-q", "-b", "main", gone], env=env, check=True)

        def missing_cwd(size, change):
            on("p12", size)
            (gone / ".git").rename(home / (gone.name + "-git"))
            gone.rmdir()
            if replace:
                gone.mkdir()
            for frame_size in (size, (14, 38)):
                if frame_size != size:
                    on("p12", change(*frame_size))
                lines = on("p12", frame_size, b"r")
                assert any("deleted" in line and "replaced" in line for line in lines), lines
                on("p11", frame_size, b"j")
                on("p12", frame_size, b"k")

        follow(gone, missing_cwd)

    # The new bare-layout message also occupies an extra row.
    lab = home / "lab"
    lab.mkdir()
    store = lab / ".bare"
    sp.run(["git", "init", "-q", "--bare", "-b", "main", store], env=env, check=True)
    (lab / ".git").write_text("gitdir: ./.bare\n")

    def bare_cwd(size, change):
        lines = on("p12", size)
        assert any("Bare repository layout" in line for line in lines), lines
        on("p11", size, b"j")
        on("p12", size, b"k")
        narrow = change(14, 38)
        lines = on("p12", narrow)
        assert any("Bare layout not opened" in line for line in lines), lines
        on("p12", narrow, b"r")
        on("p11", narrow, b"j")
        on("p12", narrow, b"k")

    follow(store, bare_cwd)
    os.close(master)
    os.close(slave)
    print("ok cursor on the selection after moving, paging and resizing the list and sweep, "
          "and arrow keys in pieces")

# In a pipeline or a key binding, j -i < /dev/tty reads the controlling terminal.
# macOS poll rejects that device although it accepts the terminal behind it.
with tempfile.TemporaryDirectory(prefix="jarvis-tty-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home))
    for name in ("parser", "allocator"):
        repo = home / name
        sp.run(["git", "init", "-q", "-b", "main", repo], env=env, check=True)
        sp.run([binary, "pause"], cwd=repo, env=env, capture_output=True, check=True)

    for closed in (False, True):
        master, slave = pty.openpty()
        size = 24, 80
        resize(*size)
        checks = Path(__file__).resolve().with_name("pty_checks.py")
        with tempfile.TemporaryFile() as errors, \
                sp.Popen([sys.executable, "-B", checks, binary, "-i"], stdin=slave, stdout=slave,
                         stderr=errors, cwd=home, env=env, start_new_session=True) as proc:
            try:
                assert any("  >  1   allocator" in line for line in frame(size))
                # Several waits must pass without a key, a redraw or an exit.
                assert drain(proc, 0.7) == b"" and proc.poll() is None
                if closed:
                    os.close(master)
                    os.close(slave)
                    proc.wait(timeout=5)
                    continue
                assert any("  >  2   parser" in line for line in frame(size, b"\x1b[B"))
                assert "RESUME   parser" in frame(size, b"\r")
                assert any("  >  2   parser" in line for line in frame(size, b"\x1b"))
                # The kernel signals the foreground job itself.
                size = 14, 38
                resize(*size)
                assert any("  >  2   parser" in line for line in frame(size))
                # Escape is already waiting when the sweep first looks for a key.
                assert "NOW       No active Git worktree" in "\n".join(frame(size, b"s\x1b"))
                assert "SWEEP" in frame(size, b"s")[0]
                os.write(master, b"q")
                assert b"\x1b[?1049l" in drain(proc, 5)
                assert proc.wait(timeout=5) == 0
            except AssertionError:
                errors.seek(0)
                sys.stderr.write(errors.read().decode(errors="replace"))
                raise
            finally:
                stop(proc, session=True)
        os.close(master)
        os.close(slave)
    print("ok /dev/tty as standard input: waiting, keys, resize, cancellation and closed terminal")

# The terminal marks a paste once the view asks for it. No pasted byte is a key,
# and none is left for the shell that runs next.
PASTE, END = b"\x1b[200~", b"\x1b[201~"
CLOSED = b"\x1b[?2004l\x1b[?25h\x1b[999H\x1b[?1049l"
with tempfile.TemporaryDirectory(prefix="jarvis-paste-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color", PS1="ready> ",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home), VIEW=binary)
    for name in ("shell", "parser", "allocator"):
        repo = home / name
        sp.run(["git", "init", "-q", "-b", "main", repo], env=env, check=True)
        sp.run([binary, "pause"], cwd=repo, env=env, capture_output=True, check=True)
    size = 24, 80
    text = b"question 1\r\x1b[Bq\x1b\n" + b"touch MARK\n"

    def quiet(proc, seconds=0.3):
        assert not select.select([master], [], [], seconds)[0], os.read(master, 8192)
        assert proc.poll() is None

    def selected(n, key):
        assert any(line.startswith(f"  >  {n}") for line in frame(size, key)), (n, key)

    def begin(start):
        """Send an unfinished sequence. Over a second later it has ended, so repeat it."""
        while True:
            sent = time.monotonic()
            os.write(master, start)
            drawn = select.select([master], [], [], 0.1)[0]
            if time.monotonic() - sent < 0.7:
                assert not drawn, os.read(master, 8192)
                return
            until(FRAME)

    def pastes(proc):
        for pieces in ([PASTE + text + END], [PASTE, text, END], [PASTE + text * 3000 + END],
                       # Neither control bytes nor a nested marker end a paste.
                       [PASTE + b"\x03\x04\x1a\x1c\x1b\x1b[201" + text + PASTE + END],
                       [b"\x1b[" + PASTE + text + END]):
            for piece in pieces:
                while piece:
                    piece = piece[os.write(master, piece):]
                quiet(proc, 0.1)
            # The first real key acts at once.
            selected(2, b"\x1b[B")
            selected(1, b"k")
        begin(b"\x1b[")
        os.write(master, b"200~" + text + b"\x1b[20")
        quiet(proc, 0.1)
        os.write(master, b"1~")
        quiet(proc, 0.1)
        # Arrows still work in pieces, and other sequences leave no stray key.
        begin(b"\x1b[")
        os.write(master, b"B")
        selected(2, b"")
        frame(size, b"\x1b[1;5A")
        selected(1, b"\x1bOA")
        for view in (b"d", b"\r", b"c", b"s"):
            opened = frame(size, view)
            os.write(master, PASTE + text + END)
            quiet(proc)
            if view == b"s":
                assert "SWEEP" in opened[0], opened
            frame(size, b"\x1b")
        # An unfinished paste neither stops nor blocks a running sweep.
        assert "SWEEP" in frame(size, b"s" + PASTE + b"q\x1b")[0]
        os.write(master, b"q" + END)
        quiet(proc)
        assert "RECENT" in "\n".join(frame(size, b"\x1b"))
        # A resize is still drawn during a paste.
        os.write(master, PASTE + b"q")
        quiet(proc)
        proc.send_signal(signal.SIGWINCH)
        frame(size)
        os.write(master, END + b"q")

    def unfinished(leave):
        def check(proc):
            os.write(master, PASTE + text)
            quiet(proc)
            if isinstance(leave, bytes):
                os.write(master, leave)
            else:
                os.write(master, text)
                proc.send_signal(leave)
        return check

    for check in (pastes, *map(unfinished, (b"\x03", b"\x1a", signal.SIGTERM, signal.SIGINT,
                                            signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP))):
        master, slave = pty.openpty()
        original = settings(slave)
        resize(*size)
        with sp.Popen([binary, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=repo, env=env) as proc:
            try:
                assert b"\x1b[?2004h" in until(FRAME)
                check(proc)
                assert until(b"\x1b[?1049l").endswith(CLOSED)
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
                # A complete line would be ready to read for the next program.
                assert not select.select([slave], [], [], 0)[0], os.read(slave, 8192)
            finally:
                stop(proc)
        os.close(master)
        os.close(slave)

    # The same from an interactive shell, which would run the pasted command.
    for paste, leave in ((PASTE + text + END, b"q"), (PASTE + text, b"\x03")):
        master, slave = pty.openpty()
        resize(*size)
        with sp.Popen(["/bin/sh", "-i"], stdin=slave, stdout=slave, stderr=slave, cwd=home,
                      env=env, start_new_session=True,
                      preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0)) as proc:
            try:
                until(b"ready> ")
                os.write(master, b'"$VIEW" -i\n')
                until(FRAME)
                os.write(master, paste)
                time.sleep(0.5)
                os.write(master, leave)
                until(b"ready> ")
                os.write(master, b"echo shell-$((40 + 2))\n")
                shown = until(b"shell-42\r\nready> ")
                assert b"uestion" not in shown and not (home / "MARK").exists(), shown
                os.write(master, b"exit\n")
                # The shell writes once more, and macOS ends it only after a read.
                drain(proc, 5)
                assert proc.poll() == 0, proc.poll()
            finally:
                stop(proc, session=True)
        os.close(master)
        os.close(slave)
    print("ok pasted text is neither a key nor a command for the shell, even without its end marker")
