"""A clean cached upstream does not confirm the configured push destination."""
import json
import os
from pathlib import Path
import re
import shlex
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

    # In a clone made with --mirror, a plain git push also deletes the branches that the
    # clone lacks. Follow each hint and look at the branches of a teammate afterwards.
    shared, mirror, work = tmp/"shared.git", tmp/"mirror.git", tmp/"mirrored"
    MIRRORS = "git push mirrors all refs here and can delete branches on the server; "
    run(tmp, "git", "clone", "--bare", seed, shared)
    run(tmp, "git", "clone", "--mirror", shared, mirror)
    run(mirror, "git", "worktree", "add", work, "main")
    run(tmp, "git", "clone", shared, tmp/"mate")
    run(tmp/"mate", "git", "push", "origin", "HEAD:refs/heads/mate")

    def commit(cwd, message):
        run(cwd, "git", "commit", "--allow-empty", "-m", message)
        return run(cwd, "git", "rev-parse", "HEAD").decode().strip()

    def on_server(ref):
        return run(shared, "git", "rev-parse", "--verify", ref).decode().strip()

    def hint(row, detail, *args, code=1):
        found = {c["id"]: c for c in json.loads(run(work, binary, "receipt", "--json", *args,
                                                    code=code))["checks"]}
        assert found[row]["detail"] == detail, found
        return found[row].get("hint")

    def follow(text, **names):
        steps = re.findall(r"git (?:config|push|fetch) (?:remote|REMOTE|--).*?(?=,|$| with| and)",
                           text)
        assert text.startswith(MIRRORS) and "force" not in text and steps, text
        for step in steps:
            for name, value in names.items():
                step = step.replace(name, value)
            run(work, *shlex.split(step))
        assert on_server("refs/heads/mate")

    head = commit(work, "answer")
    usual = "push your latest commits to this branch, then run receipt again"
    key = "remote.origin.mirror"
    for value in ("false", "no", "OFF", "0", "", None):
        if value is None:
            run(work, "git", "config", "--unset", key)
        else:
            run(work, "git", "config", key, value)
        assert hint("revision", "ahead") == usual, value
    # A plain push can go to another remote than the target, which must stay the same.
    named = ("run git push REMOTE BRANCH, then run receipt again; a plain git push can mirror "
             "all refs to another remote and delete branches there")
    run(work, "git", "remote", "add", "own", tmp/"own.git")
    run(tmp, "git", "clone", "--bare", seed, tmp/"own.git")
    assert hint("revision", "ahead", "--remote", "own") == usual
    run(work, "git", "config", key, "true")
    before = run(shared, "git", "for-each-ref")
    assert hint("revision", "ahead", "--remote", "own") == named
    run(work, "git", "push", "own", "main")
    assert hint("revision", "synchronized", "--remote", "own", code=0) is None
    run(work, "git", "branch", "--no-track", "extra")
    run(work, "git", "switch", "extra")
    assert hint("remote_commit", "ref not advertised", "--remote", "own") == \
        "check the branch name, then " + named
    run(work, "git", "push", "own", "extra")
    assert hint("revision", "synchronized", "--remote", "own", code=0) is None
    run(tmp/"own.git", "git", "branch", "-D", "extra")
    text = hint("remote_commit", "ref not advertised", "--remote", "own")
    assert "merged and deleted" in text and text.endswith(named), text
    assert run(shared, "git", "for-each-ref") == before
    run(work, "git", "switch", "main")
    run(work, "git", "branch", "-D", "extra")
    run(work, "git", "remote", "remove", "own")
    run(work, "git", "config", "--unset", key)
    run(work, "git", "config", "--add", key, "false")
    for value in ("yes", "1", "true"):  # The last value counts.
        run(work, "git", "config", "--replace-all", key, value)
        for args in ((), ("--remote", "origin"), ("--branch", "main")):
            text = hint("revision", "ahead", *args)
            assert text.startswith(MIRRORS + "to send only this branch, "), text
    follow(text, REMOTE="origin", BRANCH="main")
    assert on_server("refs/heads/main") == head
    assert hint("revision", "synchronized", code=0) is None

    # A key without a value means true. The server lacks the branch, then the tag.
    config = mirror/"config"
    config.write_text(re.sub(r"mirror = false", "mirror", config.read_text()))
    run(work, "git", "switch", "--no-track", "-c", "topic")
    topic = commit(work, "topic")
    run(work, "git", "tag", "handin")
    text = hint("remote_commit", "ref not advertised")
    assert "check the branch name" in text, text
    follow(text, REMOTE="origin", BRANCH="topic")
    assert on_server("refs/heads/topic") == topic
    run(work, "git", "config", key, "true")
    text = hint("remote_commit", "ref not advertised", "--tag", "handin")
    assert "check the tag name" in text, text
    follow(text, REMOTE="origin", TAG="handin")
    assert on_server("refs/tags/handin") == topic

    # The usual fetch writes over the branch in HEAD, so Git refuses it.
    run(work, "git", "config", key, "true")
    run(work, "git", "switch", "main")
    run(tmp/"mate", "git", "pull", "--ff-only", "origin", "main")
    commit(tmp/"mate", "reply")
    run(tmp/"mate", "git", "push", "origin", "main")
    commit(work, "more")
    run(work, "git", "fetch", "origin", "main", code=128)
    follow(hint("revision", "different", code=2), REMOTE="origin", BRANCH="main")
    text = hint("revision", "divergent")
    assert text == MIRRORS + "integrate the server's commits, then run receipt again", text
    run(work, "git", "merge", "--no-edit", "FETCH_HEAD")
    follow(hint("revision", "ahead"), REMOTE="origin", BRANCH="main")
    assert hint("revision", "synchronized", code=0) is None

    # A branch that was deleted on the server, and a second remote with the commits.
    run(work, "git", "config", key, "true")
    run(work, "git", "update-ref", "refs/remotes/origin/gone", "HEAD")
    run(work, "git", "switch", "--no-track", "-c", "gone")
    text = hint("remote_commit", "ref not advertised")
    assert "merged and deleted" in text, text
    follow(text, REMOTE="origin", BRANCH="gone")
    run(work, "git", "config", key, "true")
    run(work, "git", "switch", "main")
    commit(work, "elsewhere")
    run(work, "git", "remote", "add", "own", alternate)
    run(work, "git", "push", "own", "main")
    text = hint("revision", "ahead")
    assert text == MIRRORS + ("other remotes may already have these commits; choose the "
                              "submission remote with --remote NAME"), text
    assert hint("revision", "synchronized", "--remote", "own", code=0) is None
    follow(hint("revision", "ahead", "--remote", "origin"), REMOTE="origin", BRANCH="main")

    # Cut history hides the relation. The step retrieves it without a mirror fetch.
    mirror, work = tmp/"cut.git", tmp/"cut"
    run(tmp, "git", "clone", "--mirror", "--depth", "1", shared.as_uri(), mirror)
    run(mirror, "git", "worktree", "add", work, "main")
    commit(tmp/"mate", "later")
    run(tmp/"mate", "git", "pull", "--no-rebase", "--no-edit", "origin", "main")
    run(tmp/"mate", "git", "push", "origin", "main")
    commit(work, "unrelated")
    run(work, "git", "fetch", "--depth", "1", "--refmap=", "origin", "main")
    text = hint("revision", "different", code=2)
    assert "this clone is shallow" in text, text
    follow(text, REMOTE="origin", BRANCH="main")
    text = hint("revision", "divergent")
    assert text == MIRRORS + "integrate the server's commits, then run receipt again", text
    print("ok receipt never suggests a plain push to a mirror")
