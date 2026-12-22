"""Keep escaped Unicode scalars intact in workspace JSON."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


with tempfile.TemporaryDirectory(prefix="jalonne-json-unicode-") as directory:
    root = Path(directory).resolve()
    repo = root / "worktree"
    state = root / "state"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(state),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")
    run(root, "git", "init", "-b", "main", repo)

    notes = (
        "before" + chr(0x1FFFE) + "after",
        "before" + chr(0xFFFF) + "after",
        "printable é 🙂",
    )
    for note in notes:
        paused_raw = run(repo, binary, "pause", note, "--json")
        paused = json.loads(paused_raw)
        assert paused["schema"] == 1 and paused["session"]["note"] == note
        resumed = json.loads(run(root, binary, "resume", "--json"))
        assert resumed["schema"] == 1 and resumed["session"]["note"] == note

    # Non-BMP non-printable scalars use an unambiguous plain-text escape.
    run(repo, binary, "pause", notes[0])
    plain = run(root, binary, "resume")
    assert b"\\U0001fffe" in plain and chr(0x1FFFE).encode() not in plain

    # Listing sessions never exposes saved notes, escaped or otherwise.
    recent = run(root, binary, "recent", "--json")
    assert "note" not in json.loads(recent)["sessions"][0]
    assert b"before" not in recent and chr(0x1FFFE).encode() not in recent
    print("ok workspace JSON preserves BMP, non-BMP and printable Unicode")
