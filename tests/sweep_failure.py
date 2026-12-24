"""Keep the sweep JSON contract when an inspection fails."""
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


# Fail only the second revision read, and edit a tracked file during it: both
# batched queries, then the first separate query that replaces them.
SHIM = r"""
import os
from pathlib import Path
import sys

args = sys.argv[1:]
state = Path(os.environ["SHIM_STATE"])
if "--symbolic-full-name" in args:
    with (state / "reads").open("a") as log:
        log.write("x")
    if len((state / "reads").read_text()) in (2, 3):
        raise SystemExit(128)
elif "symbolic-ref" in args and (state / "reads").exists() and not (state / "edited").exists():
    Path(os.environ["SHIM_EDIT"]).write_text("edited\n")
    (state / "edited").touch()
    raise SystemExit(128)
os.execv(os.environ["REAL_GIT"], ["git", *args])
"""

with tempfile.TemporaryDirectory(prefix="jalonne-sweep-reread-") as directory:
    root = Path(directory).resolve()
    repo, remote, shims = root / "work", root / "remote.git", root / "shim"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

    def run(*args, code=0, **extra):
        proc = sp.run(args, cwd=repo if repo.exists() else root, env={**env, **extra},
                      stdin=sp.DEVNULL, capture_output=True, timeout=30)
        assert proc.returncode == code, (args, code, proc)
        return proc.stdout

    def inspect(code, **extra):
        report = json.loads(run(binary, "sweep", "--json", code=code, **extra))
        assert report["exit_code"] == code, report
        row, = report["projects"]
        return row

    run("git", "init", "-b", "main", repo)
    for name in ("kept/file", "outside/file"):
        (repo / name).parent.mkdir()
        (repo / name).write_text("base\n")
    run("git", "add", ".")
    run("git", "commit", "-m", "fixture")
    run("git", "init", "--bare", "-b", "main", remote)
    run("git", "remote", "add", "origin", remote.as_uri())
    run("git", "push", "-u", "origin", "main")
    # A collapsed directory keeps the first scan from listing every index link, so
    # the comparison of the two listings cannot stand in for the failed scan.
    run("git", "sparse-checkout", "set", "--cone", "--sparse-index", "kept")
    assert b"outside/\0" in run("git", "ls-files", "--sparse", "-z")
    run(binary, "pause", "note")
    assert inspect(0)["status"] == "CLEAN"

    shims.mkdir()
    (shims / "git").write_text(f"#!{sys.executable}\n{SHIM}")
    (shims / "git").chmod(0o700)
    row = inspect(2, PATH=str(shims) + os.pathsep + env["PATH"], REAL_GIT=shutil.which("git"),
                  SHIM_STATE=str(shims), SHIM_EDIT=str(repo / "kept/file"))
    assert (shims / "edited").exists() and (repo / "kept/file").read_text() == "edited\n"
    assert row["status"] == "UNKNOWN" and row["reason"] == "changes_unknown", row
    assert [row["current"][key] for key in ("staged", "modified", "untracked")] == [-1] * 3, row
    print("ok sweep is unknown when its second revision read fails")
