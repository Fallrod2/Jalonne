"""Point to j doctor when Git refuses a repository that is there."""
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

HINT = "Git cannot open this repository, run j doctor"
PAUSE = "Git cannot open this repository. Run j doctor. Saved context is unchanged."
OUTSIDE = "Run j pause in a trusted Git worktree."


def run(*args, cwd, code=2, **extra):
    proc = sp.run([binary, *args], cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc)
    text = (proc.stdout + proc.stderr).decode()
    assert str(home) not in text and "dubious" not in text, text
    return text


def reports(cwd, hinted, **extra):
    for args in (("departure",), ("receipt", "--offline"), ("spec", "check", spec)):
        plain = run(*args, cwd=cwd, **extra)
        assert (HINT in plain) == hinted and "Git worktree unavailable" in plain, plain
        report = json.loads(run(*args, "--json", cwd=cwd, **extra))
        # Only departure has this advice in JSON too.
        advised = [row.pop("hint") for row in report["checks"] if "hint" in row]
        assert advised == ([HINT] if hinted and args == ("departure",) else []), report
        assert all(set(row) <= {"id", "status", "detail", "line"} for row in report["checks"])
        assert "j doctor" not in json.dumps(report), report
    message = PAUSE if hinted else OUTSIDE
    assert run("pause", cwd=cwd, **extra) == f"j: {message}\n"
    failed = json.loads(run("pause", "--json", cwd=cwd, **extra))
    assert failed == {"schema": 1, "error": message, "error_code": "worktree_unavailable"}, failed


with tempfile.TemporaryDirectory(prefix="jalonne-ownership-") as directory:
    home = Path(directory).resolve()
    repo, plain = home / "private-marker", home / "plain"
    nested = repo / "nested"
    plain.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_STATE_HOME=str(home / "state"),
               LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_CEILING_DIRECTORIES=str(home), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    for args in (("init", "-q", "-b", "main", repo),
                 ("-C", repo, "commit", "-q", "--allow-empty", "-m", "one")):
        sp.run(["git", *args], env=env, check=True, capture_output=True, timeout=15)
    nested.mkdir()
    spec = home / "rules"
    spec.write_text("jarvis-spec 1\nrequire Makefile\n")
    run("pause", cwd=repo, code=0)
    saved = (home / "state/jarvis/sessions.v1").read_bytes()

    other = {"GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
    for cwd in (repo, nested):
        reports(cwd, True, **other)
    selected = run("departure", "--project", "private-marker", cwd=plain, **other)
    assert HINT in selected, selected
    report = json.loads(run("departure", "--project", "private-marker", "--json", cwd=plain,
                            **other))
    assert report["checks"][-1]["hint"] == HINT, report
    reports(plain, False)
    reports(plain, False, **other)
    # Inside .git, Git opens the repository. Only the worktree is missing.
    assert HINT not in run("departure", cwd=repo / ".git")
    # A stalled Git is not asked a second time, which could cost a second limit.
    calls = home / "calls"
    stalled = home / "git"
    stalled.write_text("#!/bin/sh\n"
                       f'echo "$*" >> {shlex.quote(str(calls))}\n'
                       'case " $* " in *" --show-toplevel "*) exec sleep 30 ;; esac\n'
                       f'exec {shlex.quote(shutil.which("git"))} "$@"\n')
    stalled.chmod(0o700)
    for args in (("departure",), ("receipt", "--offline"), ("pause",)):
        calls.write_text("")
        assert HINT not in run(*args, cwd=repo, PATH=f"{home}:{env['PATH']}",
                               JALONNE_GIT_TIMEOUT="1"), args
        log = calls.read_text().splitlines()
        assert any("--show-toplevel" in call for call in log), (args, log)
        assert not any(call.endswith("rev-parse --git-dir") for call in log), (args, log)
    assert (home / "state/jarvis/sessions.v1").read_bytes() == saved
    print("ok a refused repository points to j doctor")
