"""Check repository text conventions without modifying files or importing code."""
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
TEXT = {".c", ".h", ".py", ".md", ".yml", ".yaml", ".sh", ".rb", ".rules", ".in"}
SPECIAL = {"LICENSE", "Makefile", "VERSION", ".gitignore", ".gitattributes"}
# Helpers and scripts with their own command. Every other tests/*.py belongs to make test.
NOT_LISTED = {f"tests/{name}.py" for name in (
    "benchmark", "compare", "distribution", "fixture_files", "memcheck", "mock", "pty_checks", "sanitizer")}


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
        for folder in ("src", "tests", "docs", "scripts", "packaging", "Formula", ".github", "examples"):
            base = ROOT / folder
            if not base.is_symlink():
                yield from base.rglob("*")


def issues(path, available):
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
    if path.suffix == ".md":
        # Inline relative links and images only. No URL fetches or file execution.
        for match in re.finditer(r"\]\(([^ )\n]+)\)", body):
            link = match.group(1).partition("#")[0]
            if not link or link.startswith(("https://", "http://", "mailto:")):
                continue
            target = Path(os.path.normpath(path.parent / link))
            if link.startswith("/") or target not in available:
                number = body.count("\n", 0, match.start()) + 1
                yield f"line {number} has a missing or nonlocal document target"
    if path.suffix == ".py":
        try:
            compile(body, str(path), "exec")
        except (ValueError, SyntaxError) as error:
            yield f"invalid Python at line {getattr(error, 'lineno', '?')}"


def forgotten_tests(available):
    """Test scripts that make test would never run."""
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8", errors="replace")
    block = re.search(r"^TEST_SCRIPTS *=((?:.*\\\n)*.*)", makefile, re.M)
    listed = set(block.group(1).partition("#")[0].split()) if block else set()
    scripts = {f"tests/{path.name}" for path in available
               if path.parent == ROOT / "tests" and path.suffix == ".py"}
    return sorted(scripts - listed - NOT_LISTED)


def main():
    failed = False
    checked = 0
    available = {path for path in candidates() if not path.is_symlink() and path.is_file()}
    for path in sorted(available):
        if path.name not in SPECIAL and path.suffix not in TEXT:
            continue
        checked += 1
        for issue in issues(path, available):
            print(f"{str(path.relative_to(ROOT))!r}: {issue}", file=sys.stderr)
            failed = True
    for name in forgotten_tests(available):
        print(f"{name!r}: not run by make test; add one line to TEST_SCRIPTS in the Makefile",
              file=sys.stderr)
        failed = True
    print(f"Checked {checked} text files")
    return int(failed or not checked)


if __name__ == "__main__":
    sys.exit(main())
