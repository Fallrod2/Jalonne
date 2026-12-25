"""Every view names why changes are unknown and a command that shows the cause."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from pty_checks import browse

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

FILTER = "Git filters block the scan, run git status if you trust the filter"
CROWD = "path list over 8 MiB, run git status if you trust your Git filters"
FLAG = "index flags may hide edits, check git ls-files -v :/"
SPARSE = "files outside the sparse checkout, run git status"
SLOW = "Git scan timed out, see JALONNE_GIT_TIMEOUT"
FAILED = "Git scan failed, check git status"


def git(cwd, *args):
    return sp.run(["git", *args], env=env, cwd=cwd, check=True, capture_output=True,
                  timeout=15).stdout.decode()


def run(cwd, *args, code=0, **extra):
    proc = sp.run([binary, *args], cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    text = (proc.stdout + proc.stderr).decode()
    assert proc.returncode == code, (args, cwd, proc.returncode, text)
    assert "PRIVATE" not in text, text
    return text


def checks(cwd, command, **extra):
    report = json.loads(run(cwd, command, "--json", code=2, **extra))
    return {item["id"]: item["detail"] for item in report["checks"]}


def frames(cwd, columns, **extra):
    """The dashboard, its sweep and the saved context, as text."""
    views = browse([binary, "-i"], cwd, {**env, **extra}, 24, columns, (b"s", b"\x1b", b"\n"))
    texts = ["\n".join(lines) for lines, _ in views]
    assert "PRIVATE" not in "".join(texts), texts
    return texts[0], texts[1], texts[3]


def value(text, name):
    return next(line for line in text.splitlines() if line.strip().startswith(name)).split(name)[1].strip()


def case(detail, brief, wide, narrow, **extra):
    """wide and narrow are the suggested command and its condition, if any."""
    for cwd in (repo, repo / "nested"):
        assert checks(cwd, "departure", **extra)["modified"] == detail
        assert checks(cwd, "receipt", **extra)["worktree"] == detail
        plain = run(cwd, "--plain", **extra)
        assert value(plain, "NEXT") == wide and f"changes unknown ({brief})" in plain, plain
        text = run(cwd, "pause", "--keep-note", **extra)
        assert "changes unknown\n" in text and f"Warning  {detail}\n" in text, text
        text = run(cwd, "resume", code=2, **extra)
        assert "changes unknown\n" in text and f"Warning  {detail}\n" in text, text
        assert f"changes unknown ({detail})" in run(cwd, "sweep", code=2, **extra)
    for columns, advice in ((80, wide), (54, wide), (53, narrow), (38, narrow)):
        board, sweep, saved = frames(repo / "nested", columns, **extra)
        assert value(board, "NEXT") == advice and brief in board, (columns, board)
        assert value(sweep, "IN REPO") == advice, (columns, sweep)
        assert brief in value(sweep, "WORKTREE"), (columns, sweep)
        assert columns < 64 or brief[0].upper() + brief[1:] in sweep, (columns, sweep)
        assert " ".join(detail.split()) in " ".join(saved.split()), (columns, saved)
    # The command itself must work where the student is.
    git(repo / "nested", *wide.split("   ")[0].split()[1:])
    print("ok", brief)


with tempfile.TemporaryDirectory(prefix="jalonne-advice-") as home:
    root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C", NO_COLOR="1",
               TERM="xterm", GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo = root / "work"
    git(root, "init", "-q", "--bare", "-b", "main", "server.git")
    git(root, "init", "-q", "-b", "main", repo)
    git(repo, "remote", "add", "origin", root / "server.git")
    for name in ("top", "nested/low", "out/file"):
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text("one\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "one")
    git(repo, "push", "-qu", "origin", "main")
    run(repo, "pause", "note")

    # Even when Git hides untracked files, the suggested command must list them.
    git(repo, "config", "status.showUntrackedFiles", "no")
    new = repo / "nested/new.c"
    new.touch()
    assert not git(repo, "status", "--short")
    plain = run(repo, "--plain")
    assert "1 new" in plain, plain
    command = value(plain, "NEXT")
    assert command.startswith("git status "), plain
    assert git(repo, *command.split()[1:]) == "?? nested/new.c\n"
    for columns in (80, 38):
        board, sweep, _ = frames(repo, columns)
        assert value(board, "NEXT") == value(sweep, "IN REPO") == command, (board, sweep)
    new.unlink()
    git(repo, "config", "--unset", "status.showUntrackedFiles")

    attributes = repo / ".git/info/attributes"
    attributes.write_text("* filter=PRIVATE\n")
    git(repo, "config", "filter.PRIVATE.clean", "cat")
    trust = "git status   /   if you trust the filter"
    case(FILTER, "Git filters", trust, "git status  (if trusted)")
    for cwd in (repo, repo / "nested"):
        text = run(cwd, "doctor", code=1)
        assert "If you trust them, run git status yourself" in text, text
    git(repo, "config", "--unset", "filter.PRIVATE.clean")
    attributes.unlink()

    listing = "git ls-files -v :/"
    git(repo, "update-index", "--assume-unchanged", "top")
    (repo / "top").write_text("two\n")
    case(FLAG, "index flags", listing, listing)
    assert "h ../top" in git(repo / "nested", *listing.split()[1:])
    git(repo, "update-index", "--no-assume-unchanged", "top")

    # The edit behind this flag is counted, although git status prints nothing.
    git(repo, "update-index", "--skip-worktree", "top")
    assert not git(repo, "status", "--short")
    for columns in (80, 38):
        board, sweep, _ = frames(repo / "nested", columns)
        assert value(board, "NEXT") == listing, board
        assert value(sweep, "IN REPO") == listing, sweep
    assert "S ../top" in git(repo / "nested", *listing.split()[1:])
    git(repo, "update-index", "--no-skip-worktree", "top")
    assert value(run(repo, "--plain"), "NEXT") == "git status --short -uall"
    git(repo, "restore", "top")

    index = repo / ".git/index"
    shim = root / "shim/git"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\nfor arg; do\n    [ \"$arg\" = status ] || continue\n"
                    "    [ $MODE = slow ] && exec sleep 5\n    exit 1\ndone\n"
                    f"exec '{shutil.which('git')}' \"$@\"\n")
    shim.chmod(0o700)
    path = f"{shim.parent}{os.pathsep}{env['PATH']}"
    case(FAILED, "scan failed", "git status", "git status", PATH=path, MODE="failed")

    # A configured filter and more paths than Jalonne compares with it.
    crowd = root / "crowd/git"
    crowd.parent.mkdir()
    crowd.write_text("#!/bin/sh\ncase \" $* \" in *\" ls-files -z --cached \"*)\n"
                     "    yes PRIVATE | tr '\\n' '\\0' | head -c 9000000\n    exit ;;\nesac\n"
                     f"exec '{shutil.which('git')}' \"$@\"\n")
    crowd.chmod(0o700)
    git(repo, "config", "filter.PRIVATE.clean", "cat")
    case(CROWD, "path limit", "git status   /   if you trust filters",
         "git status  (if trusted)", PATH=f"{crowd.parent}{os.pathsep}{env['PATH']}")
    git(repo, "config", "--unset", "filter.PRIVATE.clean")

    # Files in a collapsed directory of a sparse index, beside a staged change.
    git(repo, "sparse-checkout", "set", "--cone", "--sparse-index", "nested")
    (repo / "out").mkdir(exist_ok=True)
    (repo / "out/extra").touch()
    (repo / "nested/low").write_text("staged\n")
    git(repo, "add", "nested/low")
    before = index.read_bytes()
    assert checks(repo, "departure")["modified"] == SPARSE
    # git status itself expands the index, so check the rest first.
    case(SPARSE, "sparse files", "git status", "git status")
    index.write_bytes(before)
    (repo / "out/extra").unlink()
    git(repo, "reset", "-q", "--hard")
    git(repo, "sparse-checkout", "disable")

    # Each view waits for the limit, so check the slowest cause only once.
    slow = dict(PATH=path, MODE="slow", JALONNE_GIT_TIMEOUT="1")
    nested = repo / "nested"
    assert checks(nested, "departure", **slow)["modified"] == SLOW
    assert checks(nested, "receipt", **slow)["worktree"] == SLOW
    assert f"changes unknown ({SLOW})" in run(nested, "sweep", code=2, **slow)
    assert f"Warning  {SLOW}\n" in run(nested, "resume", code=2, **slow)
    plain = run(nested, "--plain", **slow)
    assert value(plain, "NEXT") == "git status   /   see JALONNE_GIT_TIMEOUT", plain
    board, sweep, _ = frames(nested, 38, **slow)
    assert value(board, "NEXT") == value(sweep, "IN REPO") == "git status"
    assert "Git timed out" in board and value(sweep, "WORKTREE") == "unknown, Git timed out"
    print("ok Git timed out")
