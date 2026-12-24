"""Signal paths of the production binary, with a disposable Git stand-in."""
import contextlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import assert_restored

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def default_signals():
    # A nohup or background runner must not hand j ignored signals.
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP):
        signal.signal(sig, signal.SIG_DFL)


def running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        # An orphan is a zombie until something reaps it, then briefly dead (X).
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] not in "ZXx"
    except ProcessLookupError:
        return False  # Reaped while reading.
    except FileNotFoundError:
        return not Path("/proc/self/stat").exists()  # Without /proc, trust kill.


def group_is_stopped(mode):
    """Stall or overflow one Git call that has a helper in its process group."""
    record.unlink(missing_ok=True)
    with sp.Popen([binary, "receipt", "--json"], env=dict(env, HELPER=mode), cwd=project,
                  stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE,
                  preexec_fn=default_signals) as proc:
        try:
            until = time.monotonic() + 10
            while not record.exists() and proc.poll() is None and time.monotonic() < until:
                time.sleep(0.01)
            assert record.exists(), "Git stand-in did not start"
            pids = [int(pid) for pid in record.read_text().split()]
            assert len(pids) == 2
            if mode == "stall":
                assert all(map(running, pids)), pids
                proc.send_signal(signal.SIGTERM)
            out, err = proc.communicate(timeout=20)
            assert not err
            if mode == "stall":
                assert proc.returncode == -signal.SIGTERM and not out
            else:
                checks = {c["id"]: c["status"] for c in json.loads(out)["checks"]}
                assert proc.returncode == 2 and checks["worktree"] == "UNKNOWN", checks
            # SIGKILL is asynchronous. A survivor would sleep far beyond this wait.
            until = time.monotonic() + 5
            while any(map(running, pids)) and time.monotonic() < until:
                time.sleep(0.01)
            left = [pid for pid in pids if running(pid)]
            assert not left, ("processes outlived their Git command", mode, left)
        finally:
            if proc.poll() is None:
                proc.kill()
            if record.exists():
                for pid in map(int, record.read_text().split()):
                    if running(pid):
                        with contextlib.suppress(ProcessLookupError):
                            os.kill(pid, signal.SIGKILL)


def report(*args, code, killed="none"):
    """Run a command. The stand-in can die by SIGKILL after Git has replied in full."""
    mark = tmp / "killed"
    mark.unlink(missing_ok=True)
    result = sp.run([binary, *args, "--json"], env=dict(env, KILLED=killed), cwd=project,
                    stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert result.returncode == code, (args, killed, result.returncode, result.stdout[:300])
    assert mark.exists() == (killed != "none"), ("stand-in did not die", args, killed)
    return json.loads(result.stdout)


def statuses(result):
    return {c["id"]: c["status"] for c in result["checks"]}


def killed_git_is_not_success():
    # Controls: the same complete replies pass when the stand-in exits normally.
    clean = statuses(report("receipt", code=0))
    assert clean["staged"] == clean["remote_commit"] == clean["revision"] == "PASS", clean
    report("pause", code=0)
    assert report("sweep", code=0)["projects"][0]["status"] == "CLEAN"

    checks = statuses(report("receipt", code=2, killed="status"))
    assert checks["worktree"] == "UNKNOWN", checks
    assert not {"staged", "unstaged", "untracked"} & checks.keys(), checks
    checks = statuses(report("receipt", code=2, killed="ls-remote"))
    assert checks["remote_commit"] == "UNKNOWN", checks
    assert "PASS" not in (checks["revision"], checks["unpushed"]), checks
    # A receipt never runs rev-list. Sweep uses it for the cached upstream counts.
    row = report("sweep", code=2, killed="rev-list")["projects"][0]
    assert row["status"] == "UNKNOWN" and row["cached_upstream"] is None, row


def read_until(master, needle):
    data = b""
    deadline = time.monotonic() + 10
    while needle not in data:
        wait = max(0, deadline - time.monotonic())
        assert select.select([master], [], [], wait)[0], (needle, data[-300:])
        data += os.read(master, 8192)


def dashboard_leaves(sig=None, key=None):
    """An idle dashboard must exit on this signal or byte and restore the terminal."""
    master, slave = pty.openpty()
    try:
        before = termios.tcgetattr(slave)
        with sp.Popen([binary, "-i"], env=dict(env, TERM="xterm"), cwd=project,
                      stdin=slave, stdout=slave, stderr=slave,
                      preexec_fn=default_signals) as proc:
            try:
                read_until(master, b"q quit")
                assert termios.tcgetattr(slave) != before
                if sig:
                    proc.send_signal(sig)
                else:
                    os.write(master, key)
                read_until(master, b"\x1b[?1049l")
                assert proc.wait(timeout=5) == 0, (sig, key, proc.returncode)
                assert_restored(slave, before)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory(prefix="jarvis-signals-") as directory:
    tmp = Path(directory).resolve()
    seed, remote, project = tmp / "seed", tmp / "origin.git", tmp / "local"
    record = tmp / "helpers"
    git = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C", REAL_GIT=git)
    for args in (["init", "-b", "main", seed],
                 ["-C", seed, "-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
                  "commit", "--allow-empty", "-m", "fixture"],
                 ["clone", "--bare", seed, remote],
                 ["clone", remote, project]):
        sp.run([git, *args], env=env, cwd=tmp, capture_output=True, check=True, timeout=10)
    helper = tmp / "git"
    helper.write_text("""#!/bin/sh
for arg in "$@"; do
    if [ "$arg" = "$KILLED" ]; then
        "$REAL_GIT" "$@"
        : > "$HOME/killed"
        kill -KILL $$
    fi
    if [ "$arg" = status ] && [ -n "$HELPER" ]; then
        sleep 300 &
        echo "$$ $!" > "$HOME/starting"
        mv "$HOME/starting" "$HOME/helpers"
        if [ "$HELPER" = flood ]; then head -c 1048577 /dev/zero; fi
        exec sleep 300
    fi
done
exec "$REAL_GIT" "$@"
""")
    helper.chmod(0o700)
    env["PATH"] = str(tmp) + os.pathsep + env["PATH"]

    group_is_stopped("stall")
    group_is_stopped("flood")
    print("ok stalled and oversized Git commands leave no helper process")
    killed_git_is_not_success()
    print("ok Git killed by a signal is never read as success")
    for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP):
        dashboard_leaves(sig=sig)
    # Raw mode delivers Ctrl-Z and Ctrl-backslash as bytes, not as signals.
    for key in (b"\x1a", b"\x1c"):
        dashboard_leaves(key=key)
    print("ok dashboard signals and control keys restore the terminal")
