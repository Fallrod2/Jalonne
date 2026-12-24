"""Unfinished Git work in a receipt. Synthetic and offline."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, code=0):
    if args[0] == "git":
        args = ("git", "-c", "maintenance.auto=false", *args[1:])
    proc = sp.run(args, cwd=repo, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert code is None or proc.returncode == code, (args, proc.returncode, proc.stderr)
    return proc.stdout


def rows(command, *args, code=None):
    report = json.loads(run(binary, command, "--json", *args, code=code))
    return [(c["id"], c["status"], c["detail"]) for c in report["checks"]]


def check(status, detail, *args):
    """The row follows the other local checks, in the words of departure."""
    code = 2 if status == "UNKNOWN" else 1
    row = ("operation", status, detail)
    assert row in rows("departure")
    for extra, expected in (((), code), (("--offline",), 2)):
        found = rows("receipt", *args, *extra, code=expected)
        names = [name for name, *_ in found]
        assert names.count("operation") == 1 and row in found, found
        assert names[names.index("operation") - 1] == "untracked", names
        assert names[names.index("operation") + 1] == "submodules", names
        if not extra: # Nothing else in the report betrays the pending work.
            others = [r for r in found if r[1] not in ("PASS", "SKIPPED")]
            assert others == [row], others
    text = run(binary, "receipt", *args, code=code)
    assert f"{status:<8} {'operation':<16} {detail}\n".encode() in text, text
    print("ok", status, detail)


with tempfile.TemporaryDirectory(prefix="jarvis-receipt-operation-") as directory:
    tmp = Path(directory).resolve()
    repo = tmp / "work"
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), LC_ALL="C", GIT_EDITOR="true",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo.mkdir()
    run("git", "init", "-q", "-b", "main")
    source, makefile = repo / "a.c", repo / "Makefile"

    def commit(text):
        source.write_text(text)
        run("git", "add", ".")
        run("git", "commit", "-qm", text)

    makefile.write_text("all:\n")
    commit("one")
    run("git", "switch", "-qc", "topic")
    commit("topic")
    run("git", "switch", "-q", "main")
    commit("two")
    run("git", "clone", "-q", "--bare", ".", tmp / "origin.git")
    run("git", "remote", "add", "origin", tmp / "origin.git")
    clean = run(binary, "receipt")
    assert b"operation" not in clean and "operation" not in dict(
        (name, status) for name, status, _ in rows("receipt", code=0))

    # Resolved with the version already here, so nothing looks modified.
    makefile.write_text("unsaved edit\n")
    run("git", "merge", "--autostash", "topic", code=1)
    run("git", "checkout", "-q", "--ours", "a.c")
    run("git", "add", "a.c")
    assert not run("git", "status", "--porcelain") and not run("git", "stash", "list")
    check("WARNING", "unfinished merge, edits held in autostash")
    run("git", "merge", "--abort")
    assert makefile.read_text() == "unsaved edit\n"
    run("git", "restore", "Makefile")

    run("git", "cherry-pick", "topic", code=1)
    run("git", "checkout", "-q", "--ours", "a.c")
    run("git", "add", "a.c")
    check("WARNING", "unfinished cherry-pick, review git status")
    run("git", "cherry-pick", "--abort")

    # HEAD is detached at the published commit when the first command fails.
    run("git", "rebase", "--force-rebase", "--exec", "false", "HEAD~1", code=1)
    run("git", "reset", "-q", "--hard", "main")
    assert run("git", "rev-parse", "--abbrev-ref", "HEAD") == b"HEAD\n"
    check("WARNING", "unfinished rebase, review git status", "--branch", "main")
    run("git", "rebase", "--abort")

    # Unreadable state is missing evidence, never a finished operation.
    damaged = repo / ".git/CHERRY_PICK_HEAD"
    damaged.touch()
    check("UNKNOWN", "operation state unavailable")
    damaged.unlink()
    assert run(binary, "receipt") == clean
