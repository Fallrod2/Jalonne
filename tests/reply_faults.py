"""Damaged Git replies and ambiguous configuration must never read as evidence.

A shim passes every call to the real Git and alters only the selected reply."""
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

SHIM = r'''
import os
import signal
import subprocess as sp
import sys

args = sys.argv[1:]
real = os.environ["REAL_GIT"]
target = os.environ.get("FAULT")
mode = os.environ.get("FAULT_MODE")
command = next((name for name in ("status", "ls-tree", "version") if name in args), None)
if "config" in args and any("clean|process" in arg for arg in args):
    command = "filters"
elif "config" in args and args[-1].endswith("(remote|merge)$"):
    command = "branches"
elif "config" in args and args[-1] == "remote.origin.push":
    command = "push"
elif "--format" in args and args[-1] == "refs/heads/":
    command = "tips"
elif "config" in args and any("(push)?url" in arg for arg in args):
    command = "places"
elif args[-2:] == ["remote", "-v"]:
    command = "remotes"
if mode == "fail-batch" and args[-2:-1] == ["--"]:
    command = None  # Let a path queried alone succeed.
if command is None or command != target:
    os.execv(real, ["git", *args])
if mode == "signal":
    os.kill(os.getpid(), signal.SIGKILL)
if mode in ("fail", "fail-batch"):
    raise SystemExit(2)
proc = sp.run([real, *args], stdout=sp.PIPE)
reply = proc.stdout
if command in ("status", "remotes"):
    os.write(1, reply)
    raise SystemExit(1)
if command in ("branches", "push", "tips", "places"):
    os.write(1, reply[:-3] if mode == "cut" else b"")
    raise SystemExit(proc.returncode)
tab = reply.index(b"\t")
if mode == "no-nul":
    reply = reply[:-1]
elif mode == "cut-name":
    reply = reply[:-4]
elif mode == "short-oid":
    reply = reply[:tab - 1] + reply[tab:]
elif mode == "long-oid":
    reply = reply[:tab] + b"a" + reply[tab:]
elif mode == "oid-suffix":
    reply = reply[:tab] + b" " + reply[tab:]
else:
    raise SystemExit(125)
os.write(1, reply)
raise SystemExit(proc.returncode)
'''


def run(*args, code=0):
    proc = sp.run(args, cwd=repo, env=env, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def git(*args):
    return run("git", "-c", "maintenance.auto=false", *args)


def checks(*args, code=0, fault=None, mode=None):
    if fault:
        env.update(FAULT=fault, FAULT_MODE=mode)
    report = json.loads(run(binary, *args, "--json", code=code))
    env.pop("FAULT", None)
    env.pop("FAULT_MODE", None)
    assert report["exit_code"] == code, report
    return report["checks"]


def statuses(rows, name):
    found = [row["status"] for row in rows if row["id"] == name]
    assert found, (name, rows)
    return found


with tempfile.TemporaryDirectory(prefix="jarvis-faults-") as directory:
    root = Path(directory).resolve()
    repo, remote, shims = root / "work", root / "remote.git", root / "shim"
    repo.mkdir()
    shims.mkdir()
    shim = shims / "git"
    shim.write_text(f"#!{sys.executable}\n{SHIM}")
    shim.chmod(0o700)
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_EMAIL="test@example.invalid",
               XDG_STATE_HOME=str(root / "state"), REAL_GIT=shutil.which("git"))
    git("init", "-b", "main")
    (repo / "Makefile").write_text("all:\n")
    (repo / "run.sh").write_text("exit 0\n")
    (repo / "run.sh").chmod(0o755)
    git("add", ".")
    git("commit", "-m", "fixture")
    git("init", "--bare", "-b", "main", remote)
    git("remote", "add", "origin", remote)
    git("push", "-u", "origin", "main")
    env["PATH"] = str(shims) + os.pathsep + env["PATH"]
    spec = root / "reviewed.rules"
    spec.write_text("jarvis-spec 1\nrequire Makefile\nexecutable run.sh\nforbid *.o\n")

    # Controls: without a fault every row passes, including a required executable.
    rows = checks("receipt", "--require", "run.sh", "--require", "Makefile")
    assert statuses(rows, "required_file") == ["PASS", "PASS"]
    checks("spec", "check", spec)

    # A failed status is unknown evidence, even after a plausible partial reply.
    (repo / "untracked").write_text("x")
    for mode in ("fail", "partial", "signal"):
        rows = checks("receipt", code=2, fault="status", mode=mode)
        assert statuses(rows, "worktree") == ["UNKNOWN"]
        assert not {row["id"] for row in rows} & {"staged", "unstaged", "untracked"}
    (repo / "untracked").unlink()

    # A failed lookup of the required paths cannot prove that one is missing. The
    # accented path would be asked again alone, and that query would succeed.
    for paths in (("Makefile", "run.sh"), ("absent", "caf\u00e9")):
        args = [part for path in paths for part in ("--require", path)]
        rows = checks("receipt", *args, code=2, fault="ls-tree", mode="fail-batch")
        assert statuses(rows, "required_file") == ["UNKNOWN", "UNKNOWN"], (paths, rows)

    # A damaged record cannot prove that a path is present or absent.
    for mode in ("no-nul", "cut-name", "short-oid", "long-oid", "oid-suffix"):
        rows = checks("receipt", "--require", "Makefile", "--require", "absent",
                      code=2, fault="ls-tree", mode=mode)
        assert statuses(rows, "required_file") == ["UNKNOWN", "UNKNOWN"], (mode, rows)
        for command in (("spec", "check", spec), ("receipt", "--spec", spec)):
            rows = checks(*command, code=2, fault="ls-tree", mode=mode)
            for name in ("required_file", "executable_file", "forbidden_path"):
                assert statuses(rows, name) == ["UNKNOWN"], (mode, rows)

    # Several upstream refs are ambiguous, even when they agree. A tag is not a
    # branch to follow. tests/receipt.py covers settings where the last value applies.
    git("config", "--add", "branch.main.merge", "refs/heads/main")
    assert statuses(checks("receipt", code=2), "target") == ["UNKNOWN"]
    git("config", "--unset-all", "branch.main.merge")
    git("config", "branch.main.merge", "refs/tags/v1")
    assert statuses(checks("receipt", code=2), "target") == ["UNKNOWN"]
    git("config", "branch.main.merge", "refs/heads/main")
    checks("receipt")

    # A branch that tracks the target has an unpushed commit. A reply about the branch
    # settings that lost its end, or has nothing although Git found some, cannot hide it.
    git("switch", "-q", "-c", "other")
    git("branch", "-q", "--set-upstream-to=origin/main")
    git("commit", "-q", "--allow-empty", "-m", "unpushed")
    git("switch", "-q", "main")
    assert statuses(checks("receipt", code=1), "local_branch") == ["WARNING"]
    for mode in ("cut", "empty"):
        rows = checks("receipt", code=2, fault="branches", mode=mode)
        assert statuses(rows, "local_branch") == ["UNKNOWN"], (mode, rows)
    # The current branch exists, so a list of the local branches is never empty.
    rows = checks("receipt", code=2, fault="tips", mode="empty")
    assert statuses(rows, "local_branch") == ["UNKNOWN"], rows
    git("branch", "-q", "-D", "other")
    # On an unborn branch it can be, although settings of a deleted branch remain.
    git("config", "branch.gone.remote", "origin")
    git("config", "branch.gone.merge", "refs/heads/main")
    head = git("rev-parse", "HEAD").strip()
    git("symbolic-ref", "HEAD", "refs/heads/unborn")
    git("update-ref", "-d", "refs/heads/main")
    rows = checks("receipt", "--branch", "main", code=2)
    assert "local_branch" not in [row["id"] for row in rows], rows
    git("update-ref", "refs/heads/main", head)
    git("symbolic-ref", "HEAD", "refs/heads/main")
    git("config", "--remove-section", "branch.gone")

    # Departure cannot conclude from an empty reply that there is no remote.
    git("switch", "-q", "-c", "fresh")
    git("commit", "-q", "--allow-empty", "-m", "unpushed")
    checks("departure", code=2)
    for mode in ("cut", "empty"):
        rows = checks("departure", code=2, fault="places", mode=mode)
        assert [row["detail"] for row in rows if row["id"] == "current_branch"] == [
            "cannot read remotes or cached remote branches"], (mode, rows)
    git("switch", "-q", "main")
    git("branch", "-q", "-D", "fresh")

    # The same for the push refspec that sends the branch to another ref.
    git("config", "remote.origin.push", "refs/heads/main:refs/heads/submit")
    checks("receipt", code=2)
    for mode in ("cut", "empty"):
        rows = checks("receipt", code=2, fault="push", mode=mode)
        assert statuses(rows, "target") == ["UNKNOWN"], (mode, rows)
    git("config", "--unset", "remote.origin.push")

    # Doctor keeps failed and interrupted replies unknown.
    checks("doctor")
    for fault, row, modes in (("version", "git", ("signal",)),
                              ("filters", "filters", ("fail", "signal")),
                              ("remotes", "remotes", ("fail", "partial", "signal"))):
        for mode in modes:
            rows = checks("doctor", code=2, fault=fault, mode=mode)
            assert statuses(rows, row) == ["UNKNOWN"], (fault, mode, rows)
    print("ok damaged Git replies and ambiguous configuration stay unknown")
