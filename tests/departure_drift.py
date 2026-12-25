"""Behind-only branches warn, and each kind of mid-inspection change is UNKNOWN."""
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


def git(cwd, *args):
    proc = sp.run([real_git, "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  stdin=sp.DEVNULL, check=True, capture_output=True, timeout=15)
    return proc.stdout.decode().rstrip()


def departure(cwd, code, **overrides):
    proc = sp.run([binary, "departure", "--json"], cwd=cwd, env={**env, **overrides},
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    for marker in (b"private-", os.fsencode(root)):
        assert marker not in proc.stdout + proc.stderr
    assert not proc.stderr
    report = json.loads(proc.stdout)
    assert proc.returncode == report["exit_code"] == code, report
    return {item["id"]: item["status"] for item in report["checks"]}


def alerts(checks):
    return {key: state for key, state in checks.items() if state not in ("PASS", "SKIPPED")}


def clone(name):
    repo = root / f"private-{name}"
    git(root, "clone", remote, repo)
    assert not alerts(departure(repo, 0))
    return repo


def child_commit(repo):
    """Return an unreferenced child of HEAD with the same tree."""
    return git(repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "private-child")


def observed(repo):
    return (git(repo, "symbolic-ref", "--short", "HEAD"), git(repo, "rev-parse", "HEAD"),
            git(repo, "status", "--porcelain"))


with tempfile.TemporaryDirectory(prefix="jalonne-departure-drift-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "private-remote.git"
    git(root, "init", "-b", "main", seed)
    (seed / "private-tracked").write_text("base\n")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "private-base")
    git(seed, "commit", "--allow-empty", "-m", "private-next")
    git(root, "clone", "--bare", seed, remote)

    repo = clone("behind")
    git(repo, "update-ref", "refs/remotes/origin/main", child_commit(repo))
    assert alerts(departure(repo, 1)) == {"current_branch": "WARNING"}
    print("ok departure warns when the current branch is behind its cached upstream")

    repo = clone("older")
    git(repo, "branch", "private-older", "HEAD~1")
    git(repo, "branch", "--set-upstream-to=origin/main", "private-older")
    assert alerts(departure(repo, 1)) == {"other_branches": "WARNING"}
    print("ok departure warns when another branch is only behind")

    # The worktree query runs between the two snapshots. The shim changes the
    # repository there, or makes the second snapshot fail at its first query.
    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    changed = root / "change-complete"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "from pathlib import Path\n"
        "import subprocess\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        f"changed = Path({str(changed)!r})\n"
        "kind = os.environ.get('DRIFT')\n"
        "def git(*args):\n"
        "    subprocess.run([real, *args], check=True, stdout=subprocess.DEVNULL)\n"
        "if kind == 'final' and changed.exists() and '--show-toplevel' in sys.argv:\n"
        "    raise SystemExit(128)\n"
        "if kind and 'worktree' in sys.argv and 'list' in sys.argv and not changed.exists():\n"
        "    if kind == 'staged':\n"
        "        Path('private-staged').write_text('new')\n"
        "        git('add', 'private-staged')\n"
        "    elif kind == 'modified':\n"
        "        Path('private-tracked').write_text('private-edit')\n"
        "    elif kind == 'untracked':\n"
        "        Path('private-new').write_text('new')\n"
        "    elif kind == 'branch':\n"
        "        git('symbolic-ref', 'HEAD', 'refs/heads/private-twin')\n"
        "    elif kind == 'head':\n"
        "        git('update-ref', 'refs/heads/main', os.environ['NEXT_HEAD'])\n"
        "    changed.touch()\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    wrapped = str(wrapper_dir) + os.pathsep + env["PATH"]

    for kind in ("staged", "modified", "untracked", "branch", "head", "final"):
        repo = clone(kind)
        git(repo, "branch", "private-twin", "origin/main")
        following = child_commit(repo)
        head = git(repo, "rev-parse", "HEAD")
        checks = departure(repo, 2, PATH=wrapped, DRIFT=kind, NEXT_HEAD=following)
        assert alerts(checks) == {"snapshot": "UNKNOWN"}, (kind, checks)
        # Exactly the named field moved.
        assert changed.exists(), kind
        assert observed(repo) == (
            "private-twin" if kind == "branch" else "main",
            following if kind == "head" else head,
            {"staged": "A  private-staged", "modified": " M private-tracked",
             "untracked": "?? private-new"}.get(kind, ""),
        ), (kind, observed(repo))
        changed.unlink()
        print("ok departure reports snapshot UNKNOWN after drift:", kind)

    # Another shim acts once, right after Git listed the branches or the tags.
    shim, calls = root / "shim", root / "calls"
    shim.mkdir()
    (shim / "git").write_text(
        f"#!/bin/sh\n'{real_git}' \"$@\"\nresult=$?\necho \"$*\" >> '{calls}'\n"
        f"case \"$*\" in *for-each-ref*\"$AFTER\")\n    [ -e '{changed}' ] || {{ : > '{changed}'\n"
        f"        env -i /bin/sh -e '{shim}/action' > /dev/null 2>&1 || : > '{shim}/failed'; }} ;;\n"
        "esac\nexit $result\n")
    (shim / "git").chmod(0o700)
    exports = "".join(f"export {key}='{value}'\n" for key, value in env.items())

    def details(repo, code, **overrides):
        proc = sp.run([binary, "departure", "--json"], cwd=repo, env={**env, **overrides},
                      stdin=sp.DEVNULL, capture_output=True, timeout=30)
        report = json.loads(proc.stdout)
        assert proc.returncode == code and not proc.stderr, (report, proc.stderr)
        return {item["id"]: (item["status"], item["detail"]) for item in report["checks"]}

    def during(repo, code, after, action):
        (shim / "action").write_text(f"{exports}cd '{repo}'\n{action}\n")
        calls.write_text("")
        found = details(repo, code, AFTER=after,
                        PATH=str(shim) + os.pathsep + env["PATH"])
        assert changed.exists() and not (shim / "failed").exists(), action
        changed.unlink()
        return found

    def lists(kind):
        return sum("for-each-ref" in line and line.endswith(kind)
                   for line in calls.read_text().splitlines())

    AMEND = "git commit --allow-empty --amend -m private-again"
    repo = clone("rewritten")
    git(repo, "branch", "--no-track", "private-topic", child_commit(repo))
    # Without an upstream, then with one.
    for code, state in ((2, "UNKNOWN"), (1, "WARNING")):
        before = details(repo, code)
        assert before["other_branches"][0] == state, before
        for action in (f"git switch private-topic\n{AMEND}\ngit switch main",
                       "git branch -f private-topic $(git commit-tree HEAD^{tree} -p HEAD "
                       "-m private-moved)"):
            assert during(repo, code, "refs/heads", action) == before, action
            assert details(repo, code) == before
        git(repo, "branch", "--set-upstream-to=origin/main", "private-topic")
    print("ok departure judges the listed commit of a branch that is rewritten meanwhile")

    git(repo, "worktree", "add", root / "private-linked", "private-topic")
    before = details(repo, 1)
    assert before["other_branches"][0] == before["worktrees"][0] == "WARNING", before
    assert during(repo, 1, "refs/heads", f"cd ../private-linked\n{AMEND}") == before
    print("ok departure judges the listed commit of a branch amended in a linked worktree")

    repo = clone("retagged")
    git(repo, "tag", "private-tag", child_commit(repo))
    before = details(repo, 1)
    assert before["tags"][0] == "WARNING", before
    assert during(repo, 1, "refs/tags", "git tag -f private-tag $(git commit-tree HEAD^{tree} "
                  "-p HEAD -m private-moved)") == before
    print("ok departure judges the listed commit of a tag that is moved meanwhile")

    # More tips than one pipe holds, so that Git is asked several times.
    repo = clone("many")
    count = 2000
    head = git(repo, "rev-parse", "HEAD")
    stream = "".join(f"commit refs/heads/private-{i:04}\ncommitter F <f@example.invalid> "
                     f"{1700000000 + i} +0000\ndata 0\nfrom {head}\n\n" for i in range(count))
    sp.run([real_git, "fast-import", "--quiet"], cwd=repo, env=env, input=stream.encode(),
           check=True, capture_output=True, timeout=30)
    git(repo, "pack-refs", "--all")
    packed = repo / ".git/packed-refs"
    kept = packed.read_text()
    tips = sorted(line for line in kept.splitlines() if " refs/heads/private-" in line)
    for unpublished in (0, 1, count):
        extra = "".join(line.replace(" refs/heads/", " refs/remotes/origin/") + "\n"
                        for line in tips[:count - unpublished])
        extra += "".join(line.replace(" refs/heads/", " refs/tags/") + "\n" for line in tips)
        # Git needs the sorted order that the header promises.
        lines = kept.splitlines()[1:] + extra.splitlines()
        packed.write_text("# pack-refs with: peeled fully-peeled sorted \n" + "".join(
            line + "\n" for line in sorted(lines, key=lambda line: line.split(" ", 1)[1])))
        found = details(repo, 2 if unpublished else 0)
        state = "WARNING" if unpublished else "PASS"
        assert found["tags"] == (state, f"{count} total, {unpublished} outside cached remote "
                                 "branches, 0 without a commit"), found["tags"]
        assert found["other_branches"][0] == ("UNKNOWN" if unpublished else "PASS"), found
        assert f" {unpublished} without cached upstream" in found["other_branches"][1], found
    print("ok departure compares every tip when they do not fit in one pipe")

    repo = clone("fetched")
    git(repo, "branch", "--no-track", "private-same")
    mate = clone("mate")
    before = details(repo, 0)
    git(mate, "switch", "-c", "private-side")
    git(mate, "commit", "--allow-empty", "-m", "private-side")
    git(mate, "tag", "private-first")
    git(mate, "push", "origin", "private-side", "private-first")
    # The tags are listed later, so the new one counts.
    found = during(repo, 0, "refs/heads", "git fetch")
    assert found["tags"][0] == "PASS" and found["tags"][1].startswith("1 total, 0 outside"), found
    assert {**found, "tags": before["tags"]} == before, found
    print("ok a fetch during the check changes no verdict")

    # A ref created after Git listed the others is no damaged one.
    git(mate, "tag", "private-late")
    git(mate, "push", "origin", "private-late")
    found = during(repo, 0, "refs/tags", "git fetch origin tag private-late")
    assert found["tags"] == ("PASS", "2 total, 0 outside cached remote branches, "
                             "0 without a commit"), found
    assert lists("refs/tags") == 2
    # It can hold the only copy of a commit, so it is judged too.
    orphan = "$(git commit-tree HEAD^{tree} -p HEAD -m private-new)"
    found = during(repo, 1, "refs/tags", f"git tag private-new {orphan}")
    assert found["tags"] == ("WARNING", "3 total, 1 outside cached remote branches, "
                             "0 without a commit"), found
    git(repo, "tag", "-d", "private-new")
    found = during(repo, 0, "refs/heads", "git branch --no-track private-dir/new")
    assert found["other_branches"][0] == "PASS", found
    assert found["other_branches"][1].startswith("2 total, "), found
    assert lists("refs/heads") == 2
    found = during(repo, 2, "refs/heads", f"git branch private-new {orphan}")
    assert "1 without cached upstream" in found["other_branches"][1], found
    assert "list incomplete" not in found["other_branches"][1], found
    git(repo, "branch", "-D", "private-new")
    print("ok a ref created during the check is judged like the others")

    # No second list when the first is complete, and no third.
    during(repo, 0, "refs/tags", ":")
    assert lists("refs/tags") == lists("refs/heads") == 1
    refs = repo / ".git/refs"
    for kind, row in (("heads", "other_branches"), ("tags", "tags")):
        damaged = refs / kind / "private-damaged"
        for content in ("", "garbage\n"):
            for action in (f"printf '{content}' > '{damaged}'", ":"):
                found = during(repo, 2, f"refs/{kind}", action)
                assert found[row][0] == "UNKNOWN", found
                assert found[row][1].endswith(", list incomplete"), found
                # Git warns about a ref that was damaged before, so the first list settles it.
                assert lists(f"refs/{kind}") == (1 if action == ":" else 2), action
                # A valid ref beside it changes nothing.
                found = during(repo, 2, f"refs/{kind}",
                               f"git update-ref refs/{kind}/private-valid HEAD")
                assert found[row][1].endswith(", list incomplete"), found
                git(repo, "update-ref", "-d", f"refs/{kind}/private-valid")
            damaged.unlink()
        damaged.symlink_to("private-nowhere")
        found = during(repo, 2, f"refs/{kind}", ":")
        assert found[row][1].endswith(", list incomplete"), found
        damaged.unlink()
        if os.geteuid():
            damaged.mkdir()
            (damaged / "ref").write_text(git(repo, "rev-parse", "HEAD") + "\n")
            damaged.chmod(0)
            found = during(repo, 2, f"refs/{kind}", ":")
            damaged.chmod(0o700)
            assert found[row][0] == "UNKNOWN", found
            (damaged / "ref").unlink()
            damaged.rmdir()
    print("ok a damaged ref still makes the list incomplete")
