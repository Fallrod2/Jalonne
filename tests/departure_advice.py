"""Follow the printed and documented ways out of departure alerts, as a reader would."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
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


def requests():
    author, clone = project("reviewed")
    text = "upstream is not a branch on the server, it may be a pull or merge request"
    advice = "Do not push a pull or merge request"
    for number in (7, 8):
        git(author, "switch", "-qC", "work", "main")
        commit(author, f"request-{number}")
        for ref in (f"refs/pull/{number}/head", f"refs/merge-requests/{number}/head"):
            git(author, "push", "-q", "origin", f"work:{ref}")

    def review(copy, ref="refs/pull/7/head", *options):
        cwd = clone(copy, *options)
        git(cwd, "fetch", "-q", "origin", f"{ref}:pr-7")
        git(cwd, "config", "branch.pr-7.remote", "origin")
        git(cwd, "config", "branch.pr-7.merge", ref)
        git(cwd, "switch", "-q", "pr-7")
        return cwd

    def current(cwd, code, status, wanted):
        row = departure(cwd, code)["current_branch"]
        assert row[:2] == (status, wanted), row
        assert (advice in row[2]) == (wanted == text), row
        return row[2]

    def others(cwd, code, total, missing=0, followed=0):
        row = departure(cwd, code)["other_branches"]
        wanted = (f"{total} total, 0 ahead or divergent, 0 behind, "
                  f"{missing} without cached upstream")
        wanted += f", {followed} whose upstream is not a branch on the server" if followed else ""
        assert row[:2] == ("UNKNOWN" if code else "PASS", wanted), row
        assert (advice in row[2]) == bool(followed), row
        return row[2]

    title = "Branches that follow a pull or merge request"
    setting, one, finish = guide(title)
    never = "remote configured, but no cached remote branch for the current branch"
    for source, ref in (("hint", "refs/pull/7/head"), ("other", "refs/pull/7/head"),
                        ("guide", "refs/pull/7/head"), ("lab", "refs/merge-requests/7/head")):
        cwd = review(f"review-{source}", ref)
        hint = current(cwd, 2, "UNKNOWN", text)
        git(cwd, "switch", "-q", "main")
        other = others(cwd, 2, 1, followed=1)
        # A branch that was never pushed keeps its own count and text.
        git(cwd, "switch", "-qc", "mine")
        commit(cwd, "mine")
        current(cwd, 2, "UNKNOWN", never)
        others(cwd, 2, 2, followed=1)
        git(cwd, "switch", "-q", "pr-7")
        current(cwd, 2, "UNKNOWN", text)
        others(cwd, 2, 2, missing=1)
        git(cwd, "branch", "-qD", "mine")
        # Git itself suggests a command that publishes the branch.
        assert "git push origin HEAD\n" in git(cwd, "push", "--dry-run", code=128)
        if source in ("hint", "other"):
            printed(cwd, hint if source == "hint" else other)
        elif source == "guide":
            follow(cwd, setting[:1])
            current(cwd, 2, "UNKNOWN",
                    "cached upstream is gone, the branch may have been merged and deleted")
            follow(cwd, setting[1:])
        else:
            value = "+refs/merge-requests/*/head:refs/remotes/origin/mr/*"
            assert f"`{value}`" in GUIDE.split(f"### {title}\n", 1)[1]
            follow(cwd, [setting[0].split("'")[0] + f"'{value}'", *setting[1:]])
        current(cwd, 0, "PASS", "matches cached upstream")
        git(cwd, "fetch", "-q", "--prune")
        current(cwd, 0, "PASS", "matches cached upstream")
        assert {"origin/pr/8", "origin/mr/8"} & set(git(cwd, "branch", "-r").split())
        git(cwd, "switch", "-q", "main")
        others(cwd, 0, 1)
        # Only a branch without commits of its own is deleted without a question.
        git(cwd, "switch", "-q", "pr-7")
        commit(cwd, "own")
        current(cwd, 1, "WARNING", "ahead of cached upstream")
        git(cwd, "switch", "-q", "main")
        git(cwd, "branch", "-d", "pr-7", code=1)
        if source != "lab":
            own = "origin/pr/7..refs/heads/pr-7"
            assert f"`git log {own}`" in GUIDE
            git(cwd, "tag", "pr-7", "origin/main")  # Git shows it for the short name.
            assert git(cwd, "log", "--format=%s", own) == "own"
            git(cwd, "tag", "-d", "pr-7")
        git(cwd, "branch", "-f", "pr-7", "pr-7~1")
        git(cwd, "switch", "-q", "pr-7")
        follow(cwd, finish)
        others(cwd, 0, 0)

    # One request, until a fetch with pruning.
    cwd = review("review-one")
    follow(cwd, one)
    current(cwd, 0, "PASS", "commits on a cached remote branch")
    git(cwd, "fetch", "-q", "--prune")
    current(cwd, 2, "UNKNOWN", text)
    git(cwd, "switch", "-q", "main")
    git(cwd, "branch", "-d", "pr-7", code=1)
    # A new request ref that was never cached, although the settings now include it.
    cwd = review("review-unfetched")
    git(cwd, "config", "remote.fork.url", "https://example.invalid/fork.git")
    git(cwd, "config", "remote.fork.fetch", "+refs/pull/*/head:refs/remotes/fork/pr/*")
    git(cwd, "config", "branch.pr-7.remote", "fork")
    current(cwd, 2, "UNKNOWN", text)
    git(cwd, "switch", "-q", "main")
    others(cwd, 2, 1, followed=1)
    # The upstream can be an address, and no remote needs to be left.
    git(cwd, "config", "branch.pr-7.remote", "https://example.invalid/fork.git")
    others(cwd, 2, 1, followed=1)
    git(cwd, "config", "--remove-section", "remote.fork")
    git(cwd, "config", "--remove-section", "remote.origin")
    git(cwd, "switch", "-q", "pr-7")
    current(cwd, 2, "UNKNOWN", text)
    git(cwd, "switch", "-qc", "pr", "--no-track")
    current(cwd, 2, "UNKNOWN", "no remote configured")
    # A short name or a cached ref written by hand says nothing about a request.
    cwd = clone("review-short")
    git(cwd, "switch", "-qc", "mine")
    commit(cwd, "mine")
    for remote, merge in (("origin", "mine"), ("origin", "r"), ("origin", "refs"), ("origin", ""),
                          (".", "refs/remotes/origin/lost")):
        git(cwd, "config", "branch.mine.remote", remote)
        git(cwd, "config", "branch.mine.merge", merge)
        assert advice not in current(cwd, 2, "UNKNOWN", never), merge
        git(cwd, "switch", "-q", "main")
        others(cwd, 2, 1, missing=1)
        git(cwd, "switch", "-q", "mine")
    # A ref of this repository is on no server, and names must match in full.
    cwd = review("review-local")
    git(cwd, "tag", "base", "main")
    git(cwd, "tag", "topic")
    git(cwd, "branch", "pr")
    for key, value in (("remote", "."), ("merge", "refs/tags/base")):
        git(cwd, "config", f"branch.pr.{key}", value)
    others(cwd, 2, 2, missing=1)
    git(cwd, "switch", "-q", "pr")
    others(cwd, 2, 2, followed=1)

    # Unread settings prove nothing about the first branch, which then has no cause.
    shim = root / "shim/git"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\ncase \" $* \" in *' ^branch'*) exit 128;; esac\n"
                    f"exec '{shutil.which('git')}' \"$@\"\n")
    shim.chmod(0o700)
    git(cwd, "switch", "-q", "main")
    others(cwd, 2, 2, missing=1, followed=1)
    row = departure(cwd, 2, PATH=f"{shim.parent}{os.pathsep}{env['PATH']}")["other_branches"]
    assert row[0] == "UNKNOWN" and row[1].endswith(
        " 2 without cached upstream, cannot read the branch settings"), row

    git(cwd, "switch", "-q", "pr-7")
    row = departure(cwd, 2, PATH=f"{shim.parent}{os.pathsep}{env['PATH']}")["current_branch"]
    assert row[:2] == ("UNKNOWN", "cannot read remotes or cached remote branches"), row

    # One more Git call at most, only when a branch has no other explanation.
    def calls(code):
        trace = root / "trace"
        trace.unlink(missing_ok=True)
        departure(cwd, code, GIT_TRACE2_EVENT=str(trace))
        starts = [e["argv"] for e in map(json.loads, trace.read_text().splitlines())
                  if e["event"] == "start"]
        return len(starts) // 2, sum("^branch" in a or "|branch" in a for s in starts for a in s) // 2

    cwd = clone("review-calls")
    assert calls(0)[1] == 0
    git(cwd, "branch", "same")
    assert calls(0)[1] == 0
    git(cwd, "switch", "-qc", "ahead", "--track", "origin/main")
    commit(cwd, "ahead")
    assert calls(1)[1] == 0
    git(cwd, "switch", "-q", "main")
    git(cwd, "fetch", "-q", "origin", "refs/pull/7/head:pr-0")
    counts = []
    for number in range(1, 9):
        git(cwd, "branch", f"pr-{number}", "pr-0")
        git(cwd, "config", f"branch.pr-{number}.remote", "origin")
        git(cwd, "config", f"branch.pr-{number}.merge", "refs/pull/7/head")
        if number in (1, 8):
            counts.append(calls(2))
    assert counts[0] == counts[1] and counts[0][1] == 1, counts
    print("ok branches that follow a pull or merge request")


def old_branch():
    library, _ = project("library")
    author, clone = project("course")
    address = (root / "library.git").as_uri()
    git(author, "submodule", "--quiet", "add", address, "lib")
    # A url that works only here would add a row. The checkouts keep their own.
    git(author, "config", "-f", ".gitmodules", "submodule.lib.url", "https://example.invalid/lib")
    git(author, "add", ".gitmodules")
    git(author, "commit", "-qm", "library")
    git(author, "push", "-q", "origin", "main")
    title = "Submodule commits that other branches record"
    search, remove = guide(title)
    warning = ("WARNING", "another local branch records a submodule commit on no cached remote branch")

    def state(cwd, code):
        row = departure(cwd, code).get("other_submodules")
        assert (row and row[:2]) == (warning if code else None), row
        if row:  # Both ways out, and a check before the second one.
            push, check, delete = (row[2].index(t) for t in (
                "push the commit", "git diff REMOTE/main COMMIT", "delete BRANCH"))
            assert push < check < delete and "git branch -D" not in row[2], row
        return row and row[2]

    for way in ("push", "delete", "limited", "missing"):
        cwd = clone(f"course-{way}")
        git(cwd, "config", "submodule.lib.url", address)
        git(cwd, "submodule", "--quiet", "update", "--init")
        lib = cwd / "lib"
        if way == "limited":
            git(lib, "remote", "set-branches", "origin", "main")
        git(cwd, "switch", "-qc", f"topic-{way}")
        git(lib, "switch", "-qc", way)
        tip = commit(lib, way)
        git(lib, "push", "-qu", "origin", way)
        git(cwd, "add", "lib")
        git(cwd, "commit", "-qm", way)
        git(cwd, "push", "-qu", "origin", f"topic-{way}")
        # The server squashes the work, except in the last case, and deletes the branch.
        git(library, "pull", "-q", "--ff-only", "origin", "main")
        if way != "missing":
            git(library, "fetch", "-q", "origin", way)
            git(library, "merge", "-q", "--squash", "FETCH_HEAD")
        git(library, "commit", "-q", "--allow-empty", "-m", "squash")
        git(library, "push", "-q", "origin", "main")
        git(library, "push", "-q", "origin", "--delete", way)
        git(cwd, "switch", "-q", "main")
        git(cwd, "pull", "-q", "--ff-only")
        git(cwd, "merge", "-q", "--no-ff", "--no-edit", f"topic-{way}")
        git(lib, "switch", "-q", "main")
        git(lib, "pull", "-q", "--prune")
        git(lib, "update-ref", "-d", f"refs/remotes/origin/{way}")  # Not pruned if limited.
        git(cwd, "add", "lib")
        git(cwd, "commit", "-qm", "library again")
        git(cwd, "push", "-q")
        git(cwd, "tag", f"topic-{way}", "origin/main")  # Git shows it for the short name.
        hint = state(cwd, 1)
        assert ("set-branches" in hint) == (way == "limited"), hint
        words = dict(PATH="lib", ID=tip, BRANCH=f"topic-{way}", NAME="kept")
        found = sp.run(["sh", "-euc", "\n".join(search[:5])], cwd=cwd, env=env, check=True,
                       stdin=sp.DEVNULL, capture_output=True, timeout=30).stdout.decode()
        assert f"topic-{way}\n160000 commit {tip}\tlib\n" in found, found
        assert follow(cwd, search[5:6], **words) == ""
        if way == "push":
            follow(cwd, search[6:], **words)
            state(cwd, 0)
            continue
        difference = follow(cwd, remove[:2], **words)
        assert (f"+{way}" in difference.splitlines()) == (way == "missing"), difference
        # Git deletes the branch in either case, so only the check tells them apart.
        follow(cwd, remove[2:], **words)
        state(cwd, 0)
    print("ok an old branch with a submodule commit")


def copied_refs():
    """A second copy of a ref file, as a synchronized folder leaves it."""
    author, clone = project("synced")
    commit(author, "one")
    git(author, "tag", "v1")
    git(author, "push", "-q", "origin", "main", "v1")
    cwd = clone("synced-copy")
    title = "Second copies of a branch or tag file"
    assert "`ignoring ref with broken name`" in GUIDE
    compare, move = re.findall(r"```sh\n(.*?)```",
                               GUIDE.split(f"### {title}\n", 1)[1].split("\n#", 1)[0], re.S)

    def shell(script):
        return sp.run(["sh", "-euc", script], cwd=cwd, env=env, check=True, stdin=sp.DEVNULL,
                      capture_output=True, timeout=30).stdout.decode().split()

    for row, command, ref in (("tags", "tag", "tags/v1"), ("other_branches", "branch", "heads/side")):
        if command == "branch":
            git(cwd, "branch", "side")
        original = cwd / ".git/refs" / ref
        if not original.exists():  # A clone packs the tags that it receives.
            original.write_text(git(cwd, "rev-parse", f"refs/{ref}") + "\n")
        copy = original.with_name(original.name + " 2")
        shutil.copyfile(original, copy)
        status, detail, hint = departure(cwd, 2)[row]
        assert status == "UNKNOWN" and detail.endswith(", list incomplete"), (status, detail)
        assert f"git {command}:" in hint and "Cannot tell if a tag" not in hint, hint
        assert "keep a copy before you move anything out of .git" in hint, hint
        assert not re.search("delete|remove", hint, re.I), hint
        warning = sp.run(["git", command], cwd=cwd, env=env, check=True, capture_output=True,
                         timeout=30).stderr.decode()
        assert f"ignoring ref with broken name refs/{ref} 2" in warning, warning
        same = shell(compare.replace("refs/tags/v1", f"refs/{ref}"))
        assert len(same) == 2 and same[0] == same[1], same
        shell(move.replace("refs/tags/v1", f"refs/{ref}"))
        assert not copy.exists() and (cwd.parent / f"{original.name} 2").exists()
        departure(cwd, 0)
        (cwd.parent / f"{original.name} 2").unlink()
    print("ok second copies of a branch or tag file")


with tempfile.TemporaryDirectory(prefix="jalonne-advice-") as home:
    root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=str(root / "config"),
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               XDG_STATE_HOME=str(root / "state"),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    (root / "config").write_text("[init]\n\tdefaultBranch = main\n")
    tags()
    requests()
    old_branch()
    copied_refs()
