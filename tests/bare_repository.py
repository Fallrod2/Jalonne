"""A bare repository is used only when selected explicitly. No network is used."""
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


def git(cwd, *args):
    result = sp.run(["git", "-c", "maintenance.auto=false", "-c", "protocol.file.allow=always",
                     *map(str, args)], env=env, cwd=cwd, check=True, capture_output=True,
                    text=True, timeout=15)
    return result.stdout.strip()


def run(cwd, *args, **extra):
    return sp.run([binary, *map(str, args)], env=dict(env, **extra), cwd=cwd, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)


def report(cwd, code, *args, **extra):
    result = run(cwd, *args, "--json", **extra)
    assert result.returncode == code and not result.stderr, (cwd, args, result)
    return {c["id"]: c["status"] for c in json.loads(result.stdout)["checks"]}


with tempfile.TemporaryDirectory(prefix="jalonne-bare-") as directory:
    tmp = Path(directory).resolve()
    state, marker = tmp / "state", tmp / "marker"
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), XDG_STATE_HOME=str(state), LC_ALL="C",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")

    # A clone with a tracked folder that has the layout of a Git directory.
    seed, course, clone = tmp / "seed", tmp / "course", tmp / "clone"
    git(tmp, "init", "-b", "main", seed)
    (seed / "note").write_text("ok\n")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "seed")
    git(seed, "update-ref", "refs/remotes/origin/main", "HEAD")
    for key, value in (("remote.origin.url", "../server"),
                       ("remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*"),
                       ("remote.origin.uploadpack", f"echo ran >>'{marker}'; git-upload-pack"),
                       ("branch.main.remote", "origin"), ("branch.main.merge", "refs/heads/main"),
                       ("core.worktree", "."), ("core.excludesFile", ".x")):
        git(seed, "config", key, value)
    git(tmp, "init", "-b", "main", course)
    (course / "Makefile").write_text("all:\n")
    for name in ("starter", "server"):
        for part in ("objects", "refs"):
            shutil.copytree(seed / ".git" / part, course / name / part)
        for keep in ("refs/tags/keep", "objects/info/keep", "objects/pack/keep"):
            (course / name / keep).touch()
        shutil.copy(seed / ".git/HEAD", course / name)
    for part in (".git/config", ".git/index", "note"):
        shutil.copy(seed / part, course / "starter")
    (course / "starter/.x").write_text("*\n")
    git(course, "add", "-f", ".")
    git(course, "commit", "-m", "start")
    git(tmp, "clone", course, clone)
    with (clone / "Makefile").open("a") as file:
        file.write("# edit\n")
    folder = clone / "starter"
    # Control: with its defaults, Git selects the folder and not the clone.
    assert git(folder, "rev-parse", "--show-toplevel") == str(folder)
    allow = tmp / "allow"
    allow.write_text("[safe]\n\tbareRepository = all\n")
    for extra in ({}, {"GIT_CONFIG_GLOBAL": str(allow)},
                  {"GIT_CONFIG_NOSYSTEM": "0", "GIT_CONFIG_SYSTEM": str(allow)},
                  {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.bareRepository",
                   "GIT_CONFIG_VALUE_0": "all"},
                  {"GIT_CONFIG_PARAMETERS": "'safe.bareRepository'='all'"}):
        assert report(folder, 2, "departure", **extra)["repository"] == "UNKNOWN", extra
        assert report(folder, 2, "receipt", **extra) == {"repository": "UNKNOWN"}, extra
        assert report(folder, 2, "doctor", **extra)["worktree"] == "UNKNOWN", extra
        assert run(folder, "pause", **extra).returncode == 2, extra
        assert not state.exists() and not marker.exists(), extra
    rules = tmp / "rules"
    rules.write_text("jarvis-spec 1\nrequire note\n")
    for cwd in (folder, folder / "refs"):
        assert report(cwd, 2, "departure")["repository"] == "UNKNOWN", cwd
        assert report(cwd, 2, "receipt", "--spec", rules) == {"repository": "UNKNOWN"}, cwd
        assert report(cwd, 2, "spec", "check", rules)["commit"] == "UNKNOWN", cwd
        assert run(cwd, "dashboard", "--json").returncode == 2, cwd
        assert run(cwd, "resume").returncode == 1 and not state.exists(), cwd
    assert report(clone, 1, "departure")["modified"] == "WARNING"
    # A saved project needs its own .git, also when another command names it.
    project = tmp / "project"
    git(tmp, "clone", clone, project)
    assert run(project, "pause").returncode == 0 and run(tmp, "sweep").returncode == 0
    shutil.copytree(clone / "starter", project, dirs_exist_ok=True)
    (project / ".git").rename(tmp / "kept")
    assert git(project, "rev-parse", "--show-toplevel") == str(project)  # Control.
    assert run(tmp, "sweep").returncode == 2
    assert report(tmp, 2, "departure", "--project", "project")["repository"] == "UNKNOWN"
    assert run(tmp, "resume", "--project", "project").returncode == 1
    assert run(project, "pause").returncode == 2 and not marker.exists()
    assert run(tmp, "forget", "--project", "project").returncode == 0
    print("ok a tracked folder is not taken for the repository")

    # A bare repository can still be named, and still works as a local remote.
    work, bare = tmp / "work", tmp / "server.git"
    git(tmp, "clone", "--bare", seed, bare)
    assert report(bare, 2, "spec", "check", rules)["commit"] == "UNKNOWN"
    assert report(bare, 0, "spec", "check", rules, GIT_DIR=".")["required_file"] == "PASS"
    assert report(tmp, 0, "spec", "check", rules, GIT_DIR=str(bare))["required_file"] == "PASS"
    git(tmp, "clone", bare, work)
    (work / "sub").mkdir()
    linked, bare_linked = tmp / "linked", tmp / "bare linked"
    git(work, "worktree", "add", "-b", "side", linked, "origin/main")
    git(bare, "worktree", "add", "-b", "other", bare_linked)
    git(tmp, "clone", "--bare", seed, tmp / "module.git")
    git(work, "submodule", "add", tmp / "module.git", "module")
    git(work, "commit", "-m", "module")
    git(work, "push")
    module = work / "module"
    for cwd in (work, work / "sub", linked, module):
        # Elsewhere the local submodule url or the other branch is a warning.
        checks = report(cwd, 0 if cwd == module else 1, "receipt", "--branch", "main")
        assert checks["repository"] == checks["remote_commit"] == "PASS", cwd
        assert run(cwd, "pause").returncode == 0, cwd
        assert report(cwd, 0, "spec", "check", rules)["required_file"] == "PASS", cwd
    assert report(module, 0, "departure")["modified"] == "PASS"
    assert report(bare_linked, 2, "departure")["modified"] == "PASS"
    for cwd in (bare_linked, work / ".git", work / ".git/refs", work / ".git/modules/module",
                work / ".git/worktrees/linked"):
        assert report(cwd, 0, "spec", "check", rules)["required_file"] == "PASS", cwd
    git(tmp, "clone", "--bare", seed, work / ".git/.bare")
    assert report(work / ".git/.bare", 2, "spec", "check", rules)["commit"] == "UNKNOWN"
    assert report(work / ".git/.bare", 0, "spec", "check", rules, GIT_DIR=".")["commit"] == "PASS"
    assert run(tmp, "sweep").returncode in (0, 1)
    print("ok explicit, linked, submodule and .git selections are unchanged")

    # Inside a bare layout, say how to name it. Only plain file evidence counts.
    hint = b"  hint: bare repository layout, name it with GIT_DIR only if you trust it\n"
    refused = b"  hint: Git cannot open this repository, run j doctor\n"
    blame = "Git cannot open repo, see git status if trusted"
    named = "bare repository layout, name it with GIT_DIR only if you trust it"

    def worktree(cwd, code, **extra):
        result = run(cwd, "doctor", "--json", **extra)
        assert result.returncode == code and not result.stderr, (cwd, result)
        row = next(c for c in json.loads(result.stdout)["checks"] if c["id"] == "worktree")
        return row["status"], row["detail"]

    def spec(cwd):
        result = run(cwd, "spec", "check", rules)
        assert result.returncode == 2 and not result.stderr, (cwd, result)
        assert b"hint" not in run(cwd, "spec", "check", rules, "--json").stdout
        return result.stdout

    def board(cwd, code):
        result = run(cwd, "dashboard", "--json")
        assert result.returncode == code, (cwd, result)
        assert json.loads(result.stdout)["repository_unreadable"] == (code == 2), (cwd, result)
        text = run(cwd, "dashboard")
        assert text.returncode == code and not text.stderr, (cwd, text)
        return text.stdout

    lab = tmp / "lab"
    lab.mkdir()
    git(lab, "clone", "--bare", bare, ".bare")
    (lab / ".git").write_text("gitdir: ./.bare\n")
    store = lab / ".bare"
    assert board(lab, 0) and worktree(lab, 0)[0] == "SKIPPED"
    for cwd in (bare, bare / "refs"):
        assert hint in spec(cwd), cwd
        assert worktree(cwd, 0)[0] == "SKIPPED", cwd
        board(cwd, 0)
    for cwd in (store, store / "refs"):
        assert hint in spec(cwd), cwd
        assert worktree(cwd, 2) == ("UNKNOWN", named), cwd
        assert b"name it with GIT_DIR." in board(cwd, 2), cwd
    assert report(store, 0, "spec", "check", rules, GIT_DIR=".")["required_file"] == "PASS"
    # A committed folder gets the same words, which never call it safe.
    assert hint in spec(folder) and worktree(folder, 2) == ("UNKNOWN", named)
    assert not marker.exists()
    # The configuration is not read: the message holds when it is damaged.
    config = (store / "config").read_bytes()
    (store / "config").write_text("[broken\n")
    assert hint in spec(store) and worktree(store, 2) == ("UNKNOWN", named)
    (store / "config").write_bytes(config)
    # Without the files of a repository, the message and the exit code stay.
    for name, damage in (("HEAD", "garbage\n"), ("HEAD", None), ("objects", None),
                         ("refs", None)):
        (store / name).rename(tmp / "aside")
        if damage:
            (store / name).write_text(damage)
        assert refused in spec(store), (name, damage)
        assert worktree(store, 2) == ("UNKNOWN", blame), (name, damage)
        assert b"GIT_DIR" not in board(store, 2), (name, damage)
        (tmp / "aside").replace(store / name)
    # Git opens a .git directory by itself, so its failure has another cause.
    (work / ".git/config").write_text("[broken\n")
    for cwd in (work, work / ".git", work / ".git/refs"):
        assert hint not in spec(cwd), cwd
        assert worktree(cwd, 2) == ("UNKNOWN", blame), cwd
    print("ok a bare layout is named with GIT_DIR, damaged folders keep their message")

    # Git records a linked worktree as it was typed, which can be another spelling.
    disk, typed, extra = tmp / "Dev/lab", tmp / "dev/lab", tmp / "extra"
    hub, main = disk / ".bare", disk / "main"
    disk.mkdir(parents=True)
    git(disk, "clone", "--bare", tmp / "module.git", hub)
    git(hub, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    git(hub, "fetch", "origin")
    git(hub, "worktree", "add", main, "main")
    git(main, "branch", "--set-upstream-to=origin/main")
    shim, listing = tmp / "shim", tmp / "listing"
    shim.mkdir()
    (shim / "git").write_text(
        '#!/bin/sh\ncase " $* " in *" worktree list "*) exec cat "$LISTING" ;; esac\n'
        f'exec {shlex.quote(shutil.which("git"))} "$@"\n')
    (shim / "git").chmod(0o700)
    path = f"{shim}{os.pathsep}{env['PATH']}"
    only = "current only"
    others = "inspect other worktrees with git worktree list"
    stale = "other entries look stale, check git worktree list before git worktree prune"

    def listed(code, detail, change=lambda text: text):
        """Departure in main, with a changed copy of what Git lists there."""
        text = sp.run(["git", "worktree", "list", "--porcelain", "-z"], env=env, cwd=main,
                      check=True, capture_output=True, text=True, timeout=15).stdout
        listing.write_text(change(text))
        result = run(main, "departure", "--json", PATH=path, LISTING=str(listing))
        found = next(c for c in json.loads(result.stdout)["checks"] if c["id"] == "worktrees")
        assert (result.returncode, found["detail"]) == (code, detail), result

    def respelled(text):
        assert text.count(f"worktree {main}\0") == 1, text
        return text.replace(f"worktree {main}\0", f"worktree {typed / 'main'}\0")

    listed(0, only)
    # On a volume that ignores case both spellings already lead to the same folder.
    if not typed.exists():
        listed(1, others, respelled)  # Nothing can be read there, so it stays another one.
        typed.parent.symlink_to(disk.parent)
    listed(0, only, respelled)
    # The same directory with another branch is the entry of another checkout.
    listed(1, others, lambda text: respelled(text).replace("refs/heads/main", "refs/heads/side"))
    listed(1, others, lambda text: respelled(text).replace("branch refs/heads/main", "detached"))
    # Beside the exact path, a second entry for the directory is another one too.
    listed(1, others, lambda text: text + respelled(text).split("\0\0", 1)[1])
    git(hub, "worktree", "add", "--detach", extra)
    listed(1, others, respelled)
    # A checkout with the same commit in another directory.
    git(main, "checkout", "--detach")
    git(extra, "checkout", "--detach", "main")
    listed(2, others, respelled)
    listed(2, others, lambda text: text.replace(f"worktree {main}\0", f"worktree {extra}\0"))
    git(main, "checkout", "main")
    # The advice about stale entries holds for either spelling.
    extra.rename(tmp / "aside")
    listed(1, stale)
    listed(1, stale, respelled)
    # A link at the old path of a moved checkout does not make its entry this one:
    # pruning the prunable entry would then break the checkout inspected here.
    extra.symlink_to(main)
    listed(1, others)
    listed(1, others, lambda text: text.replace(f"worktree {main}\0", f"worktree {tmp / 'absent'}\0")
           .replace("branch refs/heads/main\0", "branch refs/heads/main\0prunable gone\0"))
    extra.unlink()
    (tmp / "aside").rename(extra)
    git(hub, "worktree", "remove", extra)
    git(main, "checkout", "--detach")
    listed(2, only, respelled)
    print("ok another spelling of the current worktree is not another worktree")
