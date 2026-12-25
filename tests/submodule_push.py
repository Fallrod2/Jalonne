"""Submodule commits that others may be unable to fetch, and old submodule checkouts.

A pushed project can record a commit that exists only in the submodule here. After a
pull, a submodule left on its old commit looks like an edit."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from pty_checks import browse

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

UNCACHED = ("WARNING", "recorded submodule commit not found on a cached remote branch")
SHALLOW = ("UNKNOWN", "submodule history may be incomplete, recorded commit not compared")
ABSENT = ("UNKNOWN", "submodule without a cached remote branch, recorded commit not compared")
FAILED = ("UNKNOWN", "recorded submodule commits not compared with cached remote branches")
STALLED = ("UNKNOWN", "Git check timed out, see JALONNE_GIT_TIMEOUT")
HINTS = {UNCACHED: "Push the commit listed by git submodule status --cached from that submodule",
         SHALLOW: "Run git fetch --unshallow inside each shallow submodule, with --prune if its "
                  "address changed",
         ABSENT: "Check git remote -v inside each submodule, then run git fetch there"}
LEFT_OUT = ("Find the commit with git submodule status --cached. In that submodule, run "
            "git remote set-branches REMOTE '*', then git fetch REMOTE. If this line stays, "
            "push the commit from there")
REFUSED = (HINTS[UNCACHED] + ". If the server refuses a shallow update, first run git fetch "
           "--unshallow there with the address that sent the commit")
ELSEWHERE = ("SKIPPED", "recorded submodule commit not in its checkout, not compared")


def git(cwd, *args):
    return sp.run(["git", "-c", "maintenance.auto=false", *map(str, args)], env=env, cwd=cwd,
                  check=True, capture_output=True, timeout=30).stdout.decode().strip()


def run(cwd, *args, code=0, **extra):
    proc = sp.run([binary, *args], cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=60)
    assert proc.returncode == code, (args, cwd, proc.returncode, proc.stdout, proc.stderr)
    for private in (b"mod-marker", b"branch-marker", b"example.invalid"):
        assert args[0] == "pause" or private not in proc.stdout, proc.stdout
    return proc.stdout


def checks(cwd, *args, code, **extra):
    report = json.loads(run(cwd, *args, "--json", code=code, **extra))
    names = [item["id"] for item in report["checks"]]
    assert names.count("submodule_uncached") < 2 and names.count("submodule_changes") < 2, names
    return {item["id"]: item for item in report["checks"]}


def row(found, name="submodule_uncached"):
    return (found[name]["status"], found[name]["detail"]) if name in found else None


def every(code, wanted=None, receipt=None, **extra):
    """Departure, receipt and sweep agree. A receipt can name the Git failure."""
    flag, status = {None: (False, "CLEAN"), UNCACHED: (True, "REVIEW"),
                    ELSEWHERE: (None, "REVIEW")}.get(wanted, (None, "UNKNOWN"))
    for cwd in (top, top / "plain"):
        found = checks(cwd, "departure", code=code, **extra)
        assert row(found) == wanted, found
        found = checks(cwd, "receipt", code=code, **extra)
        assert row(found) == (receipt or wanted), found
        if wanted:
            assert found["submodule_uncached"]["hint"] == HINTS.get(
                wanted, "Run j departure inside each submodule"), found
    assert row(checks(root, "departure", "--project", "team", code=code, **extra)) == wanted
    saved, = json.loads(run(root, "sweep", "--json", code=code, **extra))["projects"]
    assert (saved["submodule_uncached"], saved["status"]) == (flag, status), saved
    if status == "UNKNOWN":
        assert saved["reason"] == ("query_failed" if wanted == FAILED else
                                   "submodule_not_compared"), saved
    else:
        assert saved["reason"] is None, saved


def commit(text="work"):
    (mod / "file").write_text(text)
    git(mod, "add", "file")
    git(mod, "commit", "-m", text)


def record():
    git(top, "add", "libs/mod-marker")
    git(top, "commit", "-m", "pointer")
    git(top, "push")
    run(top, "pause", "note")


def reset():
    """Every case starts from the pushed submodule commit."""
    git(mod, "checkout", "-q", "main")
    git(mod, "reset", "-q", "--hard", "origin/main")
    if git(top, "status", "--porcelain"):
        record()


with tempfile.TemporaryDirectory(prefix="jalonne-push-") as home:
    root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    real_git = shutil.which("git")
    top = root / "team"
    mod = top / "libs/mod-marker"
    for name in ("seed", "team"):
        git(root, "init", "-b", "main", name)
        (root / name / "plain").mkdir()
        (root / name / "plain/file").touch()
        git(root / name, "add", ".")
        git(root / name, "commit", "-m", "base")
        git(root, "init", "--bare", "-b", "main", f"{name}.git")
        git(root / name, "remote", "add", "origin", root / f"{name}.git")
        git(root / name, "push", "-u", "origin", "main")
    git(top, "submodule", "add", root / "seed.git", "libs/mod-marker")
    # Others can fetch the recorded url. The clone here uses its local source.
    git(top, "config", "-f", ".gitmodules", "submodule.libs/mod-marker.url", "https://example.invalid/lib")
    git(top, "add", ".")
    record()
    store = top / ".git/modules/libs/mod-marker"
    config = (store / "config").read_bytes()
    every(0)

    commit()
    record()
    every(1, UNCACHED)
    plain = run(top, "departure", code=1)
    assert b"listed by git submodule status --cached" in plain, plain
    assert checks(mod, "departure", code=1)["current_branch"]["status"] == "WARNING"
    assert b"submodule commit on no cached remote branch" in run(root, "sweep", code=1)
    # The dashboard names the same cause.
    shown = "\n".join(browse([binary, "-i"], top, {**env, "TERM": "xterm"}, 24, 80, (b"s",))[1][0])
    assert "REVIEW" in shown and "Submodule not cached" in shown and "j departure" in shown, shown
    # The recorded commit can differ from the checkout, and only the project can name it.
    recorded = git(top, "rev-parse", "HEAD:libs/mod-marker")
    git(mod, "checkout", "-q", "--detach", "origin/main")
    assert row(checks(top, "departure", code=1)) == UNCACHED
    assert git(top, "submodule", "status", "--cached").split()[0].lstrip("+") == recorded
    assert not git(top, "-C", "libs/mod-marker", "branch", "-r", "--contains", recorded)
    git(top, "-C", "libs/mod-marker", "push", "origin", f"{recorded}:refs/heads/found")
    assert row(checks(top, "departure", code=1)) is None
    git(mod, "push", "origin", ":refs/heads/found")
    git(mod, "checkout", "-q", "main")
    every(1, UNCACHED)
    # A tag alone proves nothing. The documented fetch asks the server for it.
    git(mod, "push", "origin", "HEAD:refs/tags/pinned")
    git(mod, "fetch", "-q", "--tags")
    every(1, UNCACHED)
    git(mod, "fetch", "-q", "origin", "refs/tags/pinned:refs/remotes/origin/pinned")
    every(0)
    git(mod, "update-ref", "-d", "refs/remotes/origin/pinned")
    git(mod, "push", "origin", ":refs/tags/pinned")
    # Local evidence follows the push, also to another branch.
    git(mod, "push", "origin", "HEAD:refs/heads/branch-marker")
    every(0)
    # A clone limited to one branch never caches the other, whatever is fetched.
    single = root / "single"
    git(root, "clone", "-q", root / "team.git", single)
    git(single, "config", "submodule.libs/mod-marker.url", (root / "seed.git").as_uri())
    git(single, "submodule", "update", "--init", "--single-branch")
    git(single / "libs/mod-marker", "fetch", "-q")
    for command in ("departure", "receipt"):
        assert row(checks(single, command, code=1)) == UNCACHED
    # The remedy that the guides give.
    git(single / "libs/mod-marker", "remote", "set-branches", "origin", "*")
    git(single / "libs/mod-marker", "fetch", "-q")
    for command in ("departure", "receipt"):
        assert row(checks(single, command, code=0)) is None
    shutil.rmtree(single)
    git(mod, "update-ref", "-d", "refs/remotes/origin/branch-marker")
    every(1, UNCACHED)
    # A local branch or tag, or a folder moved to another commit, changes nothing.
    git(mod, "tag", "kept")
    every(1, UNCACHED)
    git(mod, "checkout", "-q", "--detach", "origin/main")
    found = checks(top, "departure", code=1)
    assert row(found) == UNCACHED and found["modified"]["detail"] == "1", found
    # On the detached HEAD of a recursive clone, the commit is on no branch at all.
    commit("detached")
    record()
    every(1, UNCACHED)
    # What the receipt judges is the commit on the server, not a local one.
    git(mod, "checkout", "-q", "main")
    git(mod, "reset", "-q", "--hard", "origin/main")
    git(top, "commit", "-am", "local")
    assert row(checks(top, "departure", code=1)) is None
    assert row(checks(top, "receipt", code=1)) == UNCACHED
    # Offline, no advertised commit is known, and another check already says so.
    assert row(checks(top, "receipt", "--offline", code=2)) is None
    git(top, "push")
    run(top, "pause", "note")
    every(0)
    print("ok pushed and unpushed submodule commits")

    # An explicit outer repository must not answer for the submodule.
    commit("explicit")
    record()
    chosen = dict(GIT_DIR=str(top / ".git"), GIT_WORK_TREE=str(top),
                  GIT_INDEX_FILE=str(top / ".git/index"), GIT_COMMON_DIR=str(top / ".git"),
                  GIT_OBJECT_DIRECTORY=str(top / ".git/objects"))
    for command in ("departure", "receipt"):
        assert row(checks(top, command, code=1, **chosen)) == UNCACHED
        # As Git sets it for a hook.
        assert row(checks(top, command, code=1, GIT_DIR=".git")) == UNCACHED
    # Programs that the submodule configures never start, and nothing is fetched.
    ran, program = root / "ran", root / "program"
    program.write_text(f"#!/bin/sh\necho >> '{ran}'\nexit 1\n")
    program.chmod(0o700)
    with (store / "config").open("a") as file:
        file.write(f"[core]\n\tfsmonitor = {program}\n\tsshCommand = {program}\n"
                   f"\tpager = {program}\n\talternateRefsCommand = {program}\n"
                   f"\tgitProxy = {program}\n\thooksPath = {root}\n\tworktree = ../absent\n"
                   f"[alias]\n\trev-list = !{program}\n\tremote = !{program}\n"
                   f"[credential]\n\thelper = {program}\n[pager]\n\trev-list = {program}\n"
                   f"[gpg]\n\tprogram = {program}\n[log]\n\tshowSignature = true\n"
                   f"[filter \"any\"]\n\tclean = {program}\n\tprocess = {program}\n"
                   f"[remote \"origin\"]\n\tpromisor = true\n\tuploadpack = {program}\n")
    every(1, UNCACHED)
    git(top, "config", "--file", store / "config", "remote.origin.url", "ext::" + str(program))
    every(1, UNCACHED)
    (store / "config").write_bytes(config)
    head = git(mod, "rev-parse", "HEAD")
    loose = store / "objects" / head[:2] / head[2:]
    loose.rename(root / "loose")
    with (store / "config").open("a") as file:
        file.write(f"[remote \"origin\"]\n\tpromisor = true\n\tuploadpack = {program}\n")
    # The checkout has lost the commit, which another check reports.
    found = checks(top, "departure", code=2)
    assert row(found) == ELSEWHERE and "submodule_commit" in found, found
    (root / "loose").rename(loose)
    assert not ran.exists(), "a program configured by a submodule ran"
    (store / "config").write_bytes(config)
    every(1, UNCACHED)
    print("ok explicit repositories and configured programs")

    # Without a cached branch of a remote there is nothing to compare with.
    refs = store / "refs/remotes"
    def refspec(name, url, target=None):
        git(mod, "config", f"remote.{name}.url", url)
        git(mod, "config", f"remote.{name}.fetch", f"+refs/heads/*:refs/remotes/{target or name}/*")

    git(mod, "remote", "rename", "origin", "old")
    git(mod, "config", "--remove-section", "remote.old")
    assert git(mod, "branch", "-r"), "the refs of the removed remote must stay"
    every(2, ABSENT)
    git(mod, "update-ref", "refs/remotes/old/main", "HEAD")
    every(2, ABSENT)
    refspec("fresh", "https://example.invalid/lib")  # Never fetched.
    every(2, ABSENT)
    # A remote that is this same repository holds nothing that others could fetch.
    refspec("self", ".")
    git(mod, "fetch", "-q", "self")
    every(2, ABSENT)
    git(mod, "config", "--remove-section", "remote.fresh")
    (store / "config").write_bytes(config)
    git(mod, "fetch", "-q", "origin")
    refspec("self", str(store))
    every(1, UNCACHED)
    # It may even write the names of the real remote.
    git(mod, "update-ref", "refs/remotes/origin/main", "HEAD")
    every(0)
    git(mod, "config", "remote.self.fetch", "+refs/heads/*:refs/remotes/origin/*")
    every(2, ABSENT)
    (store / "config").write_bytes(config)
    git(mod, "update-ref", "refs/remotes/origin/main", git(root / "seed.git", "rev-parse", "main"))
    # A cached branch that Git cannot read could contain the commit.
    broken = refs / "origin/broken"
    broken.write_text("1" * 40 + "\n")
    every(2, FAILED)
    broken.unlink()
    every(1, UNCACHED)
    # Any remote counts, even if the declared url names another one. The guides say so.
    refspec("fork", "https://example.invalid/fork")
    git(mod, "update-ref", "refs/remotes/fork/main", "HEAD")
    every(0)
    git(mod, "update-ref", "-d", "refs/remotes/fork/main")
    (store / "config").write_bytes(config)
    # A global fetch setting for a remote that the submodule does not have.
    absent = root / "absent-remote"
    absent.write_text('[remote "upstream"]\n'
                      "\tfetch = +refs/pull/*/head:refs/remotes/upstream/pr/*\n")
    env["GIT_CONFIG_GLOBAL"] = str(absent)
    every(1, UNCACHED)
    git(mod, "update-ref", "refs/remotes/upstream/pr/7", "HEAD")
    every(2, FAILED)
    # A counted branch decides, whatever that remote holds.
    git(mod, "update-ref", "refs/remotes/origin/seven", "HEAD")
    every(0)
    git(mod, "update-ref", "-d", "refs/remotes/origin/seven")
    git(mod, "update-ref", "-d", "refs/remotes/upstream/pr/7")
    every(1, UNCACHED)
    git(mod, "config", "remote.upstream.pushurl", "git@example.invalid:x")
    every(2, FAILED)
    (store / "config").write_bytes(config)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    print("ok submodules without usable cached branches")

    # A cut history can still show that a commit is there, never that it is not.
    boundary = store / "shallow"
    boundary.write_text(git(mod, "rev-parse", "origin/main") + "\n")
    every(2, SHALLOW)
    git(mod, "push", "origin", "HEAD:main")
    every(0)
    boundary.unlink()
    clone = root / "shallow"
    git(root, "clone", "-q", root / "team.git", clone)
    git(clone, "config", "submodule.libs/mod-marker.url", (root / "seed.git").as_uri())
    git(clone, "submodule", "update", "--init", "--depth", "1")
    assert row(checks(clone, "departure", code=0)) is None
    # The recorded commit is older than the tip. Git fetches it by its ID alone.
    before = git(top, "rev-parse", "HEAD:libs/mod-marker")
    commit("newer")
    git(mod, "push", "-q", "origin", "main")
    git(root / "seed.git", "config", "uploadpack.allowAnySHA1InWant", "true")
    shutil.rmtree(clone)
    git(root, "clone", "-q", root / "team.git", clone)
    git(clone, "config", "submodule.libs/mod-marker.url", (root / "seed.git").as_uri())
    git(clone, "submodule", "update", "--init", "--depth", "1")
    assert git(clone / "libs/mod-marker", "rev-parse", "HEAD") == before
    # A remote sent that commit, as the shallow file shows, although no branch leads to it.
    inner = clone / "libs/mod-marker"
    for command in ("departure", "receipt"):
        assert row(checks(clone, command, code=0)) is None
    # The same with a global fetch setting for an absent remote, unless it left a ref.
    env["GIT_CONFIG_GLOBAL"] = str(absent)
    assert row(checks(clone, "departure", code=0)) is None
    git(inner, "update-ref", "refs/remotes/upstream/pr/7", "HEAD")
    assert row(checks(clone, "departure", code=2)) == SHALLOW
    git(inner, "update-ref", "-d", "refs/remotes/upstream/pr/7")
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    # Without a usable remote or a regular list, the file proves nothing.
    settings = Path(git(inner, "rev-parse", "--absolute-git-dir")) / "config"
    kept = settings.read_bytes()
    git(inner, "remote", "set-url", "origin", ".")
    assert row(checks(clone, "departure", code=2)) == SHALLOW
    settings.write_bytes(kept)
    listed = settings.with_name("shallow")
    listed.rename(listed.with_name("moved"))
    listed.symlink_to("moved")
    assert row(checks(clone, "departure", code=2)) == SHALLOW
    listed.unlink()
    listed.with_name("moved").rename(listed)
    assert row(checks(clone, "departure", code=0)) is None
    # A commit made on top is not listed, and nothing shows that anyone else has it.
    git(clone, "switch", "-c", "shallow")
    git(inner, "commit", "--allow-empty", "-m", "local")
    git(clone, "add", "libs/mod-marker")
    git(clone, "commit", "-m", "pointer")
    git(clone, "push", "-u", "origin", "shallow")
    for command in ("departure", "receipt"):
        assert row(checks(clone, command, code=2)) == SHALLOW
    git(inner, "checkout", before)
    git(clone, "switch", "main")
    git(clone, "branch", "-D", "shallow")
    # Without a depth, a fetch by ID leaves no trace. The hint names the way out.
    git(clone, "submodule", "deinit", "-q", "-f", "--all")
    shutil.rmtree(clone / ".git/modules")
    git(clone, "config", "submodule.libs/mod-marker.url", (root / "seed.git").as_uri())
    git(clone, "config", "-f", ".gitmodules", "submodule.libs/mod-marker.shallow", "true")
    git(clone, "commit", "-qam", "shallow")
    git(clone, "submodule", "update", "--init")
    assert git(inner, "rev-parse", "HEAD") == before
    assert before not in (clone / ".git/modules/libs/mod-marker/shallow").read_text()
    assert row(checks(clone, "departure", code=2)) == SHALLOW
    assert HINTS[SHALLOW].encode() in run(clone, "departure", code=2)
    git(inner, "fetch", "-q", "--unshallow")
    assert row(checks(clone, "departure", code=1)) is None  # Only the new local commit.
    git(clone, "reset", "-q", "--hard", "origin/main")
    print("ok shallow submodules")

    # An old checkout after a pull: the recorded commit was not even fetched.
    commit("newest")
    git(mod, "push", "-q", "origin", "main")
    record()
    git(clone, "pull", "-q", "--no-recurse-submodules")
    for command in ("departure", "receipt"):
        assert row(checks(clone, command, code=1)) == ELSEWHERE
    # A submodule that is not checked out adds no line.
    git(clone, "submodule", "deinit", "-f", "libs/mod-marker")
    for command in ("departure", "receipt"):
        assert row(checks(clone, command, code=0)) is None
    shutil.rmtree(clone)
    # Without a declaration it is an embedded repository, reported as such.
    commit("undeclared")
    git(top, "rm", "-q", "--cached", ".gitmodules")
    (top / ".git/info/exclude").write_text(".gitmodules\n")
    record()
    for command in ("departure", "receipt"):
        found = checks(top, command, code=1)
        assert row(found) is None and found["embedded_repos"]["status"] == "WARNING", found
    git(top, "add", "-f", ".gitmodules")
    git(top, "commit", "-m", "declared")
    git(top, "push")
    # A new link is a staged change until a commit records it.
    git(top, "update-index", "--force-remove", "libs/mod-marker")
    git(top, "commit", "-m", "removed")
    git(top, "add", "-f", "libs/mod-marker")
    assert row(checks(top, "departure", code=1)) is None
    git(top, "reset", "-q", "--soft", "HEAD~")
    run(top, "pause", "note")
    every(1, UNCACHED)
    print("ok commits elsewhere, absent folders and undeclared links")

    # Failures and limits are never clean. A stalled Git is not asked again.
    shim, log = root / "shim/git", root / "calls"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\n"
                    f"[ \"$GIT_DIR\" != .git ] || echo \"$*\" >> '{log}'\n"
                    "case \"$MODE.$GIT_DIR. $* \" in\n"
                    "stall..git.*' rev-list '*|*slow..git.*' config '*) exec sleep 30;;\n"
                    "fail..git.*' rev-list '*|cut..git.*' --is-shallow-repository '*) exit 3;;\n"
                    "list.*' ls-tree -z --full-tree '*mod-marker*) exit 3;;\n"
                    "lost..git.*' remote '*) rm -f \"$MARKER\";;\n"
                    "esac\n"
                    f"exec '{real_git}' \"$@\"\n")
    shim.chmod(0o700)
    slow = dict(PATH=f"{shim.parent}{os.pathsep}{env['PATH']}")
    for mode in ("stall", "slow"):
        for command in ("departure", "receipt"):
            log.write_text("")
            found = checks(top, command, code=2, **slow, MODE=mode, JALONNE_GIT_TIMEOUT="1")
            assert row(found) == STALLED, found
            last = log.read_text().splitlines()[-1]
            assert (" rev-list " if mode == "stall" else " config ") in last, last
    for mode in ("fail", "cut", "list"):
        every(2, FAILED, **slow, MODE=mode)
    # A .git lost meanwhile must not turn the outer repository into the answer.
    marker = mod / ".git"
    usable = marker.read_bytes()
    for command in ("departure", "receipt"):
        found = checks(top, command, code=2, **slow, MODE="lost", MARKER=str(marker))
        assert row(found) not in (None, UNCACHED), found
        marker.write_bytes(usable)
    print("ok failures, timeouts and a lost .git")

    # The number of processes follows the submodules, with a limit for each of them.
    git(mod, "push", "-q", "origin", "main")
    (store / "config").write_bytes(config.replace(str(root / "seed.git").encode(),
                                                  b"https://example.invalid/lib"))
    log.write_text("")
    every(0, **slow)
    assert len(log.read_text().splitlines()) == 6 * 3
    names = [f"libs/n{number:02}" for number in range(70)]
    recorded = git(mod, "rev-parse", "HEAD")
    with (top / ".gitmodules").open("a") as declared:
        for name in names:
            declared.write(f'[submodule "{name}"]\n\tpath = {name}\n\turl = https://example.invalid/lib\n')
            git(top, "update-index", "--add", "--cacheinfo", f"160000,{recorded},{name}")
            (top / name).mkdir()
            (top / name / ".git").write_text(f"gitdir: {store}\n")
    git(top, "add", "-f", ".gitmodules")
    record()
    log.write_text("")
    assert row(checks(top, "departure", code=0, **slow)) is None
    assert len(log.read_text().splitlines()) == 71 * 3
    # The first finding ends the search.
    git(mod, "update-ref", "-d", "refs/remotes/origin/main")
    git(mod, "update-ref", "refs/remotes/origin/other", git(root / "seed.git", "rev-list", "--max-parents=0", "main"))
    # As after the server renamed its default branch.
    git(mod, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    log.write_text("")
    assert row(checks(top, "departure", code=1, **slow)) == UNCACHED
    assert len(log.read_text().splitlines()) == 6 # One more confirms the finding.
    for name in names:
        shutil.rmtree(top / name)
    git(top, "rm", "-q", "--cached", *names)
    record()
    with (store / "config").open("a") as file:
        for number in range(200):
            (root / f"r{number}").mkdir()
            file.write(f'[remote "r{number}"]\n\turl = {root / f"r{number}"}\n'
                       f'\tfetch = +refs/heads/*:refs/remotes/r{number}/*\n')
    for command in ("departure", "receipt"):
        log.write_text("")
        assert row(checks(top, command, code=2, **slow)) == FAILED
        assert len(log.read_text().splitlines()) <= 32
    (store / "config").write_bytes(config)
    print("ok bounded number of Git processes")

    # A clone limited to one branch has submodules limited to one, and the project here
    # records a published commit of another. Following the hint is enough.
    library, project = root / "library", root / "project"
    for path in (library, project):
        git(root, "init", "-q", "-b", "main", path)
        git(path, "commit", "-q", "--allow-empty", "-m", "base")
        git(root, "init", "-q", "--bare", "-b", "main", f"{path}.git")
        git(path, "remote", "add", "origin", f"{path}.git")
    git(library, "switch", "-q", "-c", "dev")
    git(library, "commit", "-q", "--allow-empty", "-m", "dev")
    git(library, "push", "-q", "origin", "main", "dev")
    git(project, "submodule", "add", "-q", "-b", "dev", (root / "library.git").as_uri(), "lib")
    git(project, "commit", "-qm", "lib")
    git(project, "push", "-q", "-u", "origin", "main")
    recorded = git(project, "rev-parse", "HEAD:lib")

    def advice(copy, wanted):
        """Both reports give the same row and hint."""
        # The library has a file:// address, which is a WARNING of its own. Departure
        # also exits 2 in a shallow project.
        found = checks(copy, "receipt", code=1)
        assert row(found) == (UNCACHED if wanted else None), found
        assert found.get("submodule_uncached", {}).get("hint") == wanted, found
        lines = sp.run([binary, "departure"], cwd=copy, env=env, capture_output=True,
                       timeout=60).stdout.decode().splitlines()
        shown = [after.strip() for line, after in zip(lines, lines[1:])
                 if " submodule_uncached " in line]
        assert shown == ([wanted] if wanted else []), lines

    for options in (("--depth", "1"), ("--single-branch",), ("--depth", "1", "--shallow-submodules")):
        copy = root / "copy"
        git(root, "clone", "-q", *options, "--recurse-submodules",
            (root / "project.git").as_uri(), copy)
        inner = copy / "lib"
        if "--shallow-submodules" in options:
            advice(copy, None)
            git(inner, "fetch", "-q", "--unshallow")
        advice(copy, LEFT_OUT)
        # Neither a push nor a plain fetch helps.
        git(inner, "push", "-q", "origin", "HEAD:dev")
        git(inner, "fetch", "-q")
        advice(copy, LEFT_OUT)
        # A remote that is the submodule itself changes nothing, limited or not.
        settings = Path(git(inner, "rev-parse", "--absolute-git-dir")) / "config"
        kept = settings.read_bytes()
        git(inner, "remote", "add", "-t", "main", "self", ".")
        advice(copy, LEFT_OUT)
        git(inner, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
        advice(copy, HINTS[UNCACHED])
        settings.write_bytes(kept)
        git(inner, "remote", "set-branches", "origin", "*")
        git(inner, "fetch", "-q", "origin")
        advice(copy, None)
        # A commit that nobody pushed keeps the line until the push that the hint ends with.
        git(inner, "remote", "set-branches", "origin", "main")
        git(inner, "update-ref", "-d", "refs/remotes/origin/dev")
        git(inner, "commit", "-q", "--allow-empty", "-m", "local")
        git(copy, "commit", "-qam", "local")
        git(copy, "push", "-q", "origin", "HEAD:main")
        advice(copy, LEFT_OUT)
        git(inner, "remote", "set-branches", "origin", "*")
        git(inner, "fetch", "-q", "origin")
        advice(copy, HINTS[UNCACHED])
        listed, = git(copy, "submodule", "status", "--cached").splitlines()
        local = listed.split()[0].lstrip("+-")
        assert local != recorded
        git(inner, "push", "-q", "origin", f"{local}:refs/heads/fresh")
        advice(copy, None)
        git(inner, "push", "-q", "origin", ":refs/heads/fresh")
        git(project, "push", "-q", "--force", "origin", "main")
        shutil.rmtree(copy)
    print("ok submodules limited to some branches")

    # How many of the modified entries are submodules, without a name.
    git(mod, "fetch", "-q", "origin")
    reset()
    changes = "submodule_changes"
    def modified(count, submodules, **extra):
        for cwd in (top, top / "plain"):
            for command in ("departure", "receipt"):
                found = checks(cwd, command, code=1 if count else 0, **extra)
                text = submodules if type(submodules) is str else (
                    f"{submodules} of the modified entries " +
                    ("is a submodule" if submodules == 1 else "are submodules"))
                assert row(found, changes) == (("SKIPPED", text) if submodules else None), found
                if command == "departure":
                    assert found["modified"]["detail"] == str(count), found
                else:
                    assert found["unstaged"]["status"] == ("WARNING" if count else "PASS"), found

    modified(0, None)
    (top / "plain/file").write_text("edit\n")
    modified(1, None)
    git(mod, "checkout", "-q", "HEAD~")
    modified(2, 1)
    for command in ("departure", "receipt"):
        assert b"git diff HEAD --ignore-submodules=none --submodule" in run(top, command, code=1)
    git(top, "checkout", "-q", "plain/file")
    modified(1, 1)
    # A new time stamp alone is no edit, and a filter must not run to find out.
    os.utime(top / "plain/file", (1, 1))
    modified(1, 1)
    # Edits inside the submodule stay out of scope, and a missing folder is an entry.
    git(mod, "checkout", "-q", "main")
    (mod / "file").write_text("inside\n")
    modified(0, None)
    git(mod, "checkout", "-q", "file")
    mod.rename(root / "away")
    modified(1, 1)
    (root / "away").rename(mod)
    git(mod, "checkout", "-q", "HEAD~")
    # One listing of the index serves every check before the closing scan: in departure,
    # that of its first scan. Without a link in it, no second scan looks for submodules.
    simple = root / "simple"
    git(root, "init", "-q", "-b", "main", simple)
    (simple / "file").write_text("text\n")
    git(simple, "add", "file")
    git(simple, "commit", "-qm", "one")
    (simple / "file").write_text("edit\n")
    shim.write_text(f"#!/bin/sh\necho \" $* \" >> '{log}'\nexec '{real_git}' \"$@\"\n")
    for cwd, scans in ((simple, 0), (top, 1)):
        for lists, *command in ((1, "departure", "--json"),
                                (2, "receipt", "--offline", "--json")):
            log.write_text("")
            found = json.loads(sp.run([binary, *command], cwd=cwd, env={**env, **slow},
                                      capture_output=True, timeout=60).stdout)["checks"]
            asked = log.read_text()
            assert (asked.count("--format=%(objectmode)"), asked.count(" diff-files ")) == (
                lists, scans), asked
            rows = {item["id"]: item["detail"] for item in found}
            assert ("submodule_changes" in rows) == bool(scans), rows
    shim.write_text("#!/bin/sh\n"
                    "case \" $* \" in *' diff-files '*) exit 3;; esac\n"
                    f"exec '{real_git}' \"$@\"\n")
    modified(1, "cannot tell how many modified entries are submodules", **slow)
    # The teammate's update is recorded and fetched. Committing the folder undoes it.
    assert row(checks(top, "departure", code=1)) is None
    git(top, "commit", "-qam", "rewind")
    git(top, "push", "-q")
    run(top, "pause", "note")
    every(0)
    print("ok modified submodule entries")

    # The shallow list does not name the server that sent a commit. After a change of
    # address, a commit that only the old server has must not count as found.
    moved = root / "moved"
    moved.mkdir()
    author = moved / "author"
    git(moved, "init", "-q", "-b", "main", author)
    old, new, project = (moved / f"{name}.git" for name in ("old", "new", "project"))
    for path in (old, project):
        git(moved, "init", "-q", "--bare", "-b", "main", path)
    git(author, "commit", "-q", "--allow-empty", "-m", "base")
    git(author, "push", "-q", old, "main")
    git(moved, "clone", "-q", "--bare", old, new)
    git(author, "commit", "-q", "--allow-empty", "-m", "only on the old server")
    git(author, "push", "-q", old, "main")
    wanted = git(author, "rev-parse", "HEAD")
    # Git leaves the name and password out of the address that it logs for a clone.
    addresses = moved / "config"
    git(moved, "config", "--file", addresses, f"url.{old.as_uri()}.insteadOf",
        "https://name:word@example.invalid/old")
    git(moved, "config", "--file", addresses, f"url.{new.as_uri()}.insteadOf",
        "https://example.invalid/new")
    env["GIT_CONFIG_GLOBAL"] = str(addresses)
    work = moved / "work"
    git(moved, "clone", "-q", project, work)
    git(work, "submodule", "add", "-q", "https://name:word@example.invalid/old", "lib")
    git(work, "commit", "-qm", "lib")
    git(work, "push", "-q", "-u", "origin", "HEAD:main")

    def judged(copy, code, wanted, hint=None):
        for command in ("departure", "receipt"):
            assert row(checks(copy, command, code=code)) == wanted
            assert not hint or f" {hint}\n".encode() in run(copy, command, code=code)
        run(copy, "pause", "note")
        saved, = [item for item in json.loads(sp.run(
            [binary, "sweep", "--json"], cwd=root, env=env, capture_output=True,
            timeout=60).stdout)["projects"] if item["saved"]["root"] == str(copy)]
        assert (saved["status"], saved["submodule_uncached"]) == {
            None: ("CLEAN", False), UNCACHED: ("REVIEW", True),
            SHALLOW: ("UNKNOWN", None)}[wanted], saved

    copies = []
    for tip in ("recorded", "newer"):
        if tip == "newer":  # Then no cached branch leads to the recorded commit.
            git(author, "commit", "-q", "--allow-empty", "-m", "newer")
            git(author, "push", "-q", old, "main")
        for refs in ("files", "reftable"):
            copy = moved / f"{tip}-{refs}"
            env["GIT_DEFAULT_REF_FORMAT"] = refs
            git(moved, "clone", "-q", "--recurse-submodules", "--shallow-submodules",
                project.as_uri(), copy)
            del env["GIT_DEFAULT_REF_FORMAT"]
            inner = copy / "lib"
            assert git(inner, "rev-parse", "HEAD") == wanted
            assert wanted in (copy / ".git/modules/lib/shallow").read_text()
            judged(copy, 0, None)
            # Later work in the submodule does not change where the commit came from.
            git(inner, "fetch", "-q")
            git(inner, "switch", "-q", "main")
            git(inner, "switch", "-q", "--detach", wanted)
            judged(copy, 0, None)
            copies.append(copy)
    # Another folder on the same server is another address.
    inner = copies[-1] / "lib"
    git(inner, "remote", "set-url", "origin", "https://name:word@example.invalid/old2")
    judged(copies[-1], 2, SHALLOW, HINTS[SHALLOW])
    git(inner, "remote", "set-url", "origin", "https://name:word@example.invalid/old")
    judged(copies[-1], 0, None)
    git(work, "submodule", "set-url", "lib", "https://example.invalid/new")
    git(work, "commit", "-qam", "new address")
    git(work, "push", "-q", "origin", "HEAD:main")
    for copy in copies:
        inner = copy / "lib"
        git(copy, "pull", "-q", "--no-recurse-submodules")
        git(copy, "submodule", "sync", "-q")
        if copy.name.startswith("newer"):
            # The list alone cannot tell which server sent the commit.
            judged(copy, 2, SHALLOW, HINTS[SHALLOW])
        # The step that the guide gives, then the one in the hint. The new server lacks the
        # commit, so its cut stays, but the cached branches have their full history.
        for options in ((), ("--unshallow",)):
            git(inner, "fetch", "-q", *options, "--prune")
            assert wanted in (copy / ".git/modules/lib/shallow").read_text()
            judged(copy, 1, UNCACHED, REFUSED)
    # Only once, because the new server keeps the commit afterwards.
    refused = sp.run(["git", "push", "origin", f"{wanted}:refs/heads/found"], cwd=inner,
                     env=env, capture_output=True, timeout=30)
    assert refused.returncode and b"shallow update not allowed" in refused.stderr, refused
    git(inner, "fetch", "-q", "--unshallow", "https://name:word@example.invalid/old")
    judged(copy, 1, UNCACHED, HINTS[UNCACHED])
    git(inner, "push", "-q", "origin", f"{wanted}:refs/heads/found")
    judged(copy, 0, None)
    print("ok shallow submodules whose address changed")
