"""Git passes over a damaged .git. No command may then describe the repository above."""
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
    sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=cwd,
           check=True, capture_output=True, timeout=15)


def run(cwd, *args, code=0, **extra):
    proc = sp.run([binary, *args], cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, cwd, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def checks(cwd, command, code, **extra):
    report = json.loads(run(cwd, command, "--json", code=code, **extra))
    return {item["id"]: item["status"] for item in report["checks"]}


def refused(cwd, doctor=True, **extra):
    """Nothing about the outer repository is reported or saved."""
    before = history.read_bytes() if history.exists() else None
    found = checks(cwd, "departure", 2, **extra)
    assert found == {"live_remote": "SKIPPED", "scope": "SKIPPED", "repository": "UNKNOWN"}, found
    assert checks(cwd, "receipt", 2, **extra) == {"repository": "UNKNOWN"}
    for args in (("pause", "note"), ("pause", "--keep-note")):
        assert not run(cwd, *args, code=2, **extra)
    assert (history.read_bytes() if history.exists() else None) == before
    if doctor:
        # Newer Git versions refuse some damage themselves instead of going up. All
        # refuse a bare repository above, which has to be named.
        blocked = sp.run(["git", "-c", "safe.bareRepository=explicit", "rev-parse", "--git-dir"],
                         cwd=cwd, env={**env, **extra}, capture_output=True,
                         timeout=15).returncode == 128
        found = checks(cwd, "doctor", 2 if blocked else 1, **extra)
        assert found["worktree"] == ("UNKNOWN" if blocked else "FAIL"), found
        assert "remotes" not in found, found
    proc = sp.run([binary, "--json"], cwd=cwd, env={**env, **extra}, capture_output=True, timeout=15)
    board = json.loads(proc.stdout)
    assert board["current"] is None and board["cached_upstream"] is None, board
    # Only "plain" has no .git at all: there, a fake reply claims a repository.
    assert board["repository_unreadable"] is (cwd.name != "plain"), board
    assert proc.returncode == (2 if board["repository_unreadable"] else 0), board
    print("refused", cwd.relative_to(root))


def accepted(cwd, name, code=0, **extra):
    """The nearest usable repository is reported, as before."""
    assert "repository" not in checks(cwd, "departure", code, **extra)
    # Only the outer repository has a remote. The exit code then differs.
    receipt = sp.run([binary, "receipt", "--json"], cwd=cwd, env={**env, **extra},
                     capture_output=True, timeout=15)
    first = json.loads(receipt.stdout)["checks"][0]
    assert first == {"id": "repository", "status": "PASS", "detail": name}, first
    assert code or not receipt.returncode
    board = json.loads(run(cwd, "--json", **extra))
    assert Path(board["current"]["root"]).name == name
    print("accepted", cwd.relative_to(root))


with tempfile.TemporaryDirectory(prefix="jarvis-nested-") as home:
    root = Path(home).resolve()
    history = root / ".local/state/jarvis/sessions.v1"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    git(root, "init", "--bare", "-b", "main", "remote.git")
    outer, away = root / "outer", root / "away"
    git(root, "init", "-b", "main", outer)
    git(outer, "remote", "add", "origin", root / "remote.git")
    inner = {name: outer / name for name in ("recorded", "ignored", "commitless")}
    for name in ("recorded", "ignored"):
        git(root, "init", "-b", "main", inner[name])
        (inner[name] / "sub").mkdir()
        (inner[name] / "work.c").write_text("one\n")
        git(inner[name], "add", ".")
        git(inner[name], "commit", "-m", "inner")
    # Its recorded commit was pushed. The other branch has no copy, so the state seen
    # from inside stays incomplete.
    git(inner["recorded"], "remote", "add", "lib", "https://example.invalid/recorded")
    git(inner["recorded"], "update-ref", "refs/remotes/lib/main", "HEAD")
    git(inner["recorded"], "switch", "-c", "draft")
    git(inner["recorded"], "commit", "--allow-empty", "-m", "draft")
    git(inner["recorded"], "switch", "main")
    (outer / ".gitignore").write_text("/ignored/\n")
    # A declared link raises no alert of its own, so the outer report stays clean.
    (outer / ".gitmodules").write_text('[submodule "recorded"]\n\tpath = recorded\n\turl = https://example.invalid/recorded\n')
    git(outer, "add", ".gitignore", ".gitmodules", "recorded")
    git(outer, "commit", "-m", "outer")
    git(outer, "push", "-u", "origin", "main")
    for name in ("recorded", "ignored"):
        (inner[name] / "work.c").write_text("edited\n")
        (inner[name] / "new.c").touch()

    for name, path in inner.items():
        if name == "commitless":
            git(root, "init", "-b", "main", path)
            (path / "sub").mkdir()
        accepted(path / "sub", name, code=2)
        marker = path / ".git"
        (marker / "HEAD").rename(away)
        # The outer repository is clean and synchronized. Only a link shows the damage.
        accepted(outer, "outer", code=2 if name == "recorded" else 0)
        for cwd in (path, path / "sub", marker / "refs"):
            refused(cwd)
        # Git reached the outer repository, so neither variable hides the damage.
        refused(path, GIT_CEILING_DIRECTORIES=str(root), GIT_DISCOVERY_ACROSS_FILESYSTEM="1")
        # An explicit choice is not a search. The outer project ignores one of them.
        accepted(path, "outer", code={"recorded": 2, "ignored": 1}.get(name, 0),
                 GIT_DIR=str(outer / ".git"), GIT_WORK_TREE=str(outer))
        away.rename(marker / "HEAD")
    shutil.rmtree(path)

    # Other damage, with the variant that Git hides best.
    path = inner["ignored"]
    marker = path / ".git"
    for name in ("objects", "refs"):
        (marker / name).rename(away)
        refused(path)
        away.rename(marker / name)
    head = (marker / "HEAD").read_bytes()
    (marker / "HEAD").write_bytes(b"garbage\n")
    refused(path)
    (marker / "HEAD").write_bytes(head)
    if os.geteuid():
        marker.chmod(0)
        refused(path)
        marker.chmod(0o700)
    marker.rename(away)
    vacant = root / "vacant"
    vacant.mkdir()
    for target in ("absent", ".git", vacant):  # dangling, looping, unmounted
        marker.symlink_to(target)
        refused(path / "sub")
        marker.unlink()
    os.mkfifo(marker)
    refused(path)
    marker.unlink()

    # An empty .git, links, .git files and linked worktrees are not damage.
    accepted(path / "sub", "outer", code=1)  # It ignores this directory.
    marker.mkdir()
    accepted(path / "sub", "outer", code=1)
    marker.rmdir()
    marker.symlink_to(away)
    accepted(path / "sub", "ignored", code=2)
    marker.unlink()
    marker.write_text(f"gitdir: {away}\n")
    accepted(path / "sub", "ignored", code=2)
    marker.unlink()
    away.rename(marker)
    git(outer, "worktree", "add", outer / "linked")
    accepted(outer / "linked", "linked", code=1)  # Two worktrees.
    git(outer, "worktree", "remove", outer / "linked")

    # A repository can use a parent as its worktree. Only an empty .git there is harmless.
    git(root, "init", "-b", "main", root / "home/dotfiles")
    dotfiles = root / "home/dotfiles"
    git(dotfiles, "config", "core.worktree", "../..")
    parent = root / "home/.git"
    accepted(dotfiles, "home", code=2)
    parent.mkdir()
    accepted(dotfiles, "home", code=2)
    parent.rmdir()
    parent.symlink_to("absent")
    refused(dotfiles, doctor=False)  # Its own .git is fine.
    parent.unlink()
    # Its Git directory can have any name, but then it has to be named. The search
    # does not go on to the one above.
    git(root, "init", "-b", "main", root / "above")
    store = root / "above/files/store"
    git(root, "init", "--bare", "-b", "main", store)
    git(store, "config", "core.bare", "false")
    git(store, "config", "core.worktree", "..")
    refused(store / "refs", doctor=False)
    accepted(store / "refs", "files", code=2, GIT_DIR="..")

    # The repository above can also be bare, and then has no worktree to report.
    hub = root / "hub.git"
    git(root, "init", "--bare", "-b", "main", hub)
    git(root, "clone", outer, hub / "inner")
    assert json.loads(run(hub, "--json"))["repository_unreadable"] is False
    assert checks(hub, "doctor", 0)["worktree"] == "SKIPPED"
    (hub / "inner/.git/HEAD").rename(away)
    refused(hub / "inner")
    away.unlink()

    # Saved projects never fall back to the outer repository, even if it names
    # the damaged one as its worktree.
    saved = outer / "saved"
    git(root, "clone", root / "remote.git", saved)
    run(saved, "pause", "note")
    assert json.loads(run(root, "sweep", "--json"))["projects"][0]["status"] == "CLEAN"
    (saved / ".git/HEAD").rename(away)
    for worktree in (None, saved):
        if worktree:
            git(outer, "config", "core.worktree", worktree)
        refused(saved)
        row, = json.loads(run(root, "sweep", "--json", code=2))["projects"]
        assert row["status"] == "UNKNOWN" and row["current"] is None, row
        assert json.loads(run(root, "resume", "--json", code=2))["current"] is None
        assert not run(root, "resume", "--path", code=2)
        assert "changes" not in json.loads(run(root, "resume", "--changes", "--json", code=2))
        named = json.loads(run(root, "departure", "--project", "saved", "--json", code=2))["checks"]
        assert [c["id"] for c in named] == ["live_remote", "scope", "repository"], named
    git(root, "config", "--file", outer / ".git/config", "--unset", "core.worktree")
    away.rename(saved / ".git/HEAD")
    run(root, "sweep")
    run(root, "departure", "--project", "saved")

    # Its own .git is not enough: Git must also report the saved root, not a clean copy.
    git(root, "clone", root / "remote.git", root / "copy")
    git(saved, "config", "core.worktree", root / "copy")
    row, = json.loads(run(root, "sweep", "--json", code=2))["projects"]
    assert row["status"] == "UNKNOWN" and row["current"] is None, row
    assert json.loads(run(root, "resume", "--json", code=2))["current"] is None
    git(root, "config", "--file", saved / ".git/config", "--unset", "core.worktree")

    # The damage can also happen during an inspection. The outer repository is at the
    # same commit and ignores the edited project, so its evidence would look clean.
    (outer / ".git/info/exclude").write_text("/saved/\n")
    (saved / "new.c").touch()
    late = root / "late/git"
    late.parent.mkdir()
    late.write_text(f"#!{sys.executable}\n"
                    "import os, subprocess, sys\n"
                    f"code = subprocess.call([{shutil.which('git')!r}, *sys.argv[1:]])\n"
                    "if os.environ['AFTER'] in sys.argv and os.path.exists('.git/HEAD'):\n"
                    "    if 'SECOND' in os.environ and not os.path.exists(os.environ['SECOND']):\n"
                    "        open(os.environ['SECOND'], 'w').close()\n"
                    "    else:\n"
                    "        if 'SECOND' in os.environ:\n"
                    "            open('new.c', 'w').close()\n"
                    f"        os.rename('.git/HEAD', {str(away)!r})\n"
                    "sys.exit(code)\n")
    late.chmod(0o700)
    path = f"{late.parent}{os.pathsep}{env['PATH']}"
    for after, code in (("never", 1), ("--absolute-git-dir", 2)):
        found = checks(saved, "receipt", code, PATH=path, AFTER=after)
        assert found.get("snapshot") == ("UNKNOWN" if code == 2 else None), found
        assert away.exists() == (code == 2)
        if code == 2:
            away.rename(saved / ".git/HEAD")
        row, = json.loads(run(root, "sweep", "--json", code=code, PATH=path, AFTER=after))["projects"]
        assert row["status"] == ("UNKNOWN" if code == 2 else "REVIEW"), row
        # Nothing read from the outer repository is shown as this project.
        assert (row["current"] is None) == (code == 2), row
        assert away.exists() == (code == 2)
    away.rename(saved / ".git/HEAD")
    text = run(root, "sweep", code=2, PATH=path, AFTER="--absolute-git-dir")
    assert b"   repository changed or unavailable during inspection\n" in text, text
    away.rename(saved / ".git/HEAD")
    # An edit and the damage come just before the last scan, which then looks clean.
    (saved / "new.c").unlink()
    assert "snapshot" not in checks(saved, "receipt", 0, PATH=path, AFTER="never")
    found = checks(saved, "receipt", 2, PATH=path, AFTER="symbolic-ref",
                   SECOND=str(root / "second"))
    assert found["untracked"] == "PASS" and found["snapshot"] == "UNKNOWN", found
    assert away.exists() and (saved / "new.c").exists()
    away.rename(saved / ".git/HEAD")
    (saved / "new.c").unlink()

    # The repository check is last. The same edit and damage before any of the final
    # Git calls, that check included, never give a clean result.
    calls = root / "calls"
    late.write_text("#!/bin/sh\n"
                    f"n=$(($(cat '{calls}') + 1)); echo $n > '{calls}'\n"
                    f"if [ $n = $AT ]; then touch '{saved}/new.c'; mv '{saved}/.git/HEAD' '{away}'; fi\n"
                    f"exec '{shutil.which('git')}' \"$@\"\n")
    for cwd, args in ((saved, ("receipt",)), (saved, ("departure",)),
                      (root, ("departure", "--project", "saved")), (root, ("sweep",))):
        calls.write_text("0\n")
        run(cwd, *args, "--json", PATH=path, AT="0")
        total = int(calls.read_text())
        for at in range(total - 7, total + 1):
            calls.write_text("0\n")
            report = json.loads(run(cwd, *args, "--json", code=2, PATH=path, AT=str(at)))
            if args[0] == "sweep":
                row, = report["projects"]
                assert row["current"] is None and row["reason"] == "changed_during_inspection", row
            else:
                assert report["checks"][-1]["id"] == "snapshot", (at, report)
            away.rename(saved / ".git/HEAD")
            (saved / "new.c").unlink()
        print("refused damage before each final call of", *args)

    # Without evidence of what Git selected, nothing is reported.
    plain, shim = root / "plain", root / "shim/git"
    plain.mkdir()
    shim.parent.mkdir()
    shim.write_text(f"#!{sys.executable}\n"
                    "import os, sys\n"
                    "if '--is-inside-work-tree' in sys.argv:\n"
                    f"    os.write(1, {os.fsencode(plain)!r}.join((b'true\\n', b'\\n')))\n"
                    "if '--absolute-git-dir' in sys.argv:\n"
                    "    os.write(1, os.fsencode(os.environ['SELECTED']))\n"
                    "elif '--is-inside-work-tree' not in sys.argv:\n"
                    f"    os.execv({shutil.which('git')!r}, sys.argv)\n")
    shim.chmod(0o700)
    path = f"{shim.parent}{os.pathsep}{env['PATH']}"
    for selected in (f"{vacant}\n", f"{plain}", f"{root}/absent\n", ""):
        refused(plain, doctor=False, PATH=path, SELECTED=selected)
    # The same replies are accepted when they name the current directory.
    found = json.loads(run(plain, "receipt", "--json", code=2, PATH=path, SELECTED=f"{plain}\n"))
    assert found["checks"][0]["status"] == "PASS", found
