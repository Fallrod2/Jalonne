"""Keep the documented JSON codes, the source list and every command in step."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
source = Path(__file__).resolve().parents[1]
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, cwd, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout


def failure(expected, *args, code=2, **extra):
    result = json.loads(run(binary, *args, "--json", cwd=repo, code=code, **extra))
    assert result["schema"] == 1 and result["error_code"] == expected, (args, result)
    # The dashboard still describes the current worktree, including its path.
    assert "PRIVATE" not in str({**result, "current": None}), (args, result)
    return result


defined = re.findall(r'^#define CODE_\w+ "(\w+)"$', (source / "src/codes.h").read_text(), re.M)
documented = re.findall(r"^\| `(\w+)` \|", (source / "docs/specifications/codes.md").read_text(), re.M)
assert len(set(defined)) == len(defined) >= 7, defined
assert sorted(documented) == sorted(defined), set(documented) ^ set(defined)
print("ok documented codes match the source")

with tempfile.TemporaryDirectory(prefix="jalonne-codes-") as directory:
    home = Path(directory).resolve()
    repo, state = home / "PRIVATE_REPO", home / "PRIVATE_STATE" / "jarvis"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_STATE_HOME=str(state.parent),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_CEILING_DIRECTORIES=str(home), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    run("git", "init", "-q", "-b", "main", repo, cwd=home)
    readers = (("recent",), ("resume",), ("resume", "--changes"), ("sweep",), ("dashboard",))
    history = (("pause", "PRIVATE_NOTE"), *readers)

    # A successful object never carries a code, even when there is nothing to list.
    for args in (("recent",), ("sweep",), ("dashboard",), ("find",)):
        assert "error_code" not in json.loads(run(binary, *args, "--json", cwd=repo))
    for args in (("resume",), ("resume", "--changes"), ("resume", "--project", "PRIVATE")):
        failure("no_unique_project", *args, code=1)
    assert not state.exists()
    assert "error_code" not in json.loads(run(binary, "pause", "PRIVATE_NOTE", "--json", cwd=repo))
    failure("no_unique_project", "resume", "2", code=1)
    failure("worktree_unavailable", "pause", GIT_CEILING_DIRECTORIES="", PATH=str(home))

    db = state / "sessions.v1"
    valid = db.read_bytes()
    for args in history:
        db.write_bytes(valid[:-1])
        failure("history_damaged", *args)
        db.write_bytes(valid)
        db.chmod(0o644)
        failure("state_unsafe", *args)
        db.chmod(0o600)
        failure("state_location", *args, HOME="", XDG_STATE_HOME="PRIVATE_RELATIVE")
        assert db.read_bytes() == valid
    # The dashboard has no such refusal: it reads the current worktree only.
    for args in (("resume",), ("resume", "--changes"), ("sweep",)):
        failure("git_override", *args, GIT_CONFIG_COUNT="0", GIT_DIR="PRIVATE_VALUE")
    failure("git_override", "pause", GIT_DIR="PRIVATE_VALUE")
    db.write_bytes(b"")
    result = failure("history_damaged", "dashboard")
    assert result["sessions"] is None and result["history_available"] is False
    print("ok one cause gives one code in every command")
