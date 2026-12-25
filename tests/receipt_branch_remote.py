"""The remote of j receipt --branch and --tag is never a guess among several."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from fixture_files import empty_template

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

PUSH = "push remote differs; choose with --remote"
UNSET = "the named branch has no remote setting; choose with --remote"
SEVERAL = "several remotes for this tag; choose with --remote"
SEVERAL_BRANCH = "several remotes for this branch; choose with --remote"
LOCAL = "upstream is a local branch; choose with --remote"
AMBIGUOUS = "ambiguous or unreadable Git configuration"


def run(cwd, *args):
    return sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)


def git(*args):
    p = run(repo, "git", "-c", "maintenance.auto=false", *args)
    assert p.returncode == 0, (args, p.stderr)
    return p.stdout.decode().strip()


def receipt(code, *args, target=None, remote=None, revision=None):
    """Give the checks, after comparing the target, remote and revision details."""
    p = run(repo, binary, "receipt", "--json", *args)
    assert p.stdout, (heads, args, p.stderr)
    data = json.loads(p.stdout)
    checks = {c["id"]: (c["status"], c["detail"]) for c in data["checks"]}
    where = (heads, args, checks)
    assert p.returncode == data["exit_code"] == code and not p.stderr, where
    if target:
        assert checks["target"] == ("UNKNOWN", target) and "remote" not in checks, where
    if remote:
        assert checks["remote"] == ("PASS", remote), where
    if revision:
        assert checks["revision"][1] == revision, where
    # The report names the remote but never its address.
    assert b"private-marker" not in p.stdout, where
    if heads == "detached":
        text = run(repo, binary, "receipt", *args)
        assert text.returncode == code and (not remote or remote.encode() in text.stdout), where
        assert b"private-marker" not in text.stdout + text.stderr, where
    return checks


def everywhere():
    """Check out main, no branch, and branches with and without a remote, in turn."""
    global heads
    for heads in ("main", "detached", "plain", "tracking", "stacked"):
        git("switch", "-q", *(["--detach", "main"] if heads == "detached" else [heads]))
        yield heads
    git("switch", "-q", "main")


with tempfile.TemporaryDirectory(prefix="jalonne-branch-remote-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    env["GIT_TEMPLATE_DIR"] = empty_template(tmp)
    heads, repo = "main", tmp / "work"
    repo.mkdir()
    git("init", "-q", "-b", "main")
    for name in ("origin", "school"):
        git("init", "-q", "--bare", "-b", "main", tmp / f"private-marker-{name}.git")
        git("remote", "add", name, tmp / f"private-marker-{name}.git")
    git("commit", "-q", "--allow-empty", "-m", "first")
    git("push", "-q", "-u", "school", "main")
    git("tag", "handin")
    git("push", "-q", "school", "handin")
    git("commit", "-q", "--allow-empty", "-m", "second")
    # Only the student's own copy has the second commit.
    git("push", "-q", "origin", "main", "main:refs/heads/spare", "main:refs/heads/absent")
    for name in ("plain", "tracking", "spare"):
        git("branch", "-q", "--no-track", name)
    git("config", "branch.tracking.remote", "school")
    git("config", "branch.tracking.merge", "refs/heads/main")
    git("branch", "-q", "--track", "stacked", "main")
    spec = tmp / "handin.rules"
    spec.write_text("jarvis-spec 1\nrequire Makefile\n")

    # The remote of the named branch, from every HEAD and with every other option.
    main = ("--branch", "main")
    for _ in everywhere():
        receipt(1, *main, remote="school", revision="ahead")
        receipt(2, *main, "--offline", remote="school")
        checks = receipt(1, *main, "--spec", spec, remote="school", revision="ahead")
        assert checks["required_file"] == ("FAIL", "Makefile"), checks
        receipt(2, "--branch", "stacked", target=LOCAL)
        # An explicit remote always wins, and needs no setting.
        receipt(0, *main, "--remote", "origin", remote="origin", revision="synchronized")
        receipt(0, "--branch", "spare", "--remote", "origin", remote="origin")

    # Its push remote stops the choice, as for the current branch.
    for key in ("branch.main.pushRemote", "remote.pushDefault"):
        git("config", key, "origin")
        for _ in everywhere():
            receipt(2, *main, target=PUSH)
            receipt(1, *main, "--remote", "school", remote="school")
        git("config", "--unset", key)
    # The push remote of the branch in HEAD says nothing about another branch.
    git("config", "branch.tracking.pushRemote", "origin")
    for _ in everywhere():
        receipt(1, *main, remote="school")
    git("config", "--unset", "branch.tracking.pushRemote")
    git("config", "--add", "branch.main.remote", "")
    for _ in everywhere():
        receipt(2, *main, target=AMBIGUOUS)
    git("config", "--unset-all", "branch.main.remote")
    git("config", "branch.main.remote", "school")

    # Without a setting, for a branch that exists here or not, receipt asks. origin, which
    # alone has these branches, must not stand in for the submission remote.
    for name in ("spare", "absent"):
        for _ in everywhere():
            expected = SEVERAL_BRANCH if heads in ("detached", "plain") else UNSET
            receipt(2, "--branch", name, target=expected)
            receipt(2, "--branch", name, "--offline", target=expected)
            receipt(0, "--branch", name, "--remote", "origin", remote="origin")
    # The same branch checked out makes no difference.
    git("switch", "-q", "plain")
    receipt(2, "--branch", "plain", target=SEVERAL_BRANCH)
    # origin is no guess when the branch in HEAD uses it, as in a clone of a fork.
    for key in ("branch.plain.remote", "branch.plain.pushRemote"):
        git("config", key, "origin")
        for name in ("spare", "absent"):
            receipt(0, "--branch", name, remote="origin", revision="synchronized")
        git("config", key, "school")
        receipt(2, "--branch", "spare", target=UNSET)
        git("config", "--unset", key)
    # A setting for the pushes of that branch, or of every branch, settles it.
    for key in ("branch.spare.pushRemote", "remote.pushDefault"):
        git("config", key, "origin")
        for _ in everywhere():
            receipt(0, "--branch", "spare", remote="origin", revision="synchronized")
        git("config", key, "school")
        for _ in everywhere():
            receipt(2, "--branch", "spare", target=PUSH)
        git("config", "--unset", key)

    # Tags belong to no branch. The branch in HEAD gives the remote, if it has one. Otherwise
    # origin, which alone has this tag, must not stand in for the submission remote.
    git("tag", "draft")
    git("push", "-q", "origin", "draft")
    draft = ("--tag", "draft")
    for _ in everywhere():
        if heads in ("main", "tracking"):
            checks = receipt(1, *draft, remote="school")
            assert checks["remote_commit"] == ("FAIL", "ref not advertised"), checks
        else:
            receipt(2, *draft, target=LOCAL if heads == "stacked" else SEVERAL)
            receipt(2, *draft, "--offline", target=LOCAL if heads == "stacked" else SEVERAL)
        receipt(0, *draft, "--remote", "origin", remote="origin", revision="synchronized")
        checks = receipt(1, *draft, "--remote", "school", remote="school")
        assert checks["remote_commit"] == ("FAIL", "ref not advertised"), checks
    # A push setting decides, but only for the default remote.
    for key, states in (("remote.pushDefault", ("detached", "plain")),
                        ("branch.plain.pushRemote", ("plain",))):
        for name in ("origin", "school"):
            git("config", key, name)
            for _ in everywhere():
                if heads in states and name == "origin":
                    receipt(0, *draft, remote="origin", revision="synchronized")
                elif heads in states:
                    receipt(2, *draft, target=PUSH)
                elif heads == "detached":
                    receipt(2, *draft, target=SEVERAL)
        git("config", "--unset", key)

    # The closing check sees a remote or a push setting that appears during the query.
    git("switch", "-q", "--detach", "main")
    git("remote", "rename", "school", "other")
    school = git("config", "remote.other.url")
    git("remote", "remove", "other")
    receipt(0, *draft, remote="origin", revision="synchronized")
    wrapper, path = tmp / "wrapper", env["PATH"]
    wrapper.mkdir()
    real = shutil.which("git")
    for key, value in (("remote.school.url", school), ("remote.pushDefault", "school")):
        (wrapper / "git").write_text(
            f"#!/bin/sh\nfor a; do [ \"$a\" = ls-remote ] && '{real}' config '{key}' '{value}'\n"
            f"done\nexec '{real}' \"$@\"\n")
        (wrapper / "git").chmod(0o755)
        heads = "drift"  # One run only: the setting is there afterwards.
        env["PATH"] = f"{wrapper}{os.pathsep}{path}"
        checks = receipt(2, *draft, remote="origin")
        env["PATH"] = path
        changed = ("UNKNOWN", "branch or target changed during inspection")
        assert checks["snapshot"] == changed, checks
        git("config", "--unset", key)
    git("remote", "add", "school", school)
    git("fetch", "-q", "school")
    for name in ("main", "tracking"):
        git("config", f"branch.{name}.remote", "school")
        git("config", f"branch.{name}.merge", "refs/heads/main")

    # A single remote needs no setting and no name. A second address adds no remote, nor
    # does a setting for a remote without an address.
    git("remote", "remove", "origin")
    git("push", "-q", "school", "main:refs/heads/spare")
    git("config", "remote.origin.prune", "true")
    for _ in everywhere():
        if heads != "stacked":
            receipt(0, "--branch", "spare", remote="school", revision="synchronized")
            receipt(1, "--tag", "handin", remote="school", revision="ahead")
    git("switch", "-q", "main")
    git("config", "--add", "remote.school.url", tmp / "private-marker-second.git")
    checks = receipt(2, "--branch", "spare")
    assert checks["remote"] == ("UNKNOWN", "multiple or different fetch and push URLs"), checks
    git("remote", "remove", "school")
    git("config", "--unset", "remote.origin.prune")  # Git would take the name for a path.
    for args in (("--branch", "spare"), draft):
        checks = receipt(1, *args)
        assert checks["remote"] == ("FAIL", "origin is not configured in this repository"), checks

    # A CI checkout: one commit, a detached HEAD and only origin.
    source, repo = tmp / "private-marker-origin.git", tmp / "ci"
    repo.mkdir()
    git("init", "-q")
    git("remote", "add", "origin", source.as_uri())
    git("fetch", "-q", "--depth=1", "origin", "refs/tags/draft:refs/tags/draft")
    git("checkout", "-q", "--detach", "draft")
    heads = "detached"
    receipt(0, *draft, remote="origin", revision="synchronized")
    receipt(0, "--branch", "absent", remote="origin", revision="synchronized")

print("ok receipt never guesses the remote of a branch or tag among several")
