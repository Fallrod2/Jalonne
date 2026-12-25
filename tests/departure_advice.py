"""Follow the printed and documented ways out of departure alerts, as a reader would."""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
GUIDE = (Path(__file__).resolve().parents[1] / "docs/departure.md").read_text(encoding="utf-8")


def git(cwd, *args, code=0):
    proc = sp.run(["git", "-c", "maintenance.auto=false", *map(str, args)], cwd=cwd, env=env,
                  stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stderr)
    return (proc.stdout if not code else proc.stderr).decode().strip()


def commit(cwd, name):
    (cwd / name).write_text(name + "\n")
    git(cwd, "add", name)
    git(cwd, "commit", "-qm", name)
    return git(cwd, "rev-parse", "HEAD")


def departure(cwd, code, **extra):
    """The rows as {id: (status, detail, hint)}. The plain report has the same advice."""
    out = [sp.run([binary, "departure", *args], cwd=cwd, env={**env, **extra}, timeout=30,
                  stdin=sp.DEVNULL, capture_output=True) for args in (("--json",), ())]
    assert [p.returncode for p in out] == [code, code], out
    assert b"marker" not in out[0].stdout and b"push -u" not in out[1].stdout, out
    rows = {c["id"]: (c["status"], c["detail"], c.get("hint", ""))
            for c in json.loads(out[0].stdout)["checks"]}
    for _, _, hint in rows.values():
        assert '"' not in hint and "\\" not in hint, hint
        assert all(line in out[1].stdout.decode() for line in hint.split("\n")), hint
    return rows


def guide(title):
    """The commands of each sh block below this heading."""
    section = GUIDE.split(f"### {title}\n", 1)[1].split("\n#", 1)[0]
    return [block.splitlines() for block in re.findall(r"```sh\n(.*?)```", section, re.S)]


def follow(cwd, lines, code=0, **words):
    """Run commands after replacing the capital words and names of the guide."""
    for line in lines:
        for word, value in words.items():
            line = re.sub(rf"\b{word}\b", str(value), line)
        name, *args = shlex.split(line)
        assert name == "git", line
        found = git(cwd, *args, code=code)
    return found


def printed(cwd, hint, **words):
    """Run the fetch setting of a hint."""
    steps = re.search(r"run (git config --add .*?), then (git fetch \w+)", hint).groups()
    follow(cwd, steps, REMOTE="origin", **words)


def project(name):
    """A server, its author and a function that clones it."""
    git(root, "init", "-q", "--bare", f"{name}.git")
    git(root, "clone", "-q", root / f"{name}.git", name)
    commit(root / name, "base")
    git(root / name, "push", "-q", "origin", "main")

    def clone(copy, *options):
        # A path as address adds rows that say nothing about these alerts.
        git(root, "clone", "-q", *options, (root / f"{name}.git").as_uri(), copy)
        return root / copy
    return root / name, clone


def tags():
    author, clone = project("tagged")
    git(author, "switch", "-qc", "release")
    for name in ("marker-1", "marker-2"):
        commit(author, name)
        git(author, "tag", "-am", name, name)
        git(author, "push", "-q", "origin", name)

    def state(cwd, outside, total=2):
        rows = departure(cwd, 1 if outside else 0)
        status, detail, hint = rows["tags"]
        assert (status, detail) == ("WARNING" if outside else "PASS",
                                    f"{total} total, {outside} outside cached remote branches, "
                                    "0 without a commit"), rows
        # The way out is only for an alert.
        assert ("remote.REMOTE.fetch" in hint) == bool(outside), hint
        return hint

    title = "Tags that are already on the server"
    setting, one, undo = guide(title)
    for source in ("hint", "guide"):
        copy = clone(f"tags-{source}")
        hint = state(copy, 2)
        git(copy, "fetch", "-q", "--tags")
        git(copy, "push", "-q", "origin", "marker-1")
        state(copy, 2)
        if source == "hint":
            printed(copy, hint)
        else:
            follow(copy, setting)
        state(copy, 0)
        git(copy, "fetch", "-q", "--prune")
        state(copy, 0)
        # A new local tag warns until it is pushed.
        git(copy, "switch", "-q", "--detach")
        commit(copy, "local")
        git(copy, "tag", "local")
        git(copy, "switch", "-q", "main")
        state(copy, 1, 3)
        git(copy, "fetch", "-q", "--prune")
        state(copy, 1, 3)
        git(copy, "push", "-q", "origin", "local")
        state(copy, 0, 3)
        git(copy, "push", "-q", "origin", "--delete", "local")
        state(copy, 1, 3)
        git(copy, "tag", "-d", "local")
        # The effects that the guide describes.
        assert "origin/tags/marker-1" in git(copy, "branch", "-r").split()
        assert not git(copy, "push", "--porcelain", "--dry-run").count("tags/")
        git(author, "push", "-q", "origin", "--delete", "marker-2")  # Later than the other.
        git(copy, "fetch", "-q")
        state(copy, 0)
        git(copy, "fetch", "-q", "--prune")
        state(copy, 1)
        assert git(copy, "tag").split() == ["marker-1", "marker-2"]
        git(author, "push", "-q", "origin", "marker-2")
        git(copy, "fetch", "-q")
        state(copy, 0)
        for branch in ("tags", "tags/marker-1"):
            git(author, "push", "-q", "origin", f"main:refs/heads/{branch}")
            git(copy, "fetch", "-q", code=1 if branch == "tags" else 128)
            git(author, "push", "-q", "origin", "--delete", f"refs/heads/{branch}")
        follow(copy, undo)
        assert "tags/" not in git(copy, "branch", "-r")
        state(copy, 2)

    # One tag, until a fetch with pruning.
    copy = clone("tags-one")
    follow(copy, one, TAG="marker-1")
    state(copy, 1)
    git(copy, "fetch", "-q")
    state(copy, 1)
    follow(copy, one, TAG="marker-2")
    state(copy, 0)
    git(copy, "fetch", "-q", "--prune")
    state(copy, 2)
    follow(copy, one, code=128, TAG="absent")
    # The setting for one tag is what the guide advises against.
    git(copy, "config", "--add", "remote.origin.fetch",
        "+refs/tags/absent:refs/remotes/origin/tags/absent")
    git(copy, "fetch", "-q", code=128)
    # A small clone receives every tag. A mirror would send the copies back.
    copy = clone("tags-small", "--depth=1")
    assert not git(copy, "tag")
    follow(copy, setting)
    assert git(copy, "tag").split() == ["marker-1", "marker-2"]
    copy = clone("tags-mirror", "--mirror")
    follow(copy, setting)
    assert "origin/tags/marker-1" in git(copy, "push", "--porcelain", "--dry-run")
    print("ok tags that are already on the server")


with tempfile.TemporaryDirectory(prefix="jalonne-advice-") as home:
    root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=str(root / "config"),
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               XDG_STATE_HOME=str(root / "state"),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    (root / "config").write_text("[init]\n\tdefaultBranch = main\n")
    tags()
