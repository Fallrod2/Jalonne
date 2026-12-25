"""Read the compact dashboard on narrow terminals and in files."""
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import visible

if not __debug__:
    raise RuntimeError("Run with assertions enabled")
binary = str(Path(sys.argv[1]).resolve())
BRANCH = "feature/very-long-branch-name-for-tokenizer-rewrite"
FOLDER = "a-folder-name-longer-than-its-column-at-eighty-cells"


def run(cwd, *args, code=0):
    result = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert result.returncode == code, (args, result)
    return result.stdout.decode()


def terminal(cwd, columns, *args):
    """Return the rows shown by a terminal of this width, wrapped lines included."""
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 80, columns, 0, 0))
        with sp.Popen([binary, *args], cwd=cwd, env=env, stdin=sp.DEVNULL, stdout=slave,
                      stderr=slave) as proc:
            try:
                # Read the last line before waiting: unread output can block an exit.
                data, deadline = b"", time.monotonic() + 10
                while not re.search(rb"j receipt --offline[^\n]*\n", data):
                    left = max(0, deadline - time.monotonic())
                    assert select.select([master], [], [], left)[0], (columns, data)
                    data += os.read(master, 8192)
                assert proc.wait(timeout=10) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
        return visible(data, 80, columns)
    finally:
        os.close(master)
        os.close(slave)


def section(lines, name, end):
    start = next(i for i, line in enumerate(lines) if line.startswith("  " + name))
    stop = next(i for i, line in enumerate(lines) if i > start and line.startswith("  " + end))
    return lines[start:stop]


with tempfile.TemporaryDirectory(prefix="jalonne-compact-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color", NO_COLOR="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C.UTF-8",
               GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(home))
    for role in ("AUTHOR", "COMMITTER"):
        env.update({f"GIT_{role}_NAME": "Fixture", f"GIT_{role}_EMAIL": "a@example.invalid"})

    def repository(name, branch="main"):
        repo = home / name
        run(home, "git", "init", "-q", "-b", branch, str(repo))
        run(repo, "git", "commit", "-q", "--allow-empty", "-m", "one")
        return repo

    # Three edits of each kind, a conflict and an unfinished merge.
    repo = repository("tokenizer", BRANCH)
    for name in ("both", "edited"):
        (repo / name).write_text("0")
    run(repo, "git", "add", ".")
    run(repo, "git", "commit", "-q", "-m", "two")
    run(repo, "git", "checkout", "-q", "-b", "other")
    (repo / "both").write_text("1")
    run(repo, "git", "commit", "-qam", "theirs")
    run(repo, "git", "checkout", "-q", BRANCH)
    (repo / "both").write_text("2")
    run(repo, "git", "commit", "-qam", "ours")
    run(repo, "git", "remote", "add", "origin", str(home / "origin.git"))
    run(repo, "git", "update-ref", "refs/remotes/origin/other", "other")
    run(repo, "git", "branch", "-q", "--set-upstream-to=origin/other")
    run(repo, binary, "pause")
    clean = {width: terminal(repo, width, "--plain") for width in range(20, 40)}

    def edit(prefix, count):
        for n in range(count):
            (repo / f"{prefix}{n}").touch()

    edit("staged", 12)
    run(repo, "git", "add", ".")
    (repo / "edited").write_text("3")
    edit("new", 104)
    head = run(repo, "git", "rev-parse", "HEAD")[:9]
    for merging in (False, True):
        if merging:
            run(repo, "git", "stash", "-qu")
            run(repo, "git", "merge", "-q", "other", code=1)
            edit("new", 104)
        expected = (["1 conflict", "S1", "M1", "?104"] if merging else ["S12", "M1", "?104"])
        words = ("1 staged   1 modified" if merging else "12 staged   1 modified")
        for args in ((), ("--plain",)):
            for width in [*range(20, 48), 59, 60, 71, 72, 80, 92]:
                lines = terminal(repo, width, *args)
                now = section(lines, "NOW", "CACHED")
                text = "\n".join(now)
                assert "~~" not in text and head in text, (width, now)
                counts = [part for line in now[1:] for part in re.split(r"  +", line)]
                if width < 60 or (merging and width < 72):
                    assert [c for c in counts if c in expected] == expected, (width, now)
                else:
                    assert words in text and "104 new" in text, (width, now)
                if merging:
                    assert "unfinished" in text, (width, now)
                cached = " ".join(section(lines, "CACHED", "RECENT")).split()
                assert cached[1:] == ["1", "ahead", "1", "behind"], (width, cached)
                recent = section(lines, "RECENT", "NEXT")
                if width < 38:
                    # Whole names get their own line, or end in a mark.
                    assert now[1] == "  tokenizer" and now[2] == f"  {BRANCH[:width - 4]}~", (width, now)
                    assert "at pause" in "\n".join(recent[:3]), (width, recent)
                    assert recent[-3] == "     1   tokenizer", (width, recent)
                    assert recent[-2] == f"  {BRANCH[:width - 13]}~  clean", (width, recent)
                else:
                    assert re.search(r"NOW       tokenizer?~?  /  feature", now[0]), (width, now)

    for width, lines in clean.items():
        now = section(lines, "NOW", "CACHED")
        assert any(line.split()[-1:] == ["clean"] or "clean worktree" in line for line in now), (
            width, now)

    # A file or a pipe keeps every name whole, also in the saved rows.
    long_name = repository(FOLDER, BRANCH)
    run(long_name, binary, "pause")
    report = home / "report.txt"
    for args in ((), ("--plain",)):
        with report.open("wb") as out:
            sp.run([binary, *args], cwd=long_name, env=env, stdout=out, check=True, timeout=15)
        text = report.read_text()
        # The minute in the first line can change between the two runs.
        first, rows = text.split("\n", 1)
        head, piped = run(long_name, binary, *args).split("\n", 1)
        clock = r"  JALONNE   /   OFFLINE +\d{4}-\d\d-\d\d \d\d:\d\d"
        assert re.fullmatch(clock, first) and re.fullmatch(clock, head), (first, head)
        assert rows == piped, (rows, piped)
        assert f"  NOW       {FOLDER}  /  {BRANCH}\n" in text, text
        assert re.search(rf"^     1   {FOLDER}  {BRANCH}  clean ", text, re.M), text
        assert re.search(rf"^     2   tokenizer +{BRANCH}  clean ", text, re.M), text
        assert "~" not in text and "\x1b" not in text, text

    # At 80 columns the current name gets 31 cells. A final mark is not clipped
    # away, and a wide character is never split at the boundary.
    for name, shown in (("x" * 30 + "e\u0301", "x" * 30 + "e\u0301"),
                        ("y" * 29 + "\u754c\u754c", "y" * 29 + "~"),
                        ("z" * 30 + "\u2764\ufe0f", "z" * 30 + "~")):
        lines = terminal(repository(name), 80, "--plain")
        assert any(line.startswith(f"  NOW       {shown}  /  ") for line in lines), (name, lines)
    print("ok compact view on narrow terminals and in files, and cell clipping")
