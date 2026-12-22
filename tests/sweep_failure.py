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
    proc = sp.run((binary, "sweep", "--json"), cwd=root, env=env,
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert proc.returncode == 2, (proc.returncode, proc.stderr)
    assert json.loads(proc.stdout) == {
        "schema": 1,
        "offline": True,
        "projects": None,
        "exit_code": 2,
    }
    assert private.encode() not in proc.stdout + proc.stderr
    print("ok sweep keeps its JSON contract on global failure")
