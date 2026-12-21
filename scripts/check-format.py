"""Check repository text conventions without modifying files or importing code."""
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
TEXT = {".c", ".h", ".py", ".md", ".yml", ".yaml", ".sh", ".rb", ".rules"}
SPECIAL = {"LICENSE", "Makefile", "VERSION", ".gitignore", ".gitattributes"}


def candidates():
    if (ROOT / ".git").exists():
        # Include new files during development. Never traverse ignored build output.
        names = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT, timeout=15)
        for raw in names.split(b"\0"):
            if raw:
                yield ROOT / os.fsdecode(raw)
    else:
        # A source archive has no index. Only visit source and documentation areas.
        yield from ROOT.iterdir()
        for folder in ("src", "tests", "docs", "scripts", "packaging", ".github", "examples"):
            base = ROOT / folder
            if not base.is_symlink():
                yield from base.rglob("*")


def issues(path):
    try:
        body = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        yield "cannot read UTF-8"
        return
    if not body.endswith("\n"):
        yield "missing final newline"
    if "\r" in body or "\0" in body or body.startswith("\ufeff"):
        yield "use plain UTF-8 with LF line endings"
    for number, line in enumerate(body.split("\n"), 1):
        if line.endswith((" ", "\t")):
            yield f"line {number} has trailing whitespace"
        if path.suffix in {".c", ".h", ".py", ".yml", ".yaml"} and "\t" in line:
            yield f"line {number} contains a tab"
        if path.name == "Makefile" and line.startswith(" \t"):
            yield f"line {number} has a space before a recipe tab"
    if path.suffix == ".py":
        try:
            compile(body, str(path), "exec")
        except (ValueError, SyntaxError) as error:
            yield f"invalid Python at line {getattr(error, 'lineno', '?')}"


def main():
    failed = False
    checked = 0
    for path in sorted(candidates()):
        if path.name not in SPECIAL and path.suffix not in TEXT:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        checked += 1
        for issue in issues(path):
            print(f"{str(path.relative_to(ROOT))!r}: {issue}", file=sys.stderr)
            failed = True
    print(f"Checked {checked} text files")
    return int(failed or not checked)


if __name__ == "__main__":
    sys.exit(main())
