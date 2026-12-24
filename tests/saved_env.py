"""A hook's local Git paths must never select metadata for a saved session."""
import json
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess as sp
import sys
import termios
import tempfile
import time

from pty_checks import assert_restored

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, extra=None, code=0):
    proc = sp.run(args, cwd=cwd, env={**env, **(extra or {})}, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[1], proc.returncode)
    return proc


def frame(end, key=b""):
    if key:
        os.write(master, key)
    data = b""
    until = time.monotonic() + 6
    while end not in data:
        assert select.select([master], [], [], max(0, until - time.monotonic()))[0]
        data += os.read(master, 8192)
    assert b"private-marker" not in data
    return data


with tempfile.TemporaryDirectory(prefix="jalonne-saved-env-") as tmp:
    home = Path(tmp).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), TERM="xterm-256color",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
               GIT_CEILING_DIRECTORIES=str(home), NO_COLOR="1", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    saved, other = home / "saved", home / "private-marker-foreign"
    run(home, "git", "init", "-b", "main", saved)
    run(saved, "git", "commit", "--allow-empty", "-m", "base")
    run(saved, binary, "pause", "private-marker-note")
    db = home / ".local/state/jarvis/sessions.v1"
    before = db.read_bytes()
    # Both repositories share the paused revision. The other has a newer HEAD
    # and a distinct index, even if --show-toplevel still names the saved root.
    shutil.copytree(saved, other)
    (other / "extra").touch()
    run(other, "git", "add", "extra")
    run(other, "git", "commit", "-m", "advance")
    normal = json.loads(run(home, binary, "resume", "--json").stdout)
    assert normal["changed"] is False and normal["current"]["staged"] == 0

    git_dir = other / ".git"
    trace = home / "trace"
    trace.write_bytes(b"trace-sentinel\n")
    trace_before = trace.read_bytes()
    for name, value in (
        ("GIT_DIR", git_dir), ("GIT_WORK_TREE", other), ("GIT_COMMON_DIR", git_dir),
        ("GIT_INDEX_FILE", git_dir / "index"), ("GIT_CONFIG", git_dir / "config"),
        ("GIT_OBJECT_DIRECTORY", git_dir / "objects"),
        ("GIT_ALTERNATE_OBJECT_DIRECTORIES", git_dir / "objects"),
        ("GIT_SHALLOW_FILE", git_dir / "shallow"), ("GIT_GRAFT_FILE", git_dir / "info/grafts"),
        ("GIT_IMPLICIT_WORK_TREE", "0"), ("GIT_INDEX_FILE", ""),
        ("GIT_CONFIG_COUNT", "1"),
        ("GIT_CONFIG_PARAMETERS", "'core.hooksPath=private-marker'"),
        ("GIT_CONFIG_KEY_0", "core.hooksPath"),
        ("GIT_CONFIG_VALUE_0", "private-marker"),
        ("GIT_CONFIG_KEY_17", "core.fsmonitor"),
        ("GIT_CONFIG_VALUE_17", "private-marker"),
    ):
        overrides = {name: str(value), "GIT_TRACE2_EVENT": str(trace)}
        # Numbered names are reported by their fixed prefix only.
        shown = name.rstrip("0123456789")
        shown = (shown + "*" if shown != name else name).encode()
        for args in (("resume",), ("resume", "--path"), ("resume", "--json"),
                     ("resume", "--project", "saved", "--changes", "--json"),
                     ("sweep",), ("sweep", "--json")):
            proc = run(home, binary, *args, extra=overrides, code=2)
            assert b"private-marker" not in proc.stdout + proc.stderr
            assert str(git_dir).encode() not in proc.stdout + proc.stderr
            if "--json" not in args:
                assert not proc.stdout and b"overrides" in proc.stderr
                assert shown in proc.stderr and b"private history" not in proc.stderr
            elif args[0] == "resume":
                error = json.loads(proc.stdout)["error"]
                assert "overrides" in error and shown.decode() in error
            else:
                assert json.loads(proc.stdout)["projects"] is None
                assert shown in proc.stderr
            if "--json" in args:
                assert json.loads(proc.stdout)["error_code"] == "git_override"
        proc = run(home, binary, "departure", "--project", "saved", "--json",
                   extra=overrides, code=2)
        assert shown in proc.stdout and b"private-marker" not in proc.stdout
        assert trace.read_bytes() == trace_before, "an unsafe session reached Git"
        assert db.read_bytes() == before

    # Global and system configuration paths remain supported under the
    # existing trusted-environment policy for saved-session inspection.
    config_paths = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    allowed = json.loads(run(home, binary, "resume", "--json", extra=config_paths).stdout)
    assert allowed["changed"] is False and allowed["current"]["staged"] == 0
    allowed_sweep = run(home, binary, "sweep", "--json", extra=config_paths, code=2)
    assert json.loads(allowed_sweep.stdout)["projects"]

    # An explicit current worktree still honors the caller's index.
    override = {"GIT_INDEX_FILE": str(git_dir / "index")}
    current = json.loads(run(saved, binary, "--json", extra=override).stdout)
    assert current["current"]["staged"] == 1
    assert len(json.loads(run(home, binary, "recent", "--json", extra=override).stdout)["sessions"]) == 1

    master, slave = pty.openpty()
    original = termios.tcgetattr(slave)
    try:
        with sp.Popen([binary, "-i"], cwd=saved, env={**env, **override},
                      stdin=slave, stdout=slave, stderr=slave) as proc:
            try:
                frame(b"q quit")
                assert b"overrides" in frame(b"Enter back", b"\r")
                frame(b"q quit", b"\r")
                assert b"overrides" in frame(b"q quit", b"s")
                frame(b"\x1b[?1049l", b"q")
                assert proc.wait(timeout=5) == 0
                assert_restored(slave, original)
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)
    # GIT_CONFIG must not hide a selected filter from the probe.
    (saved / ".git/info/attributes").write_text("* filter=fixture\n")
    (saved / "selected").touch()
    run(saved, "git", "config", "filter.fixture.clean", "false")
    filtered = json.loads(run(saved, binary, "--json", extra={"GIT_CONFIG": os.devnull}).stdout)
    assert filtered["current"]["staged"] == -1

    assert db.read_bytes() == before
    run(saved, "git", "config", "--unset", "filter.fixture.clean")
    (saved / "selected").unlink()

    # Pause refuses variables that name anything but the current worktree. Both
    # output forms leave the history, with its note and revision, untouched.
    def refused(cwd, name, value):
        for flags in ((), ("--json",)):
            proc = run(cwd, binary, "pause", *flags, extra={name: str(value)}, code=2)
            assert b"private-marker" not in proc.stdout + proc.stderr
            if flags:
                error = json.loads(proc.stdout)["error"]
            else:
                assert not proc.stdout
                error = proc.stderr.decode()
            assert name in error and "override" in error
            assert db.read_bytes() == before

    for name, value in (
        ("GIT_DIR", git_dir), ("GIT_WORK_TREE", other), ("GIT_COMMON_DIR", git_dir),
        ("GIT_INDEX_FILE", git_dir / "index"), ("GIT_INDEX_FILE", git_dir / "index.lock"),
        ("GIT_INDEX_FILE", saved / ".git/private-marker"), ("GIT_INDEX_FILE", ""),
        ("GIT_DIR", ""), ("GIT_DIR", home / "private-marker-missing"),
        ("GIT_OBJECT_DIRECTORY", git_dir / "objects"),
        ("GIT_ALTERNATE_OBJECT_DIRECTORIES", git_dir / "objects"),
        ("GIT_SHALLOW_FILE", git_dir / "shallow"), ("GIT_GRAFT_FILE", git_dir / "info/grafts"),
        ("GIT_IMPLICIT_WORK_TREE", "0"),
    ):
        refused(saved, name, value)
    refused(home, "GIT_DIR", saved / ".git")  # No worktree here without it.

    # Matching variables are accepted and give the same entry as a run without
    # them, even from a subdirectory or with a temporary commit index.
    def paused(cwd, extra=None):
        session = json.loads(run(cwd, binary, "pause", "--keep-note", "--json",
                                 extra={**(extra or {}), "XDG_STATE_HOME": str(home / "hooks")}).stdout)
        del session["session"]["saved"]
        return session["session"]

    sub = saved / "sub"
    sub.mkdir()
    (saved / "pending").touch()
    expected = paused(saved)
    assert expected["root"] == str(saved) and expected["untracked"] == 1
    own = saved / ".git"
    for extra in (
        {"GIT_DIR": own}, {"GIT_DIR": own, "GIT_WORK_TREE": saved, "GIT_COMMON_DIR": own},
        {"GIT_INDEX_FILE": own / "index"}, {"GIT_INDEX_FILE": own / "index.lock"},
        {"GIT_INDEX_FILE": own / "next-index-12.lock"}, {"GIT_INDEX_FILE": ".git/index"},
        {"GIT_CONFIG_PARAMETERS": "'core.abbrev'='12'"},
    ):
        extra = {name: str(value) for name, value in extra.items()}
        assert paused(saved, extra) == expected, extra
    assert paused(sub, {"GIT_DIR": str(own)}) == expected
    assert paused(sub, {"GIT_INDEX_FILE": ".git/index"}) == expected

    # Real hooks, in a main and a linked worktree, for plain and partial commits.
    linked = home / "linked"
    run(saved, "git", "worktree", "add", "-b", "linked", linked)
    hook = own / "hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\nset -e\nif [ -n "$ELSEWHERE" ]; then cd "$ELSEWHERE"; fi\n'
                    '"$J" pause hook >/dev/null\n')
    hook.chmod(0o700)
    hook_env = {"J": str(binary), "XDG_STATE_HOME": str(home / "hooks")}
    for worktree in (saved, linked):
        (worktree / "notes").write_text("one")
        run(worktree, "git", "add", "notes")
        for extra_args in ((), ("-a",), ("notes",)):
            (worktree / "notes").write_text(f"two {extra_args}")
            run(worktree, "git", "add", "notes")
            run(worktree, "git", "commit", "-m", "hook", *extra_args, extra=hook_env)
            report = json.loads(run(home, binary, "resume", "--json",
                                    extra=hook_env).stdout)["session"]
            assert report["root"] == str(worktree) and report["note"] == "hook"
    # The same hook must not record another repository under this one's index.
    (saved / "notes").write_text("three")
    kept = (home / "hooks/jarvis/sessions.v1").read_bytes()
    run(saved, "git", "commit", "-am", "elsewhere", code=1,
        extra={**hook_env, "ELSEWHERE": str(other)})
    assert (home / "hooks/jarvis/sessions.v1").read_bytes() == kept
    assert db.read_bytes() == before

    # A wrapper that dispatches on its own name must behave the same for the
    # current directory and saved projects, through absolute or relative PATH.
    shim, links = home / "shim", home / "links"
    shim.mkdir()
    links.mkdir()
    real = shutil.which("git", path=env["PATH"])
    (shim / "dispatch").write_text(
        f'#!/bin/sh\n[ "$(basename "$0")" = git ] || exit 127\nexec "{real}" "$@"\n')
    (shim / "dispatch").chmod(0o700)
    (links / "git").symlink_to("../shim/dispatch")
    for cwd, entry in ((saved, str(links)), (saved, "../links"), (links, "")):
        wrapped = {"PATH": entry + os.pathsep + env["PATH"]}
        def departure(path, *args):
            return sp.run([binary, "departure", *args, "--json"], cwd=path,
                          env={**env, **wrapped}, capture_output=True, timeout=15)
        named = departure(cwd, "--project", "saved")
        assert b"Git worktree unavailable" not in named.stdout, named.stdout
        if cwd == saved:
            here = departure(cwd)
            assert (here.returncode, here.stdout) == (named.returncode, named.stdout)
        swept = sp.run([binary, "sweep", "--json"], cwd=cwd, env={**env, **wrapped},
                       capture_output=True, timeout=15)
        plain = sp.run([binary, "sweep", "--json"], cwd=cwd, env=env,
                       capture_output=True, timeout=15)
        assert swept.returncode == plain.returncode
        reports = [json.loads(proc.stdout) for proc in (swept, plain)]
        for report in reports:
            for project in report["projects"]:
                # The time of each observation can differ between both runs.
                assert project["current"].pop("saved") > 0
        assert reports[0] == reports[1]
    print("ok saved projects run the PATH Git wrapper under its own name")
    print("ok saved session Git override isolation and current index compatibility")
