"""Git process isolation checks. Only the fixture helper can launch real Git."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import assert_restored, settings

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def empty_argument_vector():
    # Python's os.execv rejects an empty list. Pass just the NULL terminator to libc.
    launcher = """
import ctypes
import os
import sys

libc = ctypes.CDLL(None, use_errno=True)
libc.execv(os.fsencode(sys.argv[1]), (ctypes.c_char_p * 1)(None))
raise OSError(ctypes.get_errno(), "execv failed")
"""
    result = sp.run([sys.executable, "-I", "-c", launcher, binary], cwd=project, env=env,
                    stdin=sp.DEVNULL, capture_output=True, timeout=10)
    # Recent Linux kernels supply an empty program name. Both paths show the dashboard.
    assert result.returncode == 0 and b"RECENT" in result.stdout, result.returncode


def interrupt(sig, close_pipe, command=("receipt", "--json")):
    marker.unlink(missing_ok=True)
    env["WAIT"] = "" if env.get("DIFF") else ("closed" if close_pipe else "open")
    # nohup and background shells may have ignored the signal we are testing.
    def configure():
        signal.signal(sig, signal.SIG_DFL)

    with sp.Popen([binary, *command], env=env, cwd=project,
                  stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE,
                  preexec_fn=configure) as proc:
        try:
            until = time.monotonic() + 5
            while not marker.exists() and proc.poll() is None and time.monotonic() < until:
                time.sleep(0.01)
            assert marker.exists(), "Git stand-in did not start"
            pid = int(marker.read_text())
            proc.send_signal(sig)
            out, err = proc.communicate(timeout=8)
            assert proc.returncode == -sig and not out and not err
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pass
            else:
                raise AssertionError("Git child outlived Jalonne")
        finally:
            if proc.poll() is None:
                proc.kill()


def ignored_interrupt():
    # In production an explicitly ignored SIGINT must stay ignored.
    marker.unlink(missing_ok=True)

    def configure():
        signal.signal(signal.SIGINT, signal.SIG_IGN)

    with sp.Popen([binary, "receipt", "--json"],
                  env=dict(env, WAIT="", BRIEF="1"), cwd=project,
                  stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE,
                  preexec_fn=configure) as proc:
        try:
            until = time.monotonic() + 5
            while not marker.exists() and proc.poll() is None and time.monotonic() < until:
                time.sleep(0.01)
            assert marker.exists() and proc.poll() is None, "Git stand-in did not start"
            proc.send_signal(signal.SIGINT)
            out, err = proc.communicate(timeout=10)
            assert proc.returncode == 0 and not err, (proc.returncode, err)
            report = json.loads(out)
            assert report["exit_code"] == 0, report
            assert any(c["id"] == "repository" and c["status"] == "PASS"
                       for c in report["checks"]), report
        finally:
            if proc.poll() is None:
                proc.kill()


def read_until(master, end, seconds=8):
    data = b""
    while end not in data:
        assert select.select([master], [], [], seconds)[0], (end, data[-300:])
        data += os.read(master, 8192)
    return data


def start_view():
    # The first Git call stalls: the message is there before it, and Ctrl-C works.
    message = b"Checking locally. Ctrl-C cancel"
    marker.unlink(missing_ok=True)
    (tmp / "stall").touch()
    master, slave = pty.openpty()
    before = settings(slave)
    options = dict(env=dict(env, WAIT="", TERM="xterm"), cwd=project,
                   stdin=slave, stdout=slave, stderr=slave)
    try:
        # This first view is also interrupted by an explicit SIGINT.
        def configure():
            signal.signal(signal.SIGINT, signal.SIG_DFL)

        with sp.Popen([binary, "-i"], **options, preexec_fn=configure) as proc:
            try:
                assert read_until(master, message) == message
                until = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < until:
                    time.sleep(0.01)
                assert marker.exists()
                proc.send_signal(signal.SIGINT)
                assert proc.wait(timeout=8) == -signal.SIGINT
                try:
                    os.kill(int(marker.read_text()), 0)
                except ProcessLookupError:
                    pass
                else:
                    raise AssertionError("Git child outlived Jalonne")
                assert not select.select([master], [], [], 0.1)[0]
                assert_restored(slave, before)
            finally:
                if proc.poll() is None:
                    proc.kill()
        (tmp / "stall").unlink()
        with sp.Popen([binary, "-i"], **options) as proc:
            try:
                first = read_until(master, b"q quit")
                cleared = b"\r" + b" " * len(message) + b"\r"
                assert first.startswith(message + cleared + b"\x1b[?1049h"), first[:99]
                os.write(master, b"q")
                read_until(master, b"\x1b[?1049l")
                assert proc.wait(timeout=8) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
        for args in ((), ("--plain",), ("--json",)):
            with sp.Popen([binary, *args], **options) as proc:
                try:
                    data = read_until(master, b"}\r\n" if args == ("--json",) else b"RECENT")
                    while select.select([master], [], [], 0.3)[0]:
                        data += os.read(master, 8192)
                    assert proc.wait(timeout=8) == 0 and b"Checking" not in data, data
                finally:
                    if proc.poll() is None:
                        proc.kill()
    finally:
        (tmp / "stall").unlink(missing_ok=True)
        os.close(master)
        os.close(slave)


def cancel_view(key, stall, cancel, resize=False):
    # Stall one Git call of a dashboard action, then cancel from the keyboard.
    # "status" lets earlier calls finish, so partial results already exist.
    marker.unlink(missing_ok=True)
    (tmp / "stall").unlink(missing_ok=True)
    master, slave = pty.openpty()
    before = settings(slave)

    def frame(end=b"q quit"):
        data = b""
        while end not in data:
            assert select.select([master], [], [], 8)[0], (key, stall, cancel, data[-300:])
            data += os.read(master, 8192)
        return data.rsplit(b"\x1b[2J", 1)[-1]

    try:
        with sp.Popen([binary, "-i"], env=dict(env, WAIT="", TERM="xterm"),
                      cwd=project, stdin=slave, stdout=slave, stderr=slave) as proc:
            try:
                first = frame()
                assert b"RECENT" in first
                (tmp / ("stall-" + stall)).touch()
                os.write(master, key)
                until = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < until:
                    time.sleep(0.01)
                assert marker.exists(), (key, stall)
                pid = int(marker.read_text())
                # Git is still running, so the message was not held back.
                waiting = read_until(master, b"  Checking locally. Esc cancel\r\n")
                if resize:
                    # The wait continues, then the list uses the new size.
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 14, 38, 0, 0))
                    proc.send_signal(signal.SIGWINCH)
                    while select.select([master], [], [], 0.3)[0]:
                        waiting += os.read(master, 8192)
                    assert waiting.endswith(b"Checking locally. Esc cancel\r\n"), waiting
                    os.kill(pid, 0)
                os.write(master, cancel)
                if cancel == b"\x1b":
                    again = frame()
                    assert b"UNKNOWN" not in again and b"PASS" not in again, again
                    assert (b" / OFFLINE as of" in again) == resize, again
                    assert b"RECENT" in again and b"Enter back" not in again, again
                    assert b"No active Git" not in again, again
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        pass
                    else:
                        raise AssertionError("Cancelled action left a Git child alive")
                    # The same action still works after a cancellation.
                    (tmp / ("stall-" + stall)).unlink()
                    os.write(master, key)
                    if key == b"r":
                        assert b"RECENT" in frame()
                    else:
                        assert b"UNKNOWN  repository" not in frame(b"Enter back")
                    os.write(master, b"q")
                tail = frame(b"\x1b[?1049l")
                assert b"Enter back" not in tail or cancel == b"\x1b", tail
                assert proc.wait(timeout=8) == 0
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    pass
                else:
                    raise AssertionError("Git child outlived Jalonne")
                assert_restored(slave, before)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        (tmp / ("stall-" + stall)).unlink(missing_ok=True)
        os.close(master)
        os.close(slave)


def interrupt_dashboard(sweep=False):
    # Interrupt the refresh while a Git child owns a separate process group.
    # The dashboard's previous SIGTERM handler must run after cleanup.
    marker.unlink(missing_ok=True)
    (tmp / "stall").unlink(missing_ok=True)
    master, slave = pty.openpty()
    before = settings(slave)
    try:
        with sp.Popen([binary, "-i"], env=dict(env, WAIT="", TERM="xterm"),
                      cwd=project, stdin=slave, stdout=slave, stderr=slave) as proc:
            try:
                data = b""
                while b"q quit" not in data:
                    assert select.select([master], [], [], 5)[0], "no dashboard"
                    data += os.read(master, 8192)
                (tmp / "stall").touch()
                os.write(master, b"s" if sweep else b"r")
                until = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < until:
                    time.sleep(0.01)
                assert marker.exists()
                if sweep:
                    pid = int(marker.read_text())
                    os.write(master, b"\x1b")
                    data = b""
                    while b"q quit" not in data:
                        assert select.select([master], [], [], 8)[0], "sweep failed to cancel"
                        data += os.read(master, 8192)
                    assert b"RECENT" in data and b"ALL PROJECTS" not in data
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        pass
                    else:
                        raise AssertionError("Cancelled sweep left a Git child alive")
                    (tmp / "stall").unlink()
                    os.write(master, b"s")
                    data = b""
                    while b"q quit" not in data:
                        assert select.select([master], [], [], 8)[0]
                        data += os.read(master, 8192)
                    assert b"ALL PROJECTS" in data
                    os.write(master, b"q")
                else:
                    # The partial reload must not be drawn while closing. An
                    # unread screen would also block the exit on macOS.
                    read_until(master, b"Checking locally. Esc cancel\r\n")
                    proc.terminate()
                    data = b""
                    while b"\x1b[?1049l" not in data:
                        assert select.select([master], [], [], 8)[0], "no exit after SIGTERM"
                        data += os.read(master, 8192)
                    assert b"\x1b[2J" not in data and b"RECENT" not in data, data
                assert proc.wait(timeout=8) == 0
                assert_restored(slave, before)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory(prefix="jarvis-process-") as directory:
    tmp = Path(directory).resolve()
    project, remote, marker = tmp / "local", tmp / "origin.git", tmp / "ready"
    git = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C", REAL_GIT=git,
               GIT_ASKPASS="inherited-askpass")
    for args in (["init", "-b", "main", project],
                 ["-C", project, "-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
                  "commit", "--allow-empty", "-m", "fixture"],
                 ["clone", "--bare", project, remote],
                 ["-C", project, "remote", "add", "origin", remote]):
        sp.run([git, *args], env=env, cwd=tmp, capture_output=True, check=True, timeout=10)
    helper = tmp / "git"
    helper.write_text("""#!/bin/sh
interactive=
for arg in "$@"; do
    if [ -e "$HOME/stall-$arg" ]; then WAIT=open; fi
    if [ "$arg" = credential.interactive=false ]; then interactive=false; fi
    if [ "$arg" = status ] && [ "$DIFF" = flood ]; then
        echo "$$" > "$HOME/starting"
        mv "$HOME/starting" "$HOME/ready"
        exec yes '?? x'
    fi
    if [ "$arg" = version ] && [ -n "$BRIEF" ]; then
        : > "$HOME/ready"
        sleep 1
    fi
    if [ "$arg" = status ] && [ -n "$SLOW_STATUS" ]; then
        echo status >> "$HOME/status_calls"
        if [ "$SLOW_STATUS" = move ]; then
            "$REAL_GIT" -C "$HOME/local" -c user.name=Fixture -c user.email=a@example.invalid \\
                commit -q --allow-empty -m moved
        fi
        exec sleep 8
    fi
    if [ "$arg" = diff-tree ]; then
        case "$DIFF" in
            stall) WAIT=open ;;
            cut) printf 'A\\000partial\\000M\\000truncated'; exit 1 ;;
            bad) printf 'X\\000partial\\000'; exit 1 ;;
            empty) exit 1 ;;
            huge) dd if=/dev/zero bs=1024 count=1025 2>/dev/null; exit 1 ;;
            moved) touch "$HOME/moved"; printf 'M\\000partial\\000'; exit 1 ;;
        esac
    fi
    if [ "$arg" = 'HEAD^{commit}' ] && [ -f "$HOME/moved" ]; then
        echo aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
        exit 0
    fi
done
if [ -n "$WAIT" ] || [ -e "$HOME/stall" ]; then
    if [ "$WAIT" = closed ]; then exec 1>&-; fi
    echo "$$" > "$HOME/starting"
    mv "$HOME/starting" "$HOME/ready"
    exec sleep 8
fi
expected=
for arg in "$@"; do
    if [ "$arg" = ls-remote ]; then expected=file; fi
done
[ "$GIT_ALLOW_PROTOCOL" = "$expected" ] || exit 125
[ "$GIT_TERMINAL_PROMPT" = 0 ] || exit 125
[ "$GIT_ASKPASS" = /bin/false ] || exit 125
[ "$interactive" = false ] || exit 125
if read -r line; then exit 125; fi
echo diagnostic-marker >&2
for arg in "$@"; do
    if [ "$arg" = ls-files ] && [ "$NOISE" = flags ]; then
        echo 'warning: diagnostic-marker' >&2
    fi
    if [ "$arg" = status ]; then
        case "$NOISE" in
            flood) dd if=/dev/zero bs=1024 count=300 2>/dev/null | tr '\\000' '\\n' >&2 ;;
            late) exec 1>&-; dd if=/dev/zero bs=1024 count=300 2>/dev/null | tr '\\000' '\\n' >&2
                printf 'warning: diagnostic-marker' >&2; exit 0 ;;
            split) printf 'war' >&2; sleep 0.1; printf 'ning: diagnostic-marker\\n' >&2 ;;
            error) echo 'error: diagnostic-marker' >&2 ;;
            path) echo 'diagnostic-marker: Permission denied' >&2 ;;
            long) dd if=/dev/zero bs=1024 count=9 2>/dev/null | tr '\\000' x >&2 ;;
        esac
    fi
done
exec "$REAL_GIT" "$@"
""")
    helper.chmod(0o700)
    env["PATH"] = str(tmp) + os.pathsep + env["PATH"]
    empty_argument_vector()
    for closed in [(), (0,), (2,), (0, 2)]:
        def configure():
            for fd in closed:
                os.close(fd)
            signal.signal(signal.SIGCHLD, signal.SIG_IGN)

        result = sp.run([binary, "receipt", "--json"], env=env, cwd=project,
                        preexec_fn=configure, capture_output=True, input=b"unread\n", timeout=10)
        assert not result.stderr and b"diagnostic-marker" not in result.stdout
        assert result.returncode == 0 and json.loads(result.stdout)["exit_code"] == 0
    # Local stderr is drained and classified without being relayed or blocking Git.
    for noise, code in (("flood", 0), ("late", 2), ("split", 2), ("path", 2), ("long", 2),
                        ("error", 2), ("flags", 2)):
        result = sp.run([binary, "receipt", "--json"], env=dict(env, NOISE=noise), cwd=project,
                        capture_output=True, timeout=10)
        assert result.returncode == code, noise
        assert not result.stderr and b"diagnostic-marker" not in result.stdout
    interrupt(signal.SIGTERM, False)
    interrupt(signal.SIGINT, True)
    interrupt(signal.SIGHUP, False)
    ignored_interrupt()
    env["WAIT"] = ""
    sp.run([binary, "pause"], env=env, cwd=project, check=True, capture_output=True, timeout=10)
    compare = ("resume", "--changes", "--json")
    result = sp.run([binary, *compare], env=env, cwd=tmp, capture_output=True, timeout=10)
    assert result.returncode == 0 and json.loads(result.stdout)["changes"] == []
    for mode in ("cut", "bad", "empty", "huge", "moved"):
        result = sp.run([binary, *compare], env=dict(env, DIFF=mode), cwd=tmp,
                        capture_output=True, timeout=10)
        assert result.returncode == 2 and b"partial" not in result.stdout
        failed = json.loads(result.stdout)
        assert set(failed) == {"schema", "error", "error_code"}
        assert failed["error_code"] == ("changed_during_inspection" if mode == "moved" else
                                        "query_failed"), (mode, failed)
    (tmp / "moved").unlink()
    env["DIFF"] = "stall"
    interrupt(signal.SIGINT, False, compare)
    env["DIFF"] = "flood"
    interrupt(signal.SIGTERM, False)
    del env["DIFF"]
    env["WAIT"] = ""
    start_view()
    interrupt_dashboard(sweep=True)
    interrupt_dashboard()
    # d (departure), Enter (saved detail) and r (reload).
    for key in (b"d", b"\r", b"r"):
        for cancel in (b"\x1b", b"q", b"\x03"):
            cancel_view(key, "status", cancel)
    # Stop at the last check, when nearly every departure row already exists.
    cancel_view(b"d", "worktree", b"\x1b", resize=True)

    def limited(limit, *args, **extra):
        return sp.run([binary, *args], env=dict(env, JALONNE_GIT_TIMEOUT=limit, **extra),
                      cwd=project, capture_output=True, timeout=10)

    for value in ("0", "601", "-1", "+5", " 5", "5s", "1.5", "ten", "9" * 30):
        for command in (("receipt", "--json"), ("departure",), ("--json",),
                        ("pause", "--", "--help")):
            result = limited(value, *command)
            assert result.returncode == 64 and not result.stdout, (value, command)
            assert b"JALONNE_GIT_TIMEOUT" in result.stderr
    for command in (("--version",), ("help",), ("receipt", "--help"), ("receipt", "-h"),
                    ("init", "bash"), ("completion", "bash")):
        assert limited("ten", *command).returncode == 0, command
    for value in ("", "10", "600"):
        assert limited(value, "receipt", "--json").returncode == 0, value
    start = time.monotonic()
    assert limited("1", "receipt", "--json", WAIT="open").returncode == 2
    assert 0.9 <= time.monotonic() - start < 6, "Stalled Git outlived a one-second limit"
    # A status that timed out runs once, while a moved HEAD is still reported.
    for mode, moved in (("stall", None), ("move", "UNKNOWN")):
        (tmp / "status_calls").unlink(missing_ok=True)
        result = limited("3", "departure", "--json", SLOW_STATUS=mode)
        checks = {c["id"]: c["status"] for c in json.loads(result.stdout)["checks"]}
        assert result.returncode == 2
        assert {checks[i] for i in ("staged", "modified", "untracked")} == {"UNKNOWN"}
        assert checks.get("snapshot") == moved, checks
        assert b"timed out, see JALONNE_GIT_TIMEOUT" in result.stdout
        assert (tmp / "status_calls").read_text() == "status\n"
    # Too little time to prove that a filter is unused is a timeout, not a selected filter.
    sp.run([git, "-C", project, "config", "filter.unused.clean", "false"],
           env=env, check=True, timeout=10)
    (tmp / "stall---exclude-standard").touch()
    result = limited("3", "departure", "--json")
    assert result.returncode == 2 and b"timed out, see JALONNE_GIT_TIMEOUT" in result.stdout
    (tmp / "stall---exclude-standard").unlink()
    sp.run([git, "-C", project, "config", "--remove-section", "filter.unused"],
           env=env, check=True, timeout=10)
    # Time spent stopped, as with Ctrl-Z, does not count toward the limit.
    marker.unlink(missing_ok=True)
    with sp.Popen([binary, "receipt", "--json"],
                  env=dict(env, JALONNE_GIT_TIMEOUT="3", BRIEF="1"), cwd=project,
                  stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE) as proc:
        try:
            until = time.monotonic() + 5
            while not marker.exists() and proc.poll() is None and time.monotonic() < until:
                time.sleep(0.01)
            assert marker.exists(), "Git stand-in did not start"
            proc.send_signal(signal.SIGSTOP)
            time.sleep(4)
            proc.send_signal(signal.SIGCONT)
            out, err = proc.communicate(timeout=10)
            checks = {c["id"]: c["status"] for c in json.loads(out)["checks"]}
            assert not err and checks.get("repository") == "PASS", checks
        finally:
            if proc.poll() is None:
                proc.kill()
    print("ok disabled prompts, local protocol limits, closed descriptors, signals and child reaping")
