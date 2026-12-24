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
            assert b"damaged or incompatible" in proc.stderr

    del env["GIT_DIR"]

    def cause(command, prefix, **extra):
        proc = sp.run((binary, command), cwd=root, env={**env, **extra},
                      stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert proc.returncode == 2 and not proc.stdout, proc
        assert proc.stderr.startswith(prefix) and private.encode() not in proc.stderr, proc
        return proc.stderr[len(prefix):]

    # Sweep gives the same fixed cause as recent.
    def same(expected, **extra):
        found = cause("sweep", b"Cannot inspect sessions. ", **extra)
        assert found == cause("recent", b"j: Cannot read private history. ", **extra)
        assert expected in found, found

    same(b"j forget --all to start over.")
    (state / "sessions.v1").chmod(0o644)
    same(b"file mode 0600 of sessions.v1 and .lock in $XDG_STATE_HOME/jarvis, ")
    same(b"No usable state location. Set HOME or XDG_STATE_HOME", HOME="", XDG_STATE_HOME="")
    print("ok sweep keeps its JSON contract on global failure")
