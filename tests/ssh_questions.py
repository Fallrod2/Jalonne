"""A live receipt gives ssh no way to ask, and leaves none of its processes behind.

The real ssh client reads the jump host settings. A stand-in replaces the second ssh
that it starts, so no address is ever contacted.
"""
import contextlib
import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

HINT = "run git ls-remote with this remote to see why, then run receipt again"
# Ask as ssh does: on the terminal, or else in a window. OLD is a client that does
# not know SSH_ASKPASS_REQUIRE. For ProxyJump, ssh starts its own argv[0] again, so
# the real client must run under a bare name to find the stand-in.
STAND_IN = r"""#!/bin/sh
if [ -n "$STALL" ]; then
    sleep 300 &
    echo "$PPID $$ $!" > "$HOME/starting"
    mv "$HOME/starting" "$HOME/pids"
    if [ "$STALL" = brief ]; then sleep 2; kill $!; exit 255; fi
    wait
fi
case " $* " in
    *" -W "*) ;;
    *) exec "$PYTHON" -c 'import os, sys; os.execv(sys.argv[1], ["ssh", *sys.argv[2:]])' \
        "$REAL_SSH" "$@" ;;
esac
echo jump >> "$HOME/started"
if (: < /dev/tty) 2>/dev/null; then
    echo terminal >> "$HOME/asked"
    read -r answer < /dev/tty
elif [ -n "$DISPLAY" ] && { [ -n "$OLD" ] || [ "$SSH_ASKPASS_REQUIRE" != never ]; }; then
    "$SSH_ASKPASS" question
fi
exit 255
"""
# A minimal shell with job control: j is its foreground job.
SHELL = """
import os, signal, sys
signal.signal(signal.SIGTTOU, signal.SIG_IGN)
report = int(sys.argv[1])
job = os.fork()
if not job:
    os.setpgid(0, 0)
    os.tcsetpgrp(0, os.getpid())
    for name in ("INT", "TERM", "HUP", "QUIT", "TSTP", "TTIN", "TTOU"):
        signal.signal(getattr(signal, "SIG" + name), signal.SIG_DFL)
    os.close(report)
    os.dup2(os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 1)
    os.execv(sys.argv[3], sys.argv[3:])
os.write(report, b"job %d\\n" % job)
while True:
    _, status = os.waitpid(job, os.WUNTRACED)
    if not os.WIFSTOPPED(status):
        code = -os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)
        os.write(report, b"exit %d\\n" % code)
        os._exit(0)
    os.tcsetpgrp(0, os.getpgrp())
    os.write(report, b"stopped\\n")
    sys.stdin.readline()
    os.tcsetpgrp(0, job)
    os.kill(-job, signal.SIGCONT)
"""


def running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie is no longer running. ps exists on every supported system.
    state = sp.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
    return bool(state.strip()) and state.strip()[0] not in "ZX"


def gone(pids, what):
    # SIGKILL is asynchronous. A survivor would sleep far beyond this wait.
    until = time.monotonic() + 5
    while any(map(running, pids)) and time.monotonic() < until:
        time.sleep(0.02)
    left = [pid for pid in pids if running(pid)]
    assert not left, ("processes outlived j", what, left)


def helpers():
    until = time.monotonic() + 10
    while not (tmp / "pids").exists():
        assert time.monotonic() < until, "ssh stand-in did not start"
        time.sleep(0.02)
    return [int(pid) for pid in (tmp / "pids").read_text().split()]


def clean():
    if (tmp / "pids").exists():
        for pid in map(int, (tmp / "pids").read_text().split()):
            if running(pid):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
    for name in ("asked", "started", "pids"):
        (tmp / name).unlink(missing_ok=True)


@contextlib.contextmanager
def terminal(environment):
    """Run j receipt as the foreground job of a new terminal."""
    clean()
    reading, writing = os.pipe()
    os.set_inheritable(writing, True)
    pid, master = pty.fork()
    if not pid:
        try:
            os.close(reading)
            os.chdir(work)
            os.execve(sys.executable, [sys.executable, "-c", SHELL, str(writing),
                                       str(tmp / "json"), binary, "receipt", "--json"],
                      dict(env, **environment))
        finally:
            os._exit(126)
    os.close(writing)
    lines = os.fdopen(reading)

    def told():
        assert select.select([lines], [], [], 15)[0], "no news from the shell"
        return lines.readline().split()

    try:
        yield master, told
    finally:
        with contextlib.suppress(OSError):
            os.close(master)
        lines.close()
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        clean()


def judge(text, what):
    report = json.loads(text)
    row = next(c for c in report["checks"] if c["id"] == "remote_commit")
    asked = (tmp / "asked").read_text() if (tmp / "asked").exists() else None
    assert asked is None, ("a question was asked", what, asked)
    assert (row["status"], row["detail"], row.get("hint"), report["exit_code"]) == (
        "UNKNOWN", "remote unavailable", HINT, 2), (what, row)
    assert (tmp / "started").read_text() == "jump\n", what


with tempfile.TemporaryDirectory(prefix="jarvis-questions-") as directory:
    tmp = Path(directory).resolve()
    work = tmp / "work"
    work.mkdir()
    real_ssh = shutil.which("ssh")
    if not real_ssh:
        print("skip SSH questions (ssh is not installed)")
        sys.exit(0)
    (tmp / "bin").mkdir()
    (tmp / "bin/ssh").write_text(STAND_IN)
    (tmp / "bin/window").write_text('#!/bin/sh\necho window >> "$HOME/asked"\nexit 1\n')
    for name in ("ssh", "window"):
        (tmp / "bin" / name).chmod(0o700)
    env = dict(PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], HOME=str(tmp),
               SHELL="/bin/sh", LC_ALL="C", TERM="xterm", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, REAL_SSH=real_ssh,
               PYTHON=sys.executable, JALONNE_GIT_TIMEOUT="5")
    for args in (["init", "-q", "-b", "main"],
                 ["-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
                  "commit", "-q", "--allow-empty", "-m", "fixture"],
                 ["remote", "add", "origin", "student@final:lab.git"]):
        sp.run(["git", *args], env=env, cwd=work, check=True, capture_output=True, timeout=10)

    config = tmp / "config"
    window = dict(DISPLAY=":9", SSH_ASKPASS=str(tmp / "bin/window"))
    routes = {"ProxyJump": "ProxyJump gate.invalid",
              "ProxyCommand": f"ProxyCommand ssh -F {shlex.quote(str(config))} "
                              "-W final.invalid:22 gate.invalid"}
    for route, line in routes.items():
        config.write_text(f"Host final\n  HostName final.invalid\n  {line}\n")
        command = {"GIT_SSH_COMMAND": f"ssh -F {shlex.quote(str(config))}"}
        for extra in ({}, window, dict(window, SSH_ASKPASS_REQUIRE="force"),
                      dict(window, OLD="1")):
            what = route, sorted(extra)
            with terminal(dict(command, **extra)) as (master, told):
                assert told()[0] == "job"
                assert told() == ["exit", "2"], what
                judge((tmp / "json").read_text(), ("terminal", what))
            clean()
            result = sp.run([binary, "receipt", "--json"], cwd=work, stdin=sp.DEVNULL,
                            env=dict(env, **command, **extra), capture_output=True,
                            start_new_session=True, timeout=30)
            assert not result.stderr
            judge(result.stdout, ("no terminal", what))
    print("ok jump hosts cannot ask on a terminal or in a window")

    # Keys reach only the foreground group, so j must pass each of these on.
    for key, code in ((b"\x03", -signal.SIGINT), (b"\x1c", -signal.SIGQUIT)):
        with terminal({"STALL": "long"}) as (master, told):
            told()
            pids = helpers()
            os.write(master, key)
            assert told() == ["exit", str(int(code))], key
            gone(pids, key)
    with terminal({"STALL": "long"}) as (master, told):
        job = int(told()[1])
        pids = helpers()
        os.close(master)
        gone([job, *pids], "hangup")
    print("ok Ctrl-C, Ctrl-backslash and a closed terminal stop Git and ssh")

    # Ctrl-Z suspends j. It then goes on, or a kill still reaches everything.
    with terminal({"STALL": "brief", "JALONNE_GIT_TIMEOUT": "10"}) as (master, told):
        told()
        pids = helpers()
        os.write(master, b"\x1a")
        assert told() == ["stopped"]
        os.write(master, b"fg\n")
        assert told() == ["exit", "2"]
        rows = json.loads((tmp / "json").read_text())["checks"]
        assert "remote unavailable" in [row["detail"] for row in rows], rows
        gone(pids, "continued")
    with terminal({"STALL": "long"}) as (master, told):
        job = int(told()[1])
        pids = helpers()
        os.write(master, b"\x1a")
        assert told() == ["stopped"]
        os.kill(job, signal.SIGTERM)
        os.write(master, b"fg\n")
        assert told() == ["exit", str(-int(signal.SIGTERM))]
        gone(pids, "killed while stopped")
    with terminal({"STALL": "long", "JALONNE_GIT_TIMEOUT": "1"}) as (master, told):
        told()
        pids = helpers()
        assert told() == ["exit", "2"]
        gone(pids, "timeout")
    print("ok a suspended, killed or stalled query leaves no process")
