"""Say that Git timed out, was killed or could not start instead of blaming the project."""
import fcntl
import json
import os
from pathlib import Path
import pty
import resource
import select
import shlex
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

from pty_checks import FRAME, visible

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

STALLED = "Git timed out, see JALONNE_GIT_TIMEOUT"
KILLED = "Git was killed before it finished"
IDLE = "Git could not start, retry or run j doctor"
REQUIRED = "Git 2.45 or newer is required. Run j doctor"
UNCHANGED = " Saved context is unchanged."


def run(*args, code=2, cwd=None, limit=None, **extra):
    proc = sp.run([binary, *args], cwd=cwd or repo, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30, preexec_fn=limit)
    assert proc.returncode == code, (args, proc)
    text = (proc.stdout + proc.stderr).decode()
    assert "PRIVATE" not in text, text  # Nothing that Git printed.
    return text


def failure(*args, **options):
    report = json.loads(run(*args, "--json", **options))
    return report["error"], report["error_code"]


def every_command(cause, **options):
    """Each command names the cause, keeps its exit code and changes nothing."""
    db = state.read_bytes()
    said = cause + "."
    assert run("pause", "new", **options) == f"j: {said}{UNCHANGED}\n"
    assert failure("pause", "--keep-note", **options) == (said + UNCHANGED, "query_failed")
    shown = run("resume", "1", **options)
    assert f"\nWarning  {said}\nNote     first\n" in shown, shown
    resumed = json.loads(run("resume", "--json", **options))
    assert resumed["current"] is None and resumed["changed"] is None, resumed
    assert run("resume", "--path", "1", **options) == f"j: {said}\n"
    assert run("resume", "1", "--changes", **options) == f"j: {said}\n"
    assert failure("resume", "--changes", **options) == (said, "query_failed")
    rows = json.loads(run("spec", "check", rules, "--json", **options))["checks"]
    assert rows[0] == {"id": "commit", "status": "UNKNOWN", "detail": cause}, rows
    assert len(rows) == 2 and rows[1]["status"] == "UNKNOWN", rows
    for project in ((), ("--project", "api")):
        report = json.loads(run("departure", *project, "--json", **options))
        assert report["checks"][-1] == {"id": "repository", "status": "UNKNOWN",
                                        "detail": cause}, report
        text = run("departure", *project, **options)
        assert cause in text and "hint" not in text, text
    assert state.read_bytes() == db


def warning(lines):
    """The first warning, with the rows that continue it under its label."""
    start = next(i for i, line in enumerate(lines) if line.startswith("Warning  "))
    text = lines[start][9:]
    for line in lines[start + 1:]:
        if not line.startswith(" " * 9):
            break
        text += " " + line.strip()
    return text


def saved_context(size, **extra):
    """Open the saved project in j -i. Return the warning of its first two pages."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
    proc = sp.Popen([binary, "-i"], cwd=home, stdin=slave, stdout=slave, stderr=slave,
                    env={**env, "TERM": "xterm", "NO_COLOR": "1", **extra})
    shown = []
    try:
        for key in (b"", b"\r", b"j"):
            if key:
                os.write(master, key)
            data, deadline = b"", time.monotonic() + 30
            while not FRAME.search(data):
                left = max(0, deadline - time.monotonic())
                assert select.select([master], [], [], left)[0], (key, data)
                data += os.read(master, 8192)
            assert b"PRIVATE" not in data, data
            if key:
                lines = visible(data, *size)
                assert lines[0] == "RESUME   api" and lines[1].startswith("Saved    main"), lines
                assert any("Enter back    q quit" in line for line in lines), lines
                shown.append((warning(lines), lines))
    finally:
        # Unread output can keep a child from exiting, so close the terminal first.
        proc.kill()
        os.close(slave)
        os.close(master)
        proc.wait(timeout=10)
    (first, page), (second, after) = shown
    assert first == second and any("  MORE  1-" in line for line in page), shown
    assert page != after, shown
    return first


with tempfile.TemporaryDirectory(prefix="jalonne-git-unfinished-") as directory:
    home = Path(directory).resolve()
    repo, tools, plain = home / "api", home / "tools", home / "plain"
    tools.mkdir()
    plain.mkdir()
    state = home / "state/jarvis/sessions.v1"
    rules = home / "rules"
    rules.write_text("jarvis-spec 1\nrequire a\n")
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_STATE_HOME=str(home / "state"),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_CEILING_DIRECTORIES=str(home))
    real = shutil.which("git")

    def git(*args, **options):
        return sp.run([real, "-C", repo, *args], env=env, check=True, capture_output=True,
                      timeout=60, **options).stdout.decode().strip()

    def commit(names, message):
        """Commit the same small blob under each name, without a file on disk."""
        stream = "blob\nmark :1\ndata 0\n\ncommit refs/heads/main\n" \
            "committer Fixture <test@example.invalid> 1700000000 +0000\n" \
            f"data {len(message)}\n{message}\n"
        stream += "".join(f"M 100644 :1 {name}\n" for name in names)
        git("fast-import", "--quiet", "--force", input=stream.encode())

    repo.mkdir()
    git("init", "-q", "-b", "main")
    commit(["a"], "one")
    git("reset", "-q", "--hard")
    run("pause", "first", code=0)
    log = home / "calls"

    def fake(body, match="*"):
        """A Git that does something else when its arguments match."""
        (tools / "git").write_text(
            f"#!/bin/sh\necho \"$*\" >> {shlex.quote(str(log))}\n"
            f"case \" $* \" in {match}) echo PRIVATE; echo PRIVATE >&2; {body} ;; esac\n"
            f"exec {shlex.quote(real)} \"$@\"\n")
        (tools / "git").chmod(0o700)
        log.write_text("")
        # Leave time for the real calls before one that stalls, on a busy machine.
        limit = "10" if "sleep" not in body else "1" if match == "*" else "2"
        return {"PATH": f"{tools}{os.pathsep}{env['PATH']}", "JALONNE_GIT_TIMEOUT": limit}

    def last_call():
        """The latest call must be the one that did not finish."""
        return log.read_text().splitlines()[-1]

    # The probes that distinguish an unborn branch from a missing commit
    # must also report an interrupted Git query.
    git("switch", "-q", "--orphan", "fresh")
    for match in ('*" symbolic-ref "*', '*" show-ref "*'):
        assert failure("resume", "--changes", **fake("kill -9 $$", match)) == (
            KILLED + ".", "query_failed")
    git("switch", "-q", "main")

    every_command(KILLED, **fake("kill -9 $$"))
    every_command(IDLE, **fake("exit 125"))
    if os.getuid():  # The limit does not apply to root.
        def no_process():
            resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
        # The leak check of a sanitizer build needs a process of its own.
        every_command(IDLE, limit=no_process, ASAN_OPTIONS="detect_leaks=0")
    stalled = fake("exec sleep 30")
    every_command(STALLED, **stalled)
    for args in (("pause",), ("resume",), ("resume", "--path"), ("resume", "--changes"),
                 ("spec", "check", rules), ("departure",), ("departure", "--project", "api")):
        log.write_text("")
        assert STALLED in run(*args, **stalled), args
        assert len(log.read_text().splitlines()) == 1, (args, log.read_text())
    print("ok a stalled, killed or unstarted Git is named by every command")

    # The commit is not proved damaged. A Git that dies on it still names the root.
    last, COMBINED = "exec sleep 30", "HEAD^{commit} --symbolic-full-name HEAD"
    for cause, body in ((STALLED, last), (KILLED, "kill -9 $$")):
        extra = fake(body, '*"HEAD^{commit} "*')
        assert failure("pause", **extra) == (cause + "." + UNCHANGED, "query_failed")
        assert last_call().endswith("HEAD^{commit}" if cause == KILLED else COMBINED)
        shown = run("resume", **extra)
        assert f"\nWarning  {cause}.\n" in shown and "fsck" not in shown, shown
        assert run("resume", "--path", code=0, **extra) == f"{repo}\nj: {cause}.\n"
        assert failure("resume", "--changes", **extra) == (cause + ".", "query_failed")
        checks = {c["id"]: c["detail"] for c in
                  json.loads(run("departure", "--json", **extra))["checks"]}
        assert checks["repository"] == cause, checks
        # Branches and stashes are still inspected, but not after a timeout.
        assert ("staged" in checks) == (cause == KILLED), checks
        if cause == KILLED:
            assert checks["staged"] == "not scanned, current commit unknown", checks
        else:
            assert last_call().endswith(COMBINED)
    # The list of files is the call that fails here.
    for body, detail in ((last, "timed out, see JALONNE_GIT_TIMEOUT"),
                         ("kill -9 $$", "Git was killed"), ("exit 125", "Git could not start")):
        rows = json.loads(run("spec", "check", rules, "--json",
                              **fake(body, '*" ls-tree -r "*')))["checks"]
        assert rows[2] == {"id": "tree_listing", "status": "UNKNOWN",
                           "detail": "Git tree listing incomplete: " + detail}, rows
        assert [c["status"] for c in rows[:2]] == ["PASS", "UNKNOWN"], rows
        if body == last:
            assert rows[3:] == [{"id": "snapshot", "status": "UNKNOWN",
                                 "detail": "HEAD not checked again after a Git timeout"}], rows
            assert " ls-tree -r " in last_call()
        else:
            assert len(rows) == 3, rows
    # HEAD is read again after the listing. Not reading it does not mean that it changed.
    for cause, body in ((STALLED, last), (KILLED, "kill -9 $$"), (IDLE, "exit 125")):
        extra = fake(body)
        (tools / "git").write_text(
            f"#!/bin/sh\necho \"$*\" >> {shlex.quote(str(log))}\n"
            f"[ \"$(grep -c 'HEAD^{{commit}}' {shlex.quote(str(log))})\" -lt 2 ] || "
            f"case \"$*\" in *' version') ;; *) {body} ;; esac\n"
            f"exec {shlex.quote(real)} \"$@\"\n")
        extra["JALONNE_GIT_TIMEOUT"] = "2"
        rows = json.loads(run("spec", "check", rules, "--json", **extra))["checks"]
        assert [c["status"] for c in rows] == ["PASS", "PASS", "UNKNOWN"], rows
        assert rows[2] == {"id": "snapshot", "status": "UNKNOWN", "detail": cause}, rows
    # The saved commit and the comparison itself are separate calls.
    head = git("rev-parse", "HEAD")
    for match in (f'*" {head}^{{commit}} "*', '*" diff-tree "*'):
        assert failure("resume", "--changes", **fake(last, match)) == (STALLED + ".",
                                                                       "query_failed"), match
    # Hooks set GIT_DIR, which only a finished query can verify.
    for cause, body in ((STALLED, last), (KILLED, "kill -9 $$")):
        assert failure("pause", GIT_DIR=str(repo / ".git"), **fake(body)) == (
            f"Cannot verify the GIT_DIR override. {cause}.{UNCHANGED}", "query_failed")
    print("ok a later call that does not finish is named too")

    # The saved context of j -i uses the words of plain resume, on every page.
    run("pause", "\n".join(f"step {i}" for i in range(40)), code=0)
    unnamed = "Saved worktree unavailable."
    for size in ((14, 38), (24, 80)):
        for cause, body, match in ((STALLED, last, "*"), (KILLED, "kill -9 $$", "*"),
                                   (IDLE, "exit 125", '*" rev-parse "*'),
                                   (REQUIRED, "exit 129", "*"),
                                   (KILLED, "kill -9 $$", '*"HEAD^{commit} "*')):
            extra = fake(body, match)
            seen = saved_context(size, **extra)
            assert seen == cause + ".", (size, cause, seen)
            assert seen == warning(run("resume", "1", cwd=home, **extra).splitlines())
        # Git fails for the list, then never runs in a folder that cannot be opened.
        extra = fake("kill -9 $$")
        if os.getuid():
            repo.chmod(0)
            try:
                assert saved_context(size, **extra) == unnamed
            finally:
                repo.chmod(0o700)
        assert saved_context(size, **fake("exit 128", '*" rev-parse "*')) == unnamed
        assert saved_context(size, **fake("exit 69")) == "Git cannot start. Run j doctor."
        repo.rename(home / "moved")
        assert saved_context(size, **fake("kill -9 $$")) == unnamed
        (home / "moved").rename(repo)
    print("ok the saved context view names the cause like plain resume")

    # A complete answer still describes the project.
    assert failure("pause", cwd=plain) == ("Run j pause in a trusted Git worktree.",
                                           "worktree_unavailable")
    refused = fake("exit 128", '*" rev-parse "*')
    assert failure("pause", **refused)[1] == "worktree_unavailable"
    assert failure("resume", "--changes", **refused) == (
        "Saved worktree or current commit unavailable.", "worktree_unavailable")
    saved = git("rev-parse", "HEAD")
    commit([f"generated/folder/file-{i:06}-with-a-longer-name-than-most.c" for i in range(18000)],
           "many")
    head = git("rev-parse", "HEAD")
    assert failure("resume", "--changes") == (
        "The list of changed paths exceeds the 1 MiB limit. In that project, "
        f"run git diff --dirstat=files {saved[:8]} {head[:8]}", "query_failed")
    repo.rename(home / "moved")
    assert failure("resume", "--changes", cwd=home) == (
        "Saved worktree or current commit unavailable.", "worktree_unavailable")
    assert "Warning  Saved worktree unavailable." in run("resume", cwd=home, code=1)
    print("ok refusals, moved projects and the size limit keep their own messages")
