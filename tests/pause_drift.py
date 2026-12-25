"""Never save or show a branch, commit and counts that no moment of the run had."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from pty_checks import browse

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

MOVED = "Branch or commit changed during the check."
PAUSED = MOVED + " Saved context is unchanged. Try again."
RECHECK = '*"rev-parse HEAD^{commit} --symbolic-full-name HEAD"*'
SAVED = ("branch", "head", "staged", "modified", "untracked")

# Each action persists. "edit" leaves counts that only the first commit had.
SETUP = """
git init -q -b main .
echo a > a; git add a; git commit -qm one; git branch feature
echo b > b; git add b; git commit -qm two
"""
STATES = {
    "born": (SETUP + "echo edit >> a", {
        "switch": "git switch -q feature",
        "commit": "git commit -qam three",
        "detach": "git switch -q --detach",
    }),
    "same": (SETUP + "git branch -f feature; echo edit >> a", {"switch": "git switch -q feature"}),
    "detached": (SETUP + "git switch -q --detach; echo edit >> a", {
        "switch": "git switch -q feature",
        "commit": "git commit -qam three",
    }),
    "unborn": ("git init -q -b main .; echo a > a; git add a", {"commit": "git commit -qm one"}),
    # Git cannot name an ambiguous HEAD in one reply.
    "ambiguous": (SETUP + "git update-ref refs/heads/HEAD HEAD; echo edit >> a", {
        "commit": "git commit -qam three",
    }),
}


def run(*args, code=0, cwd=None, **extra):
    proc = sp.run([binary, *args], cwd=cwd or work, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, text=True, timeout=30)
    assert proc.returncode == code, (args, code, proc)
    return proc.stdout + proc.stderr


def shell(text):
    sp.run(["sh", "-ec", text], cwd=work, env=env, stdin=sp.DEVNULL, check=True, timeout=30,
           stdout=sp.DEVNULL, stderr=sp.DEVNULL)


def copy(source, target):
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target, symlinks=True)


def restore():
    copy(kept / "work", work)
    copy(kept / "state", state)
    count.write_text("0\n")


def wrap(rule):
    """A Git that runs ACTION after call number WHEN, or after each status without WHEN."""
    (tools / "git").write_text(f"""#!/bin/sh
read n < '{count}'
n=$((n+1))
echo $n > '{count}'
act() {{ (
    unset GIT_ALLOW_PROTOCOL GIT_NO_LAZY_FETCH GIT_OPTIONAL_LOCKS GIT_NO_REPLACE_OBJECTS
    cd '{work}' && PATH='{env["PATH"]}' && eval "$ACTION"
) > /dev/null 2>&1 < /dev/null; }}
{rule}
'{real_git}' "$@"
code=$?
[ "$WHEN" = "$n" ] && act
[ "$WHEN" ] || case "$*" in *" status "*) act;; esac
exit $code
""")
    (tools / "git").chmod(0o700)
    return dict(PATH=f"{tools}{os.pathsep}{env['PATH']}")


def facts(command, **extra):
    """Everything that the report says about the worktree, without the time."""
    report = json.loads(run(command, "--json", **extra))
    now = report["session" if command == "pause" else "current"]
    found = [[now[key] for key in SAVED], report["operation"]]
    if command == "resume":
        return found + [report["changed"], report["saved_commit"]]
    stored = json.loads(run("recent", "--json"))["sessions"][0]
    assert [stored[key] for key in SAVED] == found[0], stored
    return found


with tempfile.TemporaryDirectory(prefix="jalonne-pause-drift-") as directory:
    root = Path(directory).resolve()
    work, state, kept, tools = (root / name for name in ("work", "state", "kept", "tools"))
    count = root / "count"
    real_git = shutil.which("git")
    assert real_git
    tools.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(state),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C",
               GIT_ALLOW_PROTOCOL="file", GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid",
               # The same commit gets the same ID in every run.
               GIT_AUTHOR_DATE="1700000000 +0000", GIT_COMMITTER_DATE="1700000000 +0000")
    env.update({key: value for key, value in os.environ.items() if key.endswith("SAN_OPTIONS")})

    # One persistent change after every Git call of both commands. Each result
    # must be the one of the state before or after it.
    around = wrap("")
    wrong, cases = [], 0
    for name, (setup, actions) in STATES.items():
        shutil.rmtree(kept, ignore_errors=True)
        kept.mkdir()
        for folder in (work, state):
            shutil.rmtree(folder, ignore_errors=True)
        work.mkdir()
        shell(setup)
        run("pause", "first note")
        shutil.copytree(work, kept / "work", symlinks=True)
        shutil.copytree(state, kept / "state")
        for command in ("pause", "resume"):
            restore()
            first = facts(command, WHEN="never", **around)
            calls = int(count.read_text())
            for action, body in actions.items():
                restore()
                shell(body)
                last = facts(command)
                assert first != last, (name, command, action)
                for n in range(1, calls + 1):
                    restore()
                    seen = facts(command, WHEN=str(n), ACTION=body, **around)
                    cases += 1
                    if seen not in (first, last):
                        wrong.append((name, command, action, n, seen))
    assert not wrong, (len(wrong), cases, wrong)
    print(f"ok one switch or commit after each Git call, {cases} cases")

    # The state "born" once more, with a commit during every scan.
    shutil.rmtree(kept)
    kept.mkdir()
    shutil.rmtree(work)
    shutil.rmtree(state)
    work.mkdir()
    shell(STATES["born"][0])
    run("pause", "first note")
    shutil.copytree(work, kept / "work", symlinks=True)
    shutil.copytree(state, kept / "state")
    before = (state / "jarvis/sessions.v1").read_bytes()
    busy = dict(ACTION="git commit -q --allow-empty -m more", **around)
    commits = ("git", "rev-list", "--count", "HEAD")
    for args in (("pause", "new"), ("pause", "--keep-note"), ("pause",)):
        restore()
        assert run(*args, code=2, **busy) == f"j: {PAUSED}\n"
        assert (state / "jarvis/sessions.v1").read_bytes() == before
        # Two commits before, and one for each of the two attempts.
        assert sp.check_output(commits, cwd=work, env=env) == b"4\n"
    assert json.loads(run("pause", "new", "--json", code=2, **busy)) == {
        "schema": 1, "error": PAUSED, "error_code": "changed_during_inspection"}
    assert (state / "jarvis/sessions.v1").read_bytes() == before
    text = run("resume", code=2, **busy)
    assert f"\nWarning  {MOVED} Try again.\nNote     first note\n" in text, text
    assert "Now " not in text and "fsck" not in text and "doctor" not in text, text
    report = json.loads(run("resume", "--json", code=2, **busy))
    assert report["session"]["note"] == "first note", report
    assert [report[key] for key in ("current", "changed", "saved_commit", "operation",
                                    "submodule_files", "submodule_no_commit")] == [None] * 6, report
    # The path does not depend on the branch or commit.
    assert run("resume", "--path", **busy) == f"{work}\n"
    # The saved context of the interactive view asks in the same way.
    frames = browse([binary, "-i"], work, {**env, **busy, "TERM": "xterm"}, 24, 80, (b"\n",))
    opened = " ".join(" ".join(frames[1][0]).split())
    assert MOVED in opened and "Now " not in opened and "first note" in opened, opened
    print("ok a HEAD that keeps moving gives exit 2 and keeps the entry and note")

    # Without the last look, nothing shows that the pair belongs together.
    for body, cause, limit in (("exec sleep 30", "Git timed out, see JALONNE_GIT_TIMEOUT", "1"),
                               ("kill -9 $$", "Git was killed before it finished", "10")):
        restore()
        lost = dict(wrap(f'case "$*" in {RECHECK}) {body};; esac'), WHEN="never",
                    JALONNE_GIT_TIMEOUT=limit)
        assert run("pause", "new", code=2, **lost) == f"j: {cause}. Saved context is unchanged.\n"
        assert (state / "jarvis/sessions.v1").read_bytes() == before
        assert f"\nWarning  {cause}.\nNote     first note\n" in run("resume", code=2, **lost)
    print("ok an unfinished last look saves and shows nothing")

    # An ordinary run asks once more, in one reply. The dashboard asks nothing more.
    log = root / "log"
    counted = wrap(f"echo \"$*\" >> '{log}'")
    for args, asked in ((("pause",), 1), (("resume",), 1), (("resume", "--path"), 0),
                        (("--json",), 0), (("sweep",), 0)):
        restore()
        log.write_text("")
        run(*args, code=2 if args == ("sweep",) else 0, WHEN="never", **counted)
        lines = log.read_text().splitlines()
        again = [line for line in lines
                 if line.endswith("rev-parse HEAD^{commit} --symbolic-full-name HEAD")]
        assert len(again) == asked, (args, lines)
        assert sum(" status " in line for line in lines) == (args != ("resume", "--path")), lines
    print("ok one more short Git call for pause and resume only")
