"""Record a local copy of j -i in isolated worktrees and render its first frame."""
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
          "90": "#a7b6ce", "32": "#90e5ad", "1;33": "#ffc674"}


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
        if name == "shell":
            remote = home / "remote.git"
            run("git", "clone", "--bare", ".", remote)
            run("git", "remote", "add", "origin", remote)
            run("git", "fetch", "origin")
            run("git", "branch", "--set-upstream-to=origin/" + branch)
            run("git", "commit", "--allow-empty", "-m", "Local checkpoint")
            path.write_text("staged\n")
            run("git", "add", "fixture")
            path.write_text("modified\n")
            (cwd / "scratch").touch()
        run(J, "pause", note)
    return home / "shell"


def capture(home):
    date = "2026-01-15T10:00:00+00:00"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               TZ="UTC", LC_ALL="C", GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid")
    cwd = seed(home, env)
    master, slave = pty.openpty()
    frames = []
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", HEIGHT, WIDTH, 0, 0))
        with sp.Popen([J, "-i"], stdin=slave, stdout=slave, stderr=slave,
                      cwd=cwd, env=env) as proc:
            try:
                for at, key, end in [(0, b"", b"q quit\r\n"), (3, b"\r", b"q quit\r\n"),
                                     (6, b"\r", b"q quit\r\n"), (7, b"d", b"q quit\r\n"),
                                     (12, b"\r", b"q quit\r\n"), (14, b"q", b"\x1b[?1049l")]:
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
              (0, "allocator"), (0, "lexer"), (1, "empty redirect"), (3, "Departure check")]
    if not all(token in frames[i][2] for i, token in checks):
        raise RuntimeError("Demo scenarios did not match the recorded screens")
    return frames


def preview(frame):
    lines = frame.split("\x1b[2J")[-1].splitlines()
    height = 98 + 28 * len(lines)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" '
           f'viewBox="0 0 1000 {height}" role="img" aria-labelledby="title summary">',
           '<title id="title">Jarvis interactive workspace</title>',
           '<desc id="summary">Three synthetic projects. Shell has one commit ahead of '
           'its cached upstream and staged, modified and untracked work.</desc>',
           f'<rect width="1000" height="{height}" rx="16" fill="#101825"/>',
           '<path d="M1 59H999" stroke="#304159"/>',
           '<g font-family="ui-monospace, SFMono-Regular, Consolas, Liberation Mono, monospace" '
           'font-size="19" xml:space="preserve">',
           '<path d="M42 20l10 10-10 10m16 0h14" fill="none" stroke="#5ce4de" '
           'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
           '<text x="94" y="37" fill="#fcfdff" font-weight="bold">j -i</text>',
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
                svg.append(f'<text x="{x}" y="{y}" fill="{COLORS[style]}" '
                           f'font-weight="{weight}">{escape(word[0])}</text>')
            column += len(span)
    svg.append("</g></svg>")
    output = "\n".join(svg) + "\n"
    ElementTree.fromstring(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="jarvis-demo-") as temp:
        frames = capture(Path(temp).resolve())
    header = dict(version=2, width=WIDTH, height=HEIGHT, title="Jarvis | Three local worktrees")
    cast = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in [header, *frames])
    for name, body in [("terminal.svg", preview(frames[0][2])), ("jarvis.cast", cast)]:
        path = ROOT / "docs" / "demo" / name
        if args.check:
            if path.read_text() != body:
                raise SystemExit(f"Regenerate {name} with python3 scripts/demo.py")
        else:
            path.write_text(body)
        print("Verified" if args.check else "Recorded", name)


if __name__ == "__main__":
    main()
