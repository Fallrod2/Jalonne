"""A cached match with this same repository is never reported as another copy."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout, proc.stderr)
    if args[0] == binary and "departure" in args:
        assert b"private-marker" not in proc.stdout + proc.stderr
    return proc.stdout


def git(*args, cwd=None):
    return run(cwd or repo, "git", "-c", "maintenance.auto=false", *args)


def departure(code, *args, cwd=None):
    report = json.loads(run(cwd or repo, binary, "departure", *args, "--json", code=code))
    assert report["exit_code"] == code
    return {c["id"]: (c["status"], c["detail"]) for c in report["checks"]}


def current(expected, code, cwd=None):
    """expected is own, folder, elsewhere or hosted."""
    status, detail = {
        "own": ("WARNING", "matches only this same repository"),
        "folder": ("PASS", "matches cached upstream"),
        "hosted": ("PASS", "matches cached upstream"),
        "elsewhere": ("PASS", "commits on a cached remote branch"),
    }[expected]
    named = ("--project", "private-marker") if cwd is None else ()
    for extra in ((), named):
        rows = departure(code, *extra, cwd=root if extra else cwd)
        assert rows["current_branch"][0] == status, rows
        assert rows["current_branch"][1].startswith(detail), rows
        assert ("upstream_remote" in rows) == (expected in ("own", "folder")), rows


def sweep(code, local, same):
    row, = json.loads(run(root, binary, "sweep", "--json", code=code))["projects"]
    assert row["status"] == ("CLEAN", "REVIEW", "UNKNOWN")[code], row
    assert row["cached_upstream"] == {"ahead": 0, "behind": 0}
    assert row["upstream_local_path"] is local and row["upstream_same_repository"] is same, row
    assert (row["reason"] is None) == (code < 2)
    plain = run(root, binary, "sweep", code=code)
    assert (b"upstream is this same repository" in plain) == same
    assert (b"upstream is a local path" in plain) == (local and not same)


with tempfile.TemporaryDirectory(prefix="jalonne-same-remote-") as directory:
    root = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

    # Clone a folder, then give the copy the original's name.
    repo = root / "private-marker"
    run(root, "git", "init", "-b", "main", repo)
    git("commit", "--allow-empty", "-m", "base")
    run(root, "git", "clone", repo, "copy")
    repo.rename(root / "old")
    (root / "copy").rename(repo)
    git("commit", "--allow-empty", "-m", "only here")
    run(repo, binary, "pause")
    assert departure(1)["current_branch"][1] == "ahead of cached upstream"
    git("fetch")
    current("own", 1)
    sweep(1, True, True)
    print("ok a renamed copy does not vouch for its own commits")

    # Every spelling of this repository, then other folders, which keep their result.
    (root / "alias").symlink_to(repo)
    (root / "deep" / "er").mkdir(parents=True)
    side = root / "deep" / "er" / "side"
    git("worktree", "add", "--detach", side)
    shutil.copytree(root / "old", root / "old copy")
    encoded = (root / "private-marker").as_uri().replace("marker", "m%61rker")
    addresses = [
        (str(repo), "own"), (f"{repo}/", "own"), (f"{repo}/.git", "own"), (".", "own"),
        ("../private-marker", "own"), ("../alias", "own"), (str(root / "alias"), "own"),
        ("~/private-marker", "own"), (repo.as_uri(), "own"), (f"file://localhost{repo}", "own"),
        (encoded, "own"), (str(side), "own"), (f"{side}/.git", "own"),
        ("../deep/er/side", "own"), (side.as_uri(), "own"),
        # Git resolves this one to the repository when it fetches in the worktree.
        ("../../../private-marker", "own"),
        ("../old", "folder"), (str(root / "old"), "folder"), ((root / "old").as_uri(), "folder"),
        ((root / "old copy").as_uri(), "folder"), (str(root / "absent"), "folder"),
        (str(root / "deep"), "folder"), ("ssh://example.invalid/private-marker", "hosted"),
        ("https://example.invalid/private-marker", "hosted"),
    ]
    for address, expected in addresses:
        git("config", "remote.origin.url", address)
        # The linked worktree itself always needs a review.
        current(expected, 1)
        sweep(expected == "own", expected != "hosted", expected == "own")
    git("config", "remote.origin.url", "https://example.invalid/private-marker")
    git("config", f"url.{root}/.insteadOf", "https://example.invalid/")
    current("own", 1)
    git("config", "--unset", f"url.{root}/.insteadOf")
    print("ok paths, links, file addresses, rewrites and linked worktrees are recognized")

    # In the linked worktree a relative address starts at another directory.
    git("config", "extensions.worktreeConfig", "true")
    git("switch", "-c", "side", cwd=side)
    git("branch", "--set-upstream-to=origin/main", "side")
    for address, expected in (("../private-marker", "own"), ("../../../private-marker", "own"),
                              ("../../../old", "folder"), (str(side), "own")):
        git("config", "remote.origin.url", address)
        current(expected, 1, cwd=side)
        rows = departure(1)
        assert rows["other_branches"][0] == ("WARNING" if expected == "own" else "PASS"), rows
    git("worktree", "remove", side)
    git("branch", "-D", "side")
    print("ok relative addresses are tried from every worktree")

    # An inherited Git directory must not make every folder look like this one.
    env["GIT_DIR"] = str(repo / ".git")
    for address, expected, code in (("../old", "folder", 0), (str(repo), "own", 1)):
        git("config", "remote.origin.url", address)
        current(expected, code, cwd=repo)
    del env["GIT_DIR"]

    # The remote named "." is this repository, even for a ref below refs/remotes/.
    git("config", "branch.main.remote", ".")
    git("config", "branch.main.merge", "refs/remotes/origin/main")
    current("own", 1)
    sweep(1, True, True)
    git("config", "branch.main.remote", "origin")
    git("config", "branch.main.merge", "refs/heads/main")

    # A push updates the cache as well, so its address counts like the fetch address.
    hosted = "https://example.invalid/private-marker"
    git("config", "remote.origin.url", hosted)
    current("hosted", 0)
    for key, value in (("remote.origin.pushurl", str(repo)), ("remote.origin.pushurl", "."),
                       (f"url.{repo}.pushInsteadOf", hosted), ("remote.origin.url", str(repo))):
        git("config", "--add", key, value)
        current("own", 1)
        sweep(1, True, True)
        git("config", "--unset", key, f"^{re.escape(value)}$")
    git("config", "remote.origin.pushurl", str(root / "old"))
    current("folder", 0)
    sweep(0, True, False)
    git("config", "--unset", "remote.origin.pushurl")
    # A marker of git remote -v can be part of the folder name.
    for name in ("odd (fetch)", "odd (push)"):
        (root / name).symlink_to(repo)
        git("config", "remote.origin.url", str(root / name))
        current("own", 1)
        git("config", "remote.origin.partialCloneFilter", "blob:none")
        current("own", 1)
        git("config", "--unset", "remote.origin.partialCloneFilter")
    git("config", "remote.origin.url", str(repo))
    print("ok push addresses and unusual folder names are recognized")

    # Another remote that holds the commits settles it for departure. Sweep only
    # reads the upstream.
    git("remote", "add", "school", "https://example.invalid/school.git")
    current("own", 1)
    git("update-ref", "refs/remotes/school/main", "main")
    current("elsewhere", 0)
    sweep(1, True, True)
    # A second name for this repository settles nothing.
    git("config", "remote.school.url", f"file://localhost{repo}")
    current("own", 1)
    # Neither does a folder inside it, whose own refs Git could never have fetched.
    (repo / "sub").mkdir()
    git("branch", "--unset-upstream")
    for address in ("sub", str(repo / "sub"), (repo / "sub").as_uri()):
        git("config", "remote.school.url", address)
        rows = departure(2)
        assert rows["current_branch"] == ("UNKNOWN", "no usable cached remote upstream"), rows
    git("branch", "--set-upstream-to=origin/main")
    git("config", "remote.school.url", "https://example.invalid/school.git")
    print("ok only a remote elsewhere counts as another copy")

    # A branch that is not checked out has the same problem.
    git("switch", "-c", "dev")
    git("commit", "--allow-empty", "-m", "dev")
    git("fetch")
    git("branch", "--set-upstream-to=origin/dev", "dev")
    git("switch", "main")
    git("branch", "--set-upstream-to=school/main", "main")
    rows = departure(1)
    assert rows["current_branch"] == ("PASS", "matches cached upstream")
    assert rows["other_branches"][0] == "WARNING", rows
    assert rows["other_branches"][1].endswith(", 1 matching only this same repository"), rows
    git("update-ref", "refs/remotes/school/dev", "dev")
    rows = departure(0)
    assert rows["other_branches"][1].endswith(", 1 on a cached remote branch"), rows
    git("update-ref", "-d", "refs/remotes/school/dev")
    print("ok other branches are checked as well")

    # Another remote can write the cached ref as well. Each address is judged alone,
    # so neither its form nor its place in the list matters.
    hosted = "https://example.invalid/private-marker"
    git("branch", "--set-upstream-to=origin/main", "main")
    git("config", "remote.origin.url", hosted)
    git("update-ref", "-d", "refs/remotes/school/main")
    tip = git("rev-parse", "dev").decode().strip()
    git("branch", "-D", "dev")
    (repo / ".git" / "info" / "exclude").write_text("me\nC:/\nsub/\n")
    (repo / "me").symlink_to(repo)
    (repo / "C:").mkdir()
    (repo / "C:" / "x").symlink_to(repo)
    for name in ("backup", "zme"):
        git("config", f"remote.{name}.fetch", "+refs/heads/*:refs/remotes/origin/*")
        for address in (".", "./", "me", "me/", "./C:/x", "../private-marker", repo.as_uri()):
            git("config", f"remote.{name}.url", address)
            git("fetch", name)
            current("own", 1)
            sweep(1, True, True)
        for address in ("..", "sub"):
            git("config", f"remote.{name}.url", address)
            current("folder", 0)
            sweep(0, True, False)
        # Git for Windows writes a folder like this. Git here never reads C:/x, so
        # that it leads back to this repository is not recognized.
        for address in ("C:/x", "C:\\x", "z:/", "z:\\private-marker/x"):
            git("config", f"remote.{name}.url", address)
            current("folder", 0)
            sweep(0, True, False)
        # Git takes the text before such a colon for a host.
        for address in ("C:x", "file:me", "file:/me", "host.invalid:me"):
            git("config", f"remote.{name}.url", address)
            current("hosted", 0)
            sweep(0, False, False)
        # Without an address, nobody knows where the commits came from.
        git("config", "--unset", f"remote.{name}.url")
        rows = departure(2)
        assert rows["current_branch"][0] == "PASS", rows
        assert rows["upstream_remote"][0] == "UNKNOWN", rows
        row, = json.loads(run(root, binary, "sweep", "--json", code=2))["projects"]
        assert row["status"] == "UNKNOWN" and row["upstream_same_repository"] is None, row
        git("config", "--remove-section", f"remote.{name}")
    # This repository outweighs a remote that cannot be judged, on either side of it
    # and when the branch tracks that remote. Both commands agree.
    for unreadable, own in (("old", "zme"), ("zme", "old")):
        for name in (unreadable, own):
            git("config", f"remote.{name}.fetch", "+refs/heads/*:refs/remotes/origin/*")
        git("config", f"remote.{own}.url", str(repo))
        for tracked in ("origin", unreadable):
            git("config", "branch.main.remote", tracked)
            current("own", 1)
            sweep(1, True, True)
        git("config", "branch.main.remote", "origin")
        for name in (unreadable, own):
            git("config", "--remove-section", f"remote.{name}")
    print("ok this repository outweighs a remote without an address")

    git("branch", "dev", tip)
    git("branch", "--set-upstream-to=origin/dev", "dev")
    git("update-ref", "refs/remotes/school/main", "main")
    git("branch", "--set-upstream-to=school/main", "main")
    print("ok slash-free and missing addresses of other remotes are judged one by one")

    # The number of Git processes follows the remotes, not the branches.
    wrapper, log = root / "bin" / "git", root / "calls"
    wrapper.parent.mkdir()
    wrapper.write_text(f"#!/bin/sh\necho >> '{log}'\nexec '{shutil.which('git')}' \"$@\"\n")
    wrapper.chmod(0o700)

    def calls(address, code):
        git("config", "remote.origin.url", address)
        log.write_text("")
        saved, env["PATH"] = env["PATH"], f"{wrapper.parent}{os.pathsep}{env['PATH']}"
        rows = departure(code)
        env["PATH"] = saved
        return log.read_text().count("\n"), rows

    # An address elsewhere asks for no closer look.
    before = calls(hosted, 0)[0]
    git("remote", "add", "extra", "host.invalid:extra.git")
    git("config", "remote.extra.fetch", "+refs/heads/*:refs/remotes/origin/*")
    assert before == calls(hosted, 0)[0] > 0
    git("config", "--remove-section", "remote.extra")
    print("ok hosted remotes need no more Git processes")

    # A Git failure during the comparison is no evidence of another copy.
    plain = wrapper.read_text()
    git("config", "remote.origin.url", "../private-marker")
    git("worktree", "add", "--detach", side)
    for command in ("*' remote -v'", "*' --git-dir=. '*--git-common-dir",
                    "*' worktree list --porcelain -z'"):
        git("config", "remote.origin.url", "../../../private-marker" if "list" in command else repo)
        wrapper.write_text(plain.replace("exec ", f'case "$*" in {command}) kill -9 $$;; esac\nexec '))
        for branch in ("main", "dev"):
            git("switch", branch)
            git("branch", "--set-upstream-to=origin/main", "main")
            saved, env["PATH"] = env["PATH"], f"{wrapper.parent}{os.pathsep}{env['PATH']}"
            rows = departure(2)
            sweep_row, = json.loads(run(root, binary, "sweep", "--json", code=2))["projects"]
            env["PATH"] = saved
            assert rows["current_branch"][0] != "PASS" or rows["upstream_remote"][0] == "UNKNOWN", rows
            assert rows["other_branches"][0] == "UNKNOWN", rows
            assert "remotes not compared" in rows["other_branches"][1], rows
            assert sweep_row["status"] == "UNKNOWN", sweep_row
    wrapper.write_text(plain)
    git("switch", "main")
    git("branch", "--set-upstream-to=school/main", "main")
    git("worktree", "remove", side)
    print("ok a failed comparison is unknown")

    # Git ends that query with an error or cuts its reply. The files of the folder
    # still tell whether it is this repository.
    def spoiled(pattern, action):
        wrapper.write_text(plain.replace("exec ", f'case " $*" in {pattern}) {action};; esac\nexec '))

    query, path = "*' --git-dir=. --work-tree=. '*", env["PATH"]
    cut = f"printf %s \"$('{shutil.which('git')}' \"$@\")\"; exit 0"
    faults = ("exit 1", "exit 128", "exit 0", cut)
    git("branch", "--set-upstream-to=origin/main", "main")
    git("branch", "--no-track", "alone", "main")
    git("config", "branch.alone.remote", "origin")
    git("config", "branch.alone.merge", "refs/heads/main")
    school = git("rev-parse", "refs/remotes/school/main").decode().strip()
    git("update-ref", "-d", "refs/remotes/school/main")
    git("worktree", "add", "--detach", side)
    # Git tries plain before plain.git, and plain is no repository.
    (root / "plain").mkdir()
    (root / "plain.git").symlink_to(repo / ".git")
    (root / "hollow").mkdir()
    (root / "hollow" / "HEAD").write_text("ref: refs/heads/main\n")
    (root / "hollow.git").symlink_to(repo / ".git")
    env["PATH"] = f"{wrapper.parent}{os.pathsep}{path}"
    for action in faults:
        spoiled(query, action)
        addresses = [repo, side, root / "plain", root / "hollow"]
        if action == "exit 128":
            addresses += [f"{repo}/.git", ".", "../alias", repo.as_uri(), f"{side}/.git",
                          "../deep/er/side", "../../../private-marker"]
        for address in addresses:
            git("config", "remote.origin.url", str(address))
            current("own", 1)
            assert departure(1)["other_branches"][1].endswith(
                ", 2 matching only this same repository"), action
            sweep(1, True, True)
        git("config", "remote.origin.url", hosted)
        git("config", "remote.origin.pushurl", str(repo))
        current("own", 1)
        sweep(1, True, True)
        git("config", "--unset", "remote.origin.pushurl")
    # In the linked worktree as well.
    git("config", "remote.origin.url", str(repo))
    git("switch", "--ignore-other-worktrees", "alone", cwd=side)
    current("own", 1, cwd=side)
    git("switch", "--detach", cwd=side)
    # A cut reply about a folder inside it is no evidence of another repository.
    git("switch", "alone")
    git("branch", "--unset-upstream")
    git("config", "remote.school.url", str(repo / "sub"))
    git("update-ref", "refs/remotes/school/main", "main")
    for pattern in ("*'/sub rev-parse --path-format=absolute --git-common-dir'",
                    "*' -C . rev-parse --path-format=absolute --git-common-dir'"):
        spoiled(pattern, cut)
        assert departure(2)["current_branch"][0] == "UNKNOWN", pattern
    git("update-ref", "-d", "refs/remotes/school/main")
    git("config", "remote.school.url", "https://example.invalid/school.git")
    git("switch", "main")
    git("branch", "--set-upstream-to=origin/main", "alone")
    # When Git does not name this repository either, nothing decides.
    for action in faults:
        spoiled("*' rev-parse --path-format=absolute --git-common-dir'", action)
        rows = departure(2)
        assert rows["upstream_remote"][0] == rows["other_branches"][0] == "UNKNOWN", rows
        row, = json.loads(run(root, binary, "sweep", "--json", code=2))["projects"]
        assert row["status"] == "UNKNOWN" and row["upstream_same_repository"] is None, row
    env["PATH"] = path
    git("worktree", "remove", side)
    print("ok this repository is recognized although Git refuses the comparison")

    # Another repository that Git refuses to open stays another folder on purpose.
    refused = root / "refused"
    run(root, "git", "init", "--bare", refused)
    run(refused, "git", "config", "core.repositoryFormatVersion", "99")
    linked = root / "peer"
    run(root / "old", "git", "worktree", "add", "--detach", linked)
    marker = root / "old" / ".git" / "worktrees" / "peer" / "commondir"
    git("config", "remote.origin.url", str(refused))
    current("folder", 0)
    sweep(0, True, False)
    env["PATH"] = f"{wrapper.parent}{os.pathsep}{path}"
    for action in faults:
        spoiled(query, action)
        for address in (refused, root / "old", linked):
            git("config", "remote.origin.url", str(address))
            current("folder", 0)
            sweep(0, True, False)
    # The file that names its common directory is damaged, so nothing decides.
    kept = marker.read_bytes()
    for damage in (b"", b"\n", b"../..\0", b"x" * 5000):
        marker.write_bytes(damage)
        assert departure(2)["upstream_remote"][0] == "UNKNOWN", damage
    marker.write_bytes(kept)
    env["PATH"] = path
    wrapper.write_text(plain)
    git("config", "remote.origin.url", str(root / "absent"))
    git("branch", "-D", "alone")
    git("update-ref", "refs/remotes/school/main", school)
    git("branch", "--set-upstream-to=school/main", "main")
    print("ok another repository that Git refuses is another folder")

    own, folder = (repo, 1), (root / "old", 0)
    before = [calls(*case)[0] for case in (own, folder)]
    dev = git("rev-parse", "dev").decode().strip()
    refs = "".join(f"create refs/heads/n{i} {dev}\n" for i in range(200))
    sp.run(["git", "update-ref", "--stdin"], input=refs.encode(), cwd=repo, env=env,
           check=True, timeout=30)
    with (repo / ".git" / "config").open("a") as config:
        for i in range(200):
            config.write(f'[branch "n{i}"]\n\tremote = origin\n\tmerge = refs/heads/dev\n')
    after, rows = calls(*own)
    assert rows["other_branches"][1].endswith(", 201 matching only this same repository"), rows
    assert before[0] == after > 0, (before, after)
    after, rows = calls(*folder)
    assert rows["other_remotes"][1].startswith("201 only on a local path"), rows
    assert before[1] == after > 0, (before, after)
    print("ok 200 more branches need no more Git processes")
