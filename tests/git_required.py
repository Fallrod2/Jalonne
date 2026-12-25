"""Name an old or missing Git instead of blaming the repository."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

ROW = "Git 2.45 or newer required, run j doctor"
SENTENCE = "Git 2.45 or newer is required. Run j doctor."


def run(*args, cwd=None, code=2, **extra):
    proc = sp.run([binary, *args], cwd=cwd or repo, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc)
    return (proc.stdout + proc.stderr).decode()


def commands(row, sentence, pause, changes, sweep, **extra):
    """Compare the messages, codes and statuses of every command."""
    db = state.read_bytes()
    assert run("pause", "new", **extra) == f"j: {pause}\n"
    failed = json.loads(run("pause", "new", "--json", **extra))
    assert failed == {"schema": 1, "error": pause, "error_code": "worktree_unavailable"}, failed
    assert state.read_bytes() == db
    for args in ((), ("--project", "api")):
        report = json.loads(run("departure", *args, "--json", **extra))
        assert report["checks"][-1] == {"id": "repository", "status": "UNKNOWN",
                                        "detail": row}, report
        assert len(report["checks"]) == 3 and report["exit_code"] == 2, report
    assert f"  api   {sweep}\n" in run("sweep", **extra)
    swept = json.loads(run("sweep", "--json", **extra))["projects"][0]
    assert (swept["status"], swept["reason"]) == ("UNKNOWN", "query_failed"), swept
    shown = run("resume", **extra)
    # A warning that does not name doctor is followed by that step.
    step = "" if "j doctor" in sentence else \
        "Next     Run j doctor in that folder. This saved entry is kept.\n"
    assert f"\nWarning  {sentence}\n{step}Note     first\n" in shown, shown
    assert run("resume", "--path", **extra) == f"j: {sentence}\n"
    resumed = json.loads(run("resume", "--json", **extra))
    assert resumed["current"] is None and resumed["changed"] is None, resumed
    assert run("resume", "--changes", **extra) == f"j: {changes}\n"
    failed = json.loads(run("resume", "--changes", "--json", **extra))
    assert failed == {"schema": 1, "error": changes, "error_code": "worktree_unavailable"}, failed


with tempfile.TemporaryDirectory(prefix="jalonne-git-required-") as directory:
    home = Path(directory).resolve()
    repo, plain, empty, tools = (home / name for name in ("api", "plain", "empty", "tools"))
    for path in (plain, empty, tools):
        path.mkdir()
    state = home / "state/jarvis/sessions.v1"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_STATE_HOME=str(home / "state"),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_CEILING_DIRECTORIES=str(home), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    for args in (("init", "-q", "-b", "main", repo),
                 ("-C", repo, "commit", "-q", "--allow-empty", "-m", "one")):
        sp.run(["git", *args], env=env, check=True, capture_output=True, timeout=15)
    run("pause", "first", code=0)
    real = shlex.quote(shutil.which("git"))

    def fake(body):
        (tools / "git").write_text(f"#!/bin/sh\n{body}\nexec {real} \"$@\"\n")
        (tools / "git").chmod(0o700)
        return {"PATH": f"{tools}{os.pathsep}{env['PATH']}"}

    # An older Git rejects the first option it does not know.
    old = fake('for a; do [ "$a" != --no-lazy-fetch ] || exit 129; done')
    required = (ROW, SENTENCE, SENTENCE + " Saved context is unchanged.", SENTENCE, ROW)
    commands(*required, **old)
    commands(*required, PATH=str(empty))
    # Git hooks set GIT_DIR, which only a working Git can verify.
    override = json.loads(run("pause", "--json", GIT_DIR=str(repo / ".git"), PATH=str(empty)))
    assert override["error_code"] == "git_override", override
    assert override["error"] == ("Cannot verify the GIT_DIR override. " + SENTENCE +
                                 " Saved context is unchanged."), override
    print("ok an old and a missing Git are named")

    # Only a failed version probe supports that claim. tests/git_unfinished.py covers
    # a Git that was killed, timed out or could not start.
    unknown = ("Git worktree unavailable", "Saved worktree unavailable.",
               "Run j pause in a trusted Git worktree.",
               "Saved worktree or current commit unavailable.",
               "worktree unavailable (Git query failed)")
    # Exit 128 beside a .git entry is a refusal, which doctor can explain.
    refused = (*unknown[:2], "Git cannot open this repository. Run j doctor. "
               "Saved context is unchanged.", *unknown[3:])
    commands(*refused, **fake('case " $* " in *" version "*) ;; *) exit 128 ;; esac'))
    # Git reads the user configuration even to print its version.
    config = home / "broken.config"
    config.write_text("[broken\n")
    commands(*refused, GIT_CONFIG_GLOBAL=str(config))
    commands(*unknown, **fake("exit 69"))
    # Receipt and spec check probe Git themselves and follow the same rule.
    rules = home / "rules"
    rules.write_text("jarvis-spec 1\nrequire a\n")
    old = fake('for a; do [ "$a" != --no-lazy-fetch ] || exit 129; done')
    for extra, detail in (({"PATH": str(empty)}, "Git 2.45 or newer required"),
                          (old, "Git 2.45 or newer required"),
                          ({"GIT_CONFIG_GLOBAL": str(config)}, "Git cannot start, run j doctor")):
        for args in (("spec", "check", str(rules)), ("receipt", "--offline")):
            text = run(*args, **extra)
            expected = ROW if args[0] == "receipt" and extra is not old and detail.startswith("Git 2.45") else detail
            assert expected in text and str(home) not in text, (args, text)
    # Missing Git in receipt JSON must keep UNKNOWN, exit 2, and name j doctor.
    report = json.loads(run("receipt", "--offline", "--json", PATH=str(empty)))
    assert report["exit_code"] == 2, report
    assert report["checks"] == [{"id": "git", "status": "UNKNOWN", "detail": ROW}], report
    # A stalled Git is not asked for its version: that could cost a second limit.
    log = home / "calls"
    stalled = dict(fake(f'echo "$*" >> {shlex.quote(str(log))}; exec sleep 30'),
                   JALONNE_GIT_TIMEOUT="1")
    for args in (("pause",), ("departure",), ("sweep",), ("resume",), ("resume", "--changes")):
        log.write_text("")
        assert "2.45" not in run(*args, **stalled), args
        assert not any(call.endswith(" version") for call in log.read_text().splitlines()), args
    assert run("pause", cwd=plain) == "j: Run j pause in a trusted Git worktree.\n"
    assert "Git worktree unavailable" in run("departure", cwd=plain)
    # A missing directory needs no Git to explain it.
    repo.rename(home / "moved")
    for extra in ({}, {"PATH": str(empty)}):
        assert "Warning  Saved worktree unavailable." in run("resume", cwd=home, code=1, **extra)
        assert "   worktree unavailable\n" in run("sweep", cwd=home, **extra)
    print("ok other failures keep their messages")
