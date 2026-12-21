"""Explore or record j -i using disposable synthetic worktrees."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess as sp
import tempfile
import termios
import time
from xml.etree import ElementTree
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
J = str(ROOT / "j")
WIDTH, HEIGHT = 78, 20
SGR = re.compile(r"\x1b\[([0-9;]*)m")
COLORS = {"0": "#e0e7f2", "1;36": "#5ce4de", "1": "#fcfdff",
          "90": "#a7b6ce", "32": "#90e5ad", "1;33": "#ffc674", "1;35": "#e6a3ff"}


def seed(home, env):
    for name, branch, note in [
        ("allocator", "alignment", "Check the page boundary"),
        ("lexer", "main", "Try an empty token stream"),
        ("shell", "redirects", "Cover an empty redirect before submitting"),
    ]:
        cwd = home / name
        cwd.mkdir()

        def run(*args):
            sp.run(args, cwd=cwd, env=env, check=True, timeout=15, capture_output=True)

        run("git", "init", "-b", branch)
        path = cwd / "fixture"
        path.write_text("baseline\n")
        run("git", "add", ".")
        run("git", "commit", "-m", "Start fixture")
        if name != "allocator":
            remote = home / (name + ".git")
            run("git", "clone", "--bare", ".", remote)
            run("git", "remote", "add", "origin", remote)
            run("git", "fetch", "origin")
            run("git", "branch", "--set-upstream-to=origin/" + branch)
        if name == "shell":
            run("git", "commit", "--allow-empty", "-m", "Local checkpoint")
            path.write_text("staged\n")
            run("git", "add", "fixture")
            path.write_text("modified\n")
            (cwd / "scratch").touch()
        run(J, "pause", note)
    return home / "shell"


def session(home, live):
    date = "2026-01-15T10:00:00+00:00"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               TZ="UTC", LC_ALL="C", GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid")
    cwd = seed(home, env)
    if live:
        env["TERM"] = os.environ.get("TERM", "xterm")
        if "NO_COLOR" in os.environ:
            env["NO_COLOR"] = "1"
        return sp.run([J, "-i"], cwd=cwd, env=env).returncode
    return capture(home, cwd, env)


def capture(home, cwd, env):
    master, slave = pty.openpty()
    frames = []
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", HEIGHT, WIDTH, 0, 0))
        with sp.Popen([J, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=cwd, env=env) as proc:
            try:
                for at, key, end in [(0, b"", b"q quit\r\n"), (3, b"\r", b"q quit\r\n"),
                                     (6, b"\r", b"q quit\r\n"), (7, b"d", b"q quit\r\n"),
                                     (12, b"\r", b"q quit\r\n"), (13, b"s", b"q quit\r\n"),
                                     (17, b"f", b"q quit\r\n"), (19, b"j", b"q quit\r\n"),
                                     (21, b"\r", b"q quit\r\n"), (24, b"q", b"\x1b[?1049l")]:
                    if key:
                        os.write(master, key)
                    data = bytearray()
                    deadline = time.monotonic() + 8
                    while end not in data:
                        wait = max(0, deadline - time.monotonic())
                        if not select.select([master], [], [], wait)[0] or len(data) > 65536:
                            raise RuntimeError("Unexpected terminal output or timeout")
                        data.extend(os.read(master, 8192))
                    text = data.decode().replace(str(home), "/demo")
                    # Stabilize the wall clock while keeping all Git evidence intact.
                    text = re.sub(r"(?:\d{4}-)?\d\d-\d\d \d\d:\d\d",
                                  lambda m: "2026-01-15 10:00"[-len(m[0]):], text)
                    frames.append([at, "o", text])
                if proc.wait(timeout=5):
                    raise RuntimeError("Dashboard exited with an error")
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)
    checks = [(0, "1 ahead"), (0, "1 staged"), (0, "1 modified"), (0, "1 new"),
              (0, "allocator"), (0, "lexer"), (1, "empty redirect"), (3, "Departure check"),
              (5, "1 REVIEW"), (5, "1 CLEAN"), (5, "1 UNKNOWN"),
              (6, "ALERTS ONLY"), (8, "Check the page boundary")]
    if not all(token in frames[i][2] for i, token in checks):
        raise RuntimeError("Demo scenarios did not match the recorded screens")
    if "/demo/allocator" not in frames[8][2] or "/demo/shell" not in frames[1][2]:
        raise RuntimeError("Demo path normalization failed")
    return frames


def preview(frame, sweep=False):
    lines = frame.split("\x1b[2J")[-1].splitlines()
    height = 98 + 28 * len(lines)
    command = "j -i   /   s" if sweep else "j -i"
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" '
           f'viewBox="0 0 1000 {height}" role="img" aria-labelledby="title summary">',
           '<title id="title">Jalonne interactive workspace</title>',
           '<desc id="summary">Three synthetic projects. Shell has one commit ahead of '
           'its cached upstream and staged, modified and untracked work.</desc>',
           f'<rect width="1000" height="{height}" rx="16" fill="#101825"/>',
           '<path d="M1 59H999" stroke="#304159"/>',
           '<g font-family="ui-monospace, SFMono-Regular, Consolas, Liberation Mono, monospace" '
           'font-size="19" xml:space="preserve">',
           '<path d="M42 20l10 10-10 10m16 0h14" fill="none" stroke="#5ce4de" '
           'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
           f'<text x="94" y="37" fill="#fcfdff" font-weight="bold">{command}</text>',
           '<text x="958" y="36" text-anchor="end" fill="#a7b6ce" font-size="15" '
           'letter-spacing="1.5">DEMO   /   LOCAL WORKTREES</text>']
    style = "0"
    for row, line in enumerate(lines):
        y = 96 + row * 28
        plain = SGR.sub("", line)
        if len(plain) > WIDTH or not plain.isprintable():
            raise ValueError("Unexpected control or wrapped line in dashboard")
        if plain.startswith("─"):
            svg.append(f'<path d="M42 {y-6}h912" stroke="#34475f"/>')
            continue
        if plain.lstrip().startswith(">"):
            svg.append(f'<rect x="42" y="{y-21}" width="912" height="28" rx="5" fill="#193742"/>')
        column = 0
        for i, span in enumerate(SGR.split(line)):
            if i % 2:
                style = span
                continue
            weight = "bold" if style.startswith("1") else "normal"
            for word in re.finditer(r"\S+", span):
                x = 42 + (column + word.start()) * 12
                if word[0].startswith("━"):
                    length = len(word[0]) * 12 - 3
                    svg.append(f'<rect x="{x}" y="{y-11}" width="{length}" height="6" '
                               f'rx="3" fill="{COLORS[style]}"/>')
                    continue
                svg.append(f'<text x="{x}" y="{y}" fill="{COLORS[style]}" '
                           f'font-weight="{weight}">{escape(word[0])}</text>')
            column += len(span)
    svg.append("</g></svg>")
    output = "\n".join(svg) + "\n"
    ElementTree.fromstring(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="explore the demo in your terminal")
    mode.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    if args.live and not (os.isatty(0) and os.isatty(1)):
        parser.error("--live needs an interactive terminal")
    # A long TMPDIR can truncate the on-screen project path before redaction.
    # Record in a short private directory so the full placeholder is replaced.
    root = None if args.live else "/tmp"
    with tempfile.TemporaryDirectory(prefix="jarvis-demo-", dir=root) as temp:
        frames = session(Path(temp).resolve(), args.live)
        if args.live:
            raise SystemExit(frames)
    header = dict(version=2, width=WIDTH, height=HEIGHT, title="Jalonne | Three local worktrees")
    cast = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in [header, *frames])
    for name, body in [("terminal.svg", preview(frames[0][2])),
                       ("sweep.svg", preview(frames[5][2], sweep=True)), ("jalonne.cast", cast)]:
        path = ROOT / "docs" / "demo" / name
        if args.check:
            if path.read_text() != body:
                raise SystemExit(f"Regenerate {name} with python3 scripts/demo.py")
        else:
            path.write_text(body)
        print("Verified" if args.check else "Recorded", name)


if __name__ == "__main__":
    main()
