"""Check the documented JSON of each command that cannot give a result."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
docs = Path(__file__).resolve().parents[1] / "docs"
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(*args, code, **extra):
    proc = sp.run([binary, *args], env={**env, **extra}, cwd=home, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, proc)
    return proc


def report(*args, code, **extra):
    proc = run(*args, "--json", code=code, **extra)
    return json.loads(proc.stdout), proc.stderr


def error(cause, *args, code, **extra):
    """The message is not a contract, so only its type is checked."""
    data, stderr = report(*args, code=code, **extra)
    assert set(data) == {"schema", "error", "error_code"} and data["schema"] == 1, (args, data)
    assert data["error_code"] == cause, (args, data)
    assert isinstance(data["error"], str) and data["error"] and not stderr, (args, data)


def documented(page, cause, *args, **extra):
    """The documentation shows the same object with one of its codes."""
    data, stderr = report(*args, code=2, **extra)
    assert data["error_code"] == cause and stderr, (args, data)
    data["error_code"] = {"projects.md": "index_damaged", "sweep.md": "history_damaged"}[page]
    assert json.dumps(data, separators=(",", ":")) in (docs / page).read_text(encoding="utf-8")
    return data


def checks(*args, code, key, status, **extra):
    data, stderr = report(*args, code=code, **extra)
    assert "error" not in data and data["exit_code"] == code and not stderr, (args, data)
    assert (key, status) in [(row["id"], row["status"]) for row in data["checks"]], (args, data)


with tempfile.TemporaryDirectory(prefix="jalonne-json-errors-") as directory:
    home = Path(directory).resolve()
    state = home / "state" / "jarvis"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C",
               XDG_STATE_HOME=str(state.parent), GIT_CEILING_DIRECTORIES=str(home),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file")
    rules = home / "sample.rules"
    rules.write_text("jarvis-spec 1\nrequire Makefile\n")

    # Nothing saved and no repository.
    for args in (("resume",), ("resume", "--changes"), ("resume", "--project", "absent")):
        error("no_unique_project", *args, code=1)
    error("worktree_unavailable", "pause", code=2)
    documented("projects.md", "other", "scan", home / "absent")
    checks("departure", code=2, key="repository", status="UNKNOWN")
    checks("departure", "--project", "absent", code=1, key="project", status="FAIL")
    checks("receipt", code=2, key="repository", status="UNKNOWN")
    checks("spec", "check", rules, code=2, key="commit", status="UNKNOWN")

    # Invalid arguments never print JSON.
    for args in (("--json", "--bad"), ("pause", "a", "b", "--json"), ("recent", "--json", "--bad"),
                 ("resume", "0", "--json"), ("resume", "--path", "--json"), ("forget", "1", "--json"),
                 ("scan", "--clear", "--json"), ("find", "", "--json"), ("go", "x", "--json"),
                 ("sweep", "--json", "--bad"), ("departure", "--json", "--bad"),
                 ("receipt", "--json", "--bad"), ("doctor", "--json", "--bad"),
                 ("spec", "check", home / "absent", "--json")):
        proc = run(*args, code=64)
        assert not proc.stdout and proc.stderr, (args, proc)

    # Damaged private files.
    state.mkdir(mode=0o700, parents=True)
    state.parent.chmod(0o700)
    for name in ("sessions.v1", "projects.v1"):
        (state / name).write_bytes(b"damaged")
        (state / name).chmod(0o600)
    for args in (("recent",), ("resume",), ("resume", "--changes")):
        error("history_damaged", *args, code=2)
    documented("projects.md", "index_damaged", "find")
    documented("sweep.md", "history_damaged", "sweep")
    checks("departure", "--project", "absent", code=2, key="project", status="UNKNOWN")
    checks("doctor", code=1, key="history", status="FAIL")
    board, _ = report(code=2)
    assert "error" not in board and board["sessions"] is None
    assert board["error_code"] == "history_damaged" and "state_exists" not in board
    assert board["history_available"] is False and board["repository_unreadable"] is False

    # An unreadable repository, then a refused variable and one unavailable worktree.
    (state / "sessions.v1").unlink()
    (home / ".git").write_text("gitdir: absent\n")
    board, _ = report(code=2)
    assert board["repository_unreadable"] is True and board["current"] is None
    assert "error_code" not in board and board["state_exists"] is True
    (home / ".git").unlink()
    saved = home / "saved"
    sp.run(["git", "init", "-q", "-b", "main", saved], env=env, timeout=15, check=True)
    sp.run([binary, "pause"], env=env, cwd=saved, timeout=15, check=True, capture_output=True)
    error("git_override", "resume", code=2, GIT_DIR="")
    error("git_override", "resume", "--changes", code=2, GIT_DIR="")
    error("no_commit", "resume", "--changes", code=2)
    error("git_override", "pause", code=2, GIT_DIR="")
    documented("sweep.md", "git_override", "sweep", GIT_DIR="")
    saved.rename(home / "moved")
    data, stderr = report("resume", code=1)
    assert set(data) == {"schema", "session", "current", "changed", "saved_commit", "operation",
                         "submodule_files", "submodule_no_commit",
                         "changes_reason"} and not stderr
    assert data["changes_reason"] is None
    assert data["submodule_files"] is data["submodule_no_commit"] is None
    assert data["current"] is None and data["changed"] is None
    data, stderr = report("sweep", code=2)
    assert [row["status"] for row in data["projects"]] == ["UNKNOWN"] and not stderr
print("ok documented JSON errors")
