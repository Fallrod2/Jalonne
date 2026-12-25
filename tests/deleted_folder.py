"""Say that the current folder is gone instead of blaming the repository."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

HINT = "current folder deleted or replaced, enter the project folder again"
SENTENCE = "The current folder was deleted or replaced. Enter the project folder again."


def removed(folder, replace, args):
    """Run j from folder after removing it, then optionally cloning at its path."""
    folder.mkdir()

    def leave():
        os.rmdir(folder)
        if replace:
            sp.run(["git", "clone", "-q", source, folder], cwd=home, env=env, check=True,
                   capture_output=True, timeout=15)

    proc = sp.run([binary, *args], cwd=folder, env=env, preexec_fn=leave, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    text = (proc.stdout + proc.stderr).decode()
    assert str(home) not in text and "Git cannot open" not in text, (args, text)
    assert "ownership" not in text, (args, text)
    assert proc.returncode == 2, (args, proc)
    if replace:
        shutil.rmtree(folder)
    return text


with tempfile.TemporaryDirectory(prefix="jalonne-deleted-") as directory:
    home = Path(directory).resolve()
    source = home / "source"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_STATE_HOME=str(home / "state"),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_CEILING_DIRECTORIES=str(home), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    for args in (("init", "-q", "-b", "main", source),
                 ("-C", source, "commit", "-q", "--allow-empty", "-m", "one")):
        sp.run(["git", *args], env=env, check=True, capture_output=True, timeout=15)
    spec = home / "rules"
    spec.write_text("jarvis-spec 1\nrequire Makefile\n")
    for replace in (False, True):
        folder = home / "private-marker"
        for args in (("departure",), ("receipt", "--offline"), ("spec", "check", spec)):
            plain = removed(folder, replace, args)
            assert HINT in plain and "Git worktree unavailable" in plain, plain
            report = json.loads(removed(folder, replace, (*args, "--json")))
            # Only departure has this advice in JSON too.
            advised = [row["hint"] for row in report["checks"] if "hint" in row]
            assert advised == ([HINT] if args == ("departure",) else []), report
            assert json.dumps(report).count(HINT) == len(advised), report
            assert any(row["status"] == "UNKNOWN" for row in report["checks"]), report
        message = SENTENCE + " Saved context is unchanged."
        assert removed(folder, replace, ("pause",)) == f"j: {message}\n"
        failed = json.loads(removed(folder, replace, ("pause", "--json")))
        assert failed == {"schema": 1, "error": message,
                          "error_code": "worktree_unavailable"}, failed
        doctor = json.loads(removed(folder, replace, ("doctor", "--json")))
        rows = [row for row in doctor["checks"] if row["id"] == "worktree"]
        assert rows == [{"id": "worktree", "status": "UNKNOWN", "detail": HINT}], rows
        board = removed(folder, replace, ("dashboard",))
        assert "The current folder was deleted or replaced." in board, board
        assert "Enter the project folder again." in board, board
        data = json.loads(removed(folder, replace, ("dashboard", "--json")))
        assert data["repository_unreadable"] is True and data["current"] is None, data
    print("ok a deleted or replaced current folder is named as the cause")
