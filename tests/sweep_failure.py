"""Keep the sweep JSON contract on a global inspection failure."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


with tempfile.TemporaryDirectory(prefix="jalonne-sweep-failure-") as directory:
    root = Path(directory).resolve()
    private = "private-marker"
    env = dict(PATH=os.environ["PATH"], HOME=str(root),
               XDG_STATE_HOME=str(root / private), LC_ALL="C", GIT_DIR="")
    state = root / private / "jarvis"
    for cause in ("git_override", "history_damaged"):
        proc = sp.run((binary, "sweep", "--json"), cwd=root, env=env,
                      stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert proc.returncode == 2, (proc.returncode, proc.stderr)
        assert json.loads(proc.stdout) == {
            "schema": 1,
            "offline": True,
            "projects": None,
            "exit_code": 2,
            "error_code": cause,
        }
        assert private.encode() not in proc.stdout + proc.stderr
        # Unreadable history comes first, with or without an override.
        if cause == "git_override":
            assert b"GIT_DIR" in proc.stderr
            state.mkdir(mode=0o700, parents=True)
            (state / "sessions.v1").write_bytes(b"corrupt")
            (state / "sessions.v1").chmod(0o600)
        else:
            assert b"private history" in proc.stderr

    del env["GIT_DIR"]
    proc = sp.run((binary, "sweep"), cwd=root, env=env,
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert proc.returncode == 2 and not proc.stdout
    assert proc.stderr == b"Cannot inspect sessions. Check private history.\n"
    print("ok sweep keeps its JSON contract on global failure")
