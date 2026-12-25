"""Submodule commits that only local branches other than the current one record."""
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

UNCACHED = ("WARNING", "another local branch records a submodule commit on no cached remote branch")
FAILED = ("UNKNOWN", "submodule commits of other local branches not compared")
SHALLOW = ("UNKNOWN", "submodule history may be incomplete, recorded commit not compared")
STALLED = ("UNKNOWN", "Git check timed out, see JALONNE_GIT_TIMEOUT")
MODULE = "libs/mod marker"
SECOND = "libs/second marker"


def git(cwd, *args, data=None):
    return sp.run(["git", "-c", "maintenance.auto=false", *map(str, args)], env=env, cwd=cwd,
                  input=data, check=True, capture_output=True, timeout=60).stdout.decode().strip()


def report(cwd, code, *args, **extra):
    proc = sp.run([binary, "departure", "--json", *args], cwd=cwd, env={**env, **extra},
                  stdin=sp.DEVNULL, capture_output=True, timeout=60)
    assert proc.returncode == code, (proc.returncode, proc.stdout, proc.stderr)
    for private in (b"marker", b"example.invalid"):
        assert private not in proc.stdout, proc.stdout
    rows = json.loads(proc.stdout)["checks"]
    assert len({item["id"] for item in rows}) == len(rows), rows
    return {item["id"]: (item["status"], item["detail"]) for item in rows}


def other(code, wanted, **extra):
    for cwd, args in ((top, ()), (top / "plain", ()), (root, ("--project", "team"))):
        found = report(cwd, code, *args, **extra)
        assert found.get("other_submodules") == wanted, found
        assert "submodule_uncached" not in found, found


def commit(text):
    git(mod, "switch", "-q", "--detach")
    git(mod, "commit", "-q", "--allow-empty", "-m", text)
    return git(mod, "rev-parse", "HEAD")


def branch(name, *recorded):
    """A pushed branch on top of main with these submodule commits, one after another."""
    tree = "main"
    for item in recorded:
        git(top, "switch", "-q", "--detach", tree)
        git(top, "update-index", "--cacheinfo", f"160000,{item},{MODULE}")
        git(top, "commit", "-q", "-m", name)
        tree = git(top, "rev-parse", "HEAD")
    git(top, "branch", "-f", name, tree)
    git(top, "switch", "-q", "main")
    git(top, "push", "-q", "-f", "-u", "origin", name)


def imported(count, links):
    """That many branches, each with its own commit, without one file per object."""
    base = git(top, "rev-parse", "main")
    stream = "".join(
        f"commit refs/heads/many/{n}\nmark :{n + 1}\ncommitter F <f@example.invalid> {n + 1} +0000\n"
        f"data 0\nfrom {base}\n" + (f"M 160000 {n + 1:040x} \"{MODULE}\"\n"
                                     f"M 160000 {n + 1:040x} \"{SECOND}\"\n" if links else "")
        for n in range(count))
    git(top, "fast-import", "--quiet", "--force", data=stream.encode())
    git(top, "pack-refs", "--all")


def forget_imported():
    names = git(top, "for-each-ref", "--format=delete %(refname)", "refs/heads/many")
    git(top, "update-ref", "--stdin", data=(names + "\n").encode())


with tempfile.TemporaryDirectory(prefix="jalonne-branches-") as home:
    root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    real_git = shutil.which("git")
    top, simple = root / "team", root / "simple"
    mod = top / MODULE
    for name in ("seed", "team", "simple"):
        git(root, "init", "-q", "-b", "main", name)
        (root / name / "plain").mkdir()
        (root / name / "plain/file").touch()
        git(root / name, "add", ".")
        git(root / name, "commit", "-qm", "base")
        git(root, "init", "-q", "--bare", "-b", "main", f"{name}.git")
        git(root / name, "remote", "add", "origin", root / f"{name}.git")
        git(root / name, "push", "-q", "-u", "origin", "main")
    git(top, "submodule", "add", "-q", root / "seed.git", MODULE)
    git(top, "config", "-f", ".gitmodules", f"submodule.{MODULE}.url", "https://example.invalid/lib")
    # Neither setting may hide the difference between two branches.
    git(top, "config", "-f", ".gitmodules", f"submodule.{MODULE}.ignore", "all")
    git(top, "config", "diff.ignoreSubmodules", "all")
    git(top, "add", ".")
    git(top, "commit", "-qm", "lib")
    git(top, "push", "-q")
    sp.run([binary, "pause", "note"], cwd=top, env=env, check=True, capture_output=True, timeout=60)
    base = git(mod, "rev-parse", "HEAD")
    other(0, None)

    # On the branch itself, then after the switch back that git submodule update completes.
    lost = commit("lost")
    git(top, "switch", "-q", "-c", "branch-marker")
    git(top, "add", "--force", "--", MODULE)
    git(top, "commit", "-qm", "bump")
    git(top, "push", "-q", "-u", "origin", "branch-marker")
    found = report(top, 1)
    assert found["submodule_uncached"][0] == "WARNING" and "other_submodules" not in found, found
    git(top, "switch", "-q", "main")
    git(top, "submodule", "update", "-q")
    assert not git(mod, "branch", "--all", "--contains", lost), "only the log of HEAD has it"
    assert lost in git(mod, "reflog", "--format=%H")
    other(1, UNCACHED)
    assert report(top, 1)["other_branches"][0] == "PASS"
    chosen = dict(GIT_DIR=str(top / ".git"), GIT_WORK_TREE=str(top),
                  GIT_INDEX_FILE=str(top / ".git/index"))
    assert report(top, 1, **chosen)["other_submodules"] == UNCACHED
    # On a detached HEAD, which is UNKNOWN itself, every branch is another one.
    git(top, "switch", "-q", "--detach")
    assert report(top, 2)["other_submodules"] == UNCACHED
    git(top, "switch", "-q", "main")
    # The commands of the guide find the commit and publish it.
    shown = sp.run([binary, "departure"], cwd=top, env=env, capture_output=True, timeout=60).stdout
    assert b"git ls-tree -r --full-tree refs/heads/BRANCH" in shown, shown
    line, = [item for item in
             git(top, "ls-tree", "-r", "--full-tree", "refs/heads/branch-marker").splitlines()
             if item.startswith("160000")]
    assert line.split()[2] == lost and line.endswith(f"\t{MODULE}")
    git(mod, "push", "-q", "origin", f"{lost}:refs/heads/found")
    other(0, None)
    git(mod, "update-ref", "-d", "refs/remotes/origin/found")
    other(1, UNCACHED)
    git(mod, "fetch", "-q")
    other(0, None)
    print("ok a commit that only another branch records")

    # Only the tip of a branch counts, and a commit that is not here is no local work.
    hidden = commit("hidden")
    branch("older", hidden, base)
    branch("absent", "1" * 40)
    git(mod, "checkout", "-q", "--detach", base)
    other(0, None)
    # One finding outweighs the absent commit.
    branch("newer", hidden)
    other(1, UNCACHED)
    git(top, "branch", "-q", "-D", "newer")
    print("ok tips and absent commits")

    # On another branch, a folder of the same name can hold a link.
    git(top, "switch", "-q", "--detach", "main")
    git(top, "rm", "-q", "--cached", "--", MODULE)
    git(top, "update-index", "--add", "--cacheinfo", f"160000,{'2' * 40},{MODULE}/below")
    git(top, "commit", "-qm", "folder")
    git(top, "branch", "folder")
    git(top, "switch", "-q", "main")
    git(top, "push", "-q", "-u", "origin", "folder")
    git(top, "submodule", "update", "-q")
    other(0, None)
    print("ok a folder in place of the submodule")

    # Failures and limits are never clean. A stalled Git is not asked again.
    shim, log = root / "shim/git", root / "calls"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\n"
                    f"echo \"$GIT_DIR| $* \" >> '{log}'\n"
                    "case \"$MODE.$GIT_DIR. $* \" in\n"
                    "list..*' for-each-ref --format=%(objectname) refs/heads '*) exit 3;;\n"
                    "tree..*' diff-tree '*|here..git.*' --batch-check'*) exit 3;;\n"
                    "walk..git.*' rev-list --stdin '*|remotes..git.*' config '*) exit 3;;\n"
                    "short..*' diff-tree '*) exit 0;;\n"
                    "stall..git.*' --batch-check'*) exec sleep 30;;\n"
                    "esac\n"
                    f"exec '{real_git}' \"$@\"\n")
    shim.chmod(0o700)
    slow = dict(PATH=f"{shim.parent}{os.pathsep}{env['PATH']}")
    for mode in ("list", "tree", "here", "walk", "remotes", "short"):
        found = report(top, 2, **slow, MODE=mode)
        assert found["other_submodules"] == FAILED, (mode, found)
    found = report(top, 2, **slow, MODE="stall", JALONNE_GIT_TIMEOUT="1")
    assert found["other_submodules"] == STALLED, found
    print("ok failures and a timeout")

    # The number of processes does not follow the branches.
    def calls(cwd, code):
        log.write_text("")
        found = report(cwd, code, **slow)
        return found, log.read_text().splitlines()

    _, few = calls(top, 0)
    imported(300, False)
    # They have no upstream, which other_branches reports.
    found, many = calls(top, 2)
    assert "other_submodules" not in found, found
    asked = [sum(" diff-tree " in line or line.startswith(".git|") for line in item)
             for item in (few, many)]
    assert asked[0] == asked[1] <= 16, asked
    # A branch that changes nothing in the submodules needs no process there.
    for name in ("branch-marker", "older", "absent"):
        git(top, "branch", "-q", "-D", name)
    found, none = calls(top, 2)
    assert not [line for line in none if "--batch-check" in line or
                line.startswith(".git|") and "--stdin --not" in line], none
    forget_imported()
    # One look for each commit, however many branches record it.
    unsaved = [commit(f"unsaved {number}") for number in range(3)]
    git(mod, "push", "-q", "origin", f"{unsaved[-1]}:refs/heads/all")
    git(mod, "checkout", "-q", "--detach", base)
    for number in range(9):
        branch(f"same{number}", unsaved[number % 3])
    found, shared = calls(top, 0)
    assert sum(" diff-tree " in line or line.startswith(".git|") for line in shared) == asked[0]
    # Without a submodule there is nothing to ask, whatever the branches.
    for number in range(3):
        git(simple, "branch", f"b{number}", git(simple, "commit-tree", "-m", f"{number}", "-p", "main", "main^{tree}"))
    _, alone = calls(simple, 2)
    assert not [line for line in alone if " diff-tree " in line or
                "--format=%(objectname) refs/heads" in line], alone
    print("ok bounded number of Git processes")

    # More different tips or recorded commits than one pass compares.
    imported(4097, False)
    assert report(top, 2)["other_submodules"] == FAILED
    forget_imported()
    git(top, "submodule", "add", "-q", root / "seed.git", SECOND)
    git(top, "config", "-f", ".gitmodules", f"submodule.{SECOND}.url", "https://example.invalid/lib")
    git(top, "add", ".gitmodules")
    git(top, "commit", "-qm", "second")
    git(top, "push", "-q")
    imported(3500, True)
    assert report(top, 2)["other_submodules"] == FAILED
    # A finding among the compared ones still counts.
    git(mod, "update-ref", "-d", "refs/remotes/origin/all")
    assert report(top, 2)["other_submodules"] == UNCACHED
    git(mod, "fetch", "-q")
    forget_imported()
    imported(2000, True)
    assert "other_submodules" not in report(top, 2)
    forget_imported()
    print("ok limits")

    # A shallow submodule can hide where the commit is. The hint ends that.
    copy = root / "copy"
    git(root, "clone", "-q", root / "team.git", copy)
    git(copy, "config", f"submodule.{MODULE}.url", (root / "seed.git").as_uri())
    git(copy, "submodule", "update", "-q", "--init", "--depth", "1", MODULE)
    inner = copy / MODULE
    git(inner, "commit", "-q", "--allow-empty", "-m", "local")
    git(copy, "switch", "-q", "-c", "side")
    git(copy, "add", "--force", "--", MODULE)
    git(copy, "commit", "-qm", "side")
    git(copy, "push", "-q", "-u", "origin", "side")
    git(copy, "switch", "-q", "main")
    git(copy, "submodule", "update", "-q")
    found = report(copy, 2)
    assert found.get("other_submodules") == SHALLOW, found
    git(inner, "fetch", "-q", "--unshallow")
    assert report(copy, 1)["other_submodules"] == UNCACHED
    git(inner, "push", "-q", "origin", f"{git(copy, 'rev-parse', 'side:' + MODULE)}:refs/heads/side")
    # A submodule limited to one branch needs the others first, as the hint then says.
    assert report(copy, 1)["other_submodules"] == UNCACHED
    shown = sp.run([binary, "departure"], cwd=copy, env=env, capture_output=True, timeout=60).stdout
    assert b"git remote set-branches REMOTE '*'" in shown, shown
    git(inner, "remote", "set-branches", "origin", "*")
    git(inner, "fetch", "-q", "origin")
    assert "other_submodules" not in report(copy, 0)
    print("ok shallow submodule")
