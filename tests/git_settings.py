"""Check the settings that every Git child of a passive command actually receives.

No Git command that Jalonne runs today reads submodule.recurse or gc.auto, so
removing either one changes no output, process or file. The stand-in therefore
asks real Git for the effective value under the options of each invocation.
"""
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

SAFE = {"submodule.recurse": "false", "gc.auto": "0"}
# Keep the leading Git options, query each setting with them, then run the real command.
STAND_IN = """import json, os, subprocess, sys
args, git = sys.argv[1:], os.environ["REAL_GIT"]
end = 0
while end < len(args) and args[end].startswith("-"):
    end += 2 if args[end] in ("-c", "-C") else 1
# Ask from the project, which sets the opposite: a -C can name a missing address.
options = [a for i, a in enumerate(args[:end]) if a != "-C" and (not i or args[i - 1] != "-C")]
record = {"command": args[end]}
for key in os.environ["SETTINGS"].split():
    query = [git, *options, "config", "--get", key]
    record[key] = subprocess.run(query, capture_output=True, text=True).stdout.strip()
with open(os.environ["CALLS"], "a") as log:
    log.write(json.dumps(record) + "\\n")
os.execv(git, [git, *args])
"""


def git(*args):
    sp.run([real_git, "-c", "maintenance.auto=false", *args], cwd=repo, env=env,
           check=True, capture_output=True, timeout=15)


def commit(message):
    git("add", ".")
    git("-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
        "commit", "-m", message)


def passive(*args, code=0):
    calls.write_text("")
    result = sp.run([binary, *args], cwd=repo, env=guarded, capture_output=True,
                    timeout=30, check=False)
    assert result.returncode == code, (args, result.returncode, result.stdout[:300])
    records = [json.loads(line) for line in calls.read_text().splitlines()]
    assert records, (args, "no Git call observed")
    for record in records:
        for key, value in SAFE.items():
            assert record[key] == value, (args, record["command"], key, record[key])
        seen.add(record["command"])


with tempfile.TemporaryDirectory(prefix="jalonne-settings-") as directory:
    tmp = Path(directory).resolve()
    repo, remote, calls = tmp / "project", tmp / "origin.git", tmp / "calls"
    real_git = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", XDG_STATE_HOME=str(tmp / "state"))
    repo.mkdir()
    git("init", "-b", "main")
    (repo / "Makefile").write_text("all:\n\t@true\n")
    (repo / "handin.rules").write_text("jarvis-spec 1\nrequire Makefile\n")
    commit("fixture")
    git("init", "--bare", str(remote))
    git("remote", "add", "origin", str(remote))
    git("push", "-u", "origin", "main")
    # The repository asks for the opposite of each protection.
    git("config", "submodule.recurse", "true")
    git("config", "gc.auto", "1")

    (tmp / "bin").mkdir()
    helper = tmp / "bin" / "git"
    helper.write_text(f"#!{sys.executable} -I\n{STAND_IN}")
    helper.chmod(0o700)
    guarded = dict(env, PATH=str(tmp / "bin") + os.pathsep + env["PATH"],
                   REAL_GIT=real_git, CALLS=str(calls), SETTINGS=" ".join(SAFE))

    seen = set()
    passive("pause")
    (repo / "later").write_text("local commit\n")
    commit("ahead of the remote")
    for args in (("resume",), ("resume", "--changes"), ("dashboard", "--json"),
                 ("doctor",), ("spec", "check", "handin.rules")):
        passive(*args)
    # The unpushed commit makes these report a warning.
    for args in (("departure",), ("departure", "--project", repo.name), ("sweep",)):
        passive(*args, code=1)
    passive("receipt", "--require", "Makefile", code=1)
    passive("receipt", "--offline", code=2)
    # The guard is only as wide as the Git commands it saw.
    expected = {"config", "status", "diff-tree", "ls-files", "ls-remote", "ls-tree",
                "for-each-ref", "merge-base", "rev-list", "worktree"}
    assert expected <= seen, expected - seen
    print("ok passive Git calls disable submodule recursion and automatic gc")
