"""A clean cached upstream does not confirm the configured push destination."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
warnings = {"sweep": b"Cached upstream only. Push destination may differ.",
            "departure": b"Cached refs only. Push destination may differ."}
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[1], proc.returncode, code)
    if args[0] == binary:
        assert b"private-marker" not in proc.stdout + proc.stderr
    return proc.stdout


def report(command, *args, code=0):
    raw = run(repo, binary, command, "--json", *args, code=code)
    assert not any(text in raw for text in warnings.values())
    data = json.loads(raw)
    assert data["schema"] == 1 and data["exit_code"] == code
    return data


def checks(*args, **kwargs):
    return {c["id"]: c["status"] for c in report(*args, **kwargs)["checks"]}


with tempfile.TemporaryDirectory(prefix="jalonne-destination-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed, origin, repo, alternate = tmp/"seed", tmp/"origin.git", tmp/"work", tmp/"alternate.git"
    run(tmp, "git", "init", "-b", "main", seed)
    run(seed, "git", "commit", "--allow-empty", "-m", "baseline")
    run(tmp, "git", "clone", "--bare", seed, origin)
    run(tmp, "git", "clone", origin, repo)
    run(tmp, "git", "init", "--bare", "-b", "main", alternate)
    run(repo, "git", "remote", "add", "publish", alternate)
    run(repo, binary, "pause", "private-marker")

    # The tracked branch matches origin but is missing on the other remote.
    assert checks("receipt")["remote_commit"] == "PASS"
    assert checks("receipt", "--remote", "publish", code=1)["remote_commit"] == "FAIL"
    for key, value, uncertain in (
        ("branch.main.pushRemote", "publish", "target"),
        ("remote.pushDefault", "publish", "target"),
        ("remote.origin.pushurl", alternate, "remote"),
    ):
        run(repo, "git", "config", key, value)
        for command in ("sweep", "departure"):
            text = run(repo, binary, command)
            warning = warnings[command]
            assert text.count(warning) == 1
            assert all(len(line) <= 80 for line in text.splitlines() if warning in line)
        sweep = report("sweep")
        project, = sweep["projects"]
        assert sweep["offline"] and project["status"] == "CLEAN"
        assert project["cached_upstream"] == {"ahead": 0, "behind": 0}
        departure = checks("departure")
        assert departure["current_branch"] == "PASS" and departure["live_remote"] == "SKIPPED"
        assert checks("receipt", code=2)[uncertain] == "UNKNOWN"
        if uncertain == "target":
            entry, = (c for c in report("receipt", code=2)["checks"] if c["id"] == "target")
            assert entry["detail"] == "push remote differs; choose with --remote"
        run(repo, "git", "config", "--unset", key)

    # git push would update "submission" while the upstream stays on main.
    def target(expected, *args):
        code = 2 if expected == "redirect" else 0
        items = {c["id"]: c for c in report("receipt", *args, code=code)["checks"]}
        if expected == "redirect":
            assert items["target"]["status"] == "UNKNOWN"
            assert items["target"]["detail"] == \
                "git push updates another ref; use --branch or --tag"
            assert "remote_commit" not in items
        else:
            assert items["target"]["detail"] == expected
            assert items["revision"]["detail"] == "synchronized"

    run(repo, "git", "push", "origin", "main:submission", "main:private-marker")
    for spec in ("refs/heads/main:refs/heads/submission", "+main:submission", "HEAD:submission",
                 "@:refs/heads/private-marker", "heads/main:heads/submission",
                 "refs/heads/*:refs/heads/private-marker/*", "refs/heads/m*n:refs/for/m*n",
                 "HEAD:refs/for/main"):
        run(repo, "git", "config", "remote.origin.push", spec)
        target("redirect")
        target("refs/heads/main", "--branch", "main")
        target("refs/heads/main", "--remote", "origin")
    for spec in ("refs/heads/main:refs/heads/main", "+main:main", "main:heads/main", "main",
                 "HEAD", ":", "+:", "refs/heads/*:refs/heads/*", "refs/heads/*",
                 "refs/heads/other:refs/heads/submission", "refs/tags/*:refs/tags/*",
                 "refs/heads/x*:refs/heads/submission/*", "^refs/heads/main"):
        run(repo, "git", "config", "remote.origin.push", spec)
        target("refs/heads/main")
    # Any one of several refspecs can redirect. Other remotes' refspecs do not.
    run(repo, "git", "config", "--add", "remote.origin.push", "main:submission")
    target("redirect")
    run(repo, "git", "config", "--unset-all", "remote.origin.push")
    run(repo, "git", "config", "remote.publish.push", "main:submission")
    target("refs/heads/main")
    run(repo, "git", "config", "--unset", "remote.publish.push")

    # Same branch names: no push.default redirects. Different names: two do.
    for mode in ("current", "matching", "upstream", "simple", "nothing"):
        run(repo, "git", "config", "push.default", mode)
        target("refs/heads/main")
    run(repo, "git", "branch", "--set-upstream-to=origin/submission")
    for mode in ("current", "matching", "upstream", "tracking", "simple", "nothing"):
        run(repo, "git", "config", "push.default", mode)
        if mode in ("current", "matching"):
            target("redirect")
            target("refs/heads/submission", "--branch", "submission")
        else:
            target("refs/heads/submission")
    # Refspecs take precedence over push.default.
    run(repo, "git", "config", "push.default", "current")
    run(repo, "git", "config", "remote.origin.push", "main:submission")
    target("refs/heads/submission")
    run(repo, "git", "config", "remote.origin.push", "HEAD")
    target("redirect")
    print("ok cached upstream and push destination")
