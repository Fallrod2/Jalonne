"""A tag kept only by the cached refs of this same repository is not published."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
HOSTED = "https://example.invalid/private-marker.git"
ALL = "+refs/heads/*:refs/remotes/{}/*"


def git(*args, cwd=None, stdin=None):
    proc = sp.run(["git", "-c", "maintenance.auto=false", *args], cwd=cwd or repo, env=env,
                  input=stdin, capture_output=True, timeout=30)
    assert not proc.returncode, (args, proc.stderr)
    return proc.stdout.decode().strip()


def departure(code, *extra, path=None):
    proc = sp.run([binary, "departure", *extra, "--json"], cwd=root if extra else repo,
                  env=dict(env, PATH=path or env["PATH"]), capture_output=True, timeout=30)
    assert proc.returncode == code, (proc.returncode, proc.stdout, proc.stderr)
    assert b"private-marker" not in proc.stdout + proc.stderr
    return {c["id"]: (c["status"], c["detail"]) for c in json.loads(proc.stdout)["checks"]}


def tags(status, outside, total=1, note="", path=None):
    detail = f"{total} total, {outside} outside cached remote branches, 0 without a commit{note}"
    code = {"PASS": 0, "WARNING": 1, "UNKNOWN": 2}[status]
    for extra in ((), ("--project", "work tree")):
        rows = departure(code, *extra, path=path)
        assert rows["tags"] == (status, detail), rows
    return rows


def remote(name, url, *fetch):
    git("config", f"remote.{name}.url", url)
    with (repo / ".git" / "config").open("a") as config:  # One write for all refspecs.
        config.write(f'[remote "{name}"]\n')
        config.writelines(f"\tfetch = {spec}\n" for spec in fetch or (ALL.format(name),))


def reset():
    """Keep one hosted remote that holds main, and a tag held by nothing."""
    (repo / ".git" / "config").write_text(settings)
    extra = [line for line in git("for-each-ref", "--format=%(refname)").splitlines()
             if line not in ("refs/heads/main", "refs/tags/private-marker")]
    if extra:  # One process for all of them; a symbolic ref is deleted, not its target.
        git("update-ref", "--no-deref", "--stdin",
            stdin="".join(f"delete {line}\n" for line in extra).encode())
    remote("school", HOSTED)
    git("update-ref", "refs/remotes/school/main", "main")


def fetch(name, branch="work"):
    """Let Git itself write the cached refs, then delete the branch."""
    git("branch", branch, "private-marker")
    git("fetch", "--no-tags", name)
    git("branch", "-D", branch)
    assert git("for-each-ref", "--contains", "private-marker", "refs/remotes")


with tempfile.TemporaryDirectory(prefix="jalonne-same-remote-tags-") as directory:
    top = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(top), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    for object_format in ("sha1", "sha256"):
        root = top / object_format
        repo, other = root / "work tree", root / "other"
        root.mkdir()
        env["XDG_STATE_HOME"] = str(root / "state")
        git("init", "-b", "main", f"--object-format={object_format}", repo, cwd=root)
        git("commit", "--allow-empty", "-m", "base")
        git("config", "branch.main.remote", "school")
        git("config", "branch.main.merge", "refs/heads/main")
        git("tag", "private-marker", git("commit-tree", "main^{tree}", "-p", "main", "-m", "work"))
        sp.run([binary, "pause"], cwd=repo, env=env, check=True, capture_output=True, timeout=30)

        settings = (repo / ".git" / "config").read_text()
        reset()
        tags("WARNING", 1)
        git("update-ref", "refs/remotes/school/work", "private-marker")
        tags("PASS", 0)

        # Each fetch copies local work into refs that no other repository holds.
        cases = {
            "default": [ALL.format("self")],
            "several": ["+refs/heads/none*:refs/remotes/none/*", ALL.format("mine")],
            "exact": ["+refs/heads/work:refs/remotes/mine/one"],
            "short": ["work:remotes/mine/one"],
            "partial name": ["refs/heads/w*:refs/remotes/mine/w*"],
            "negative": [ALL.format("mine"), "^refs/heads/ma*"],
            "nested in a hosted name": [ALL.format("school/me")],
            "above refs/remotes": ["+refs/heads/*:refs/*"],
        }
        for case, specs in cases.items():
            for url in (".", str(repo)):
                reset()
                remote("self", url, *specs)
                fetch("self", "remotes/x/work" if case.startswith("above") else "work")
                tags("WARNING", 1)
        # The remote HEAD resolves to the branch but is not a refspec target.
        reset()
        remote("school/me", ".", "+refs/heads/work:refs/remotes/school/me/work")
        fetch("school/me")
        git("symbolic-ref", "refs/remotes/school/me/HEAD", "refs/remotes/school/me/work")
        tags("WARNING", 1)
        # A hosted copy still counts, also beside refs written elsewhere or a mirror.
        for spec in (ALL.format("self"), "+refs/heads/*:refs/cached/*", "+refs/*:refs/*"):
            reset()
            remote("self", ".", spec)
            tags("WARNING", 1)
            git("update-ref", "refs/remotes/school/work", "private-marker")
            git("fetch", "--update-head-ok", "self")
            tags("PASS", 0)
        print("ok", object_format, "refs fetched from this repository are not evidence")

        # A push address is enough, and a remote elsewhere keeps its result.
        for url, push, status in ((HOSTED, ".", "WARNING"), (HOSTED, None, "PASS"),
                                  ("../other", None, "PASS"), (str(root / "absent"), None, "PASS")):
            reset()
            if not other.exists():
                git("clone", "--bare", repo, other)
            remote("backup", url)
            if push:
                git("config", "remote.backup.pushurl", push)
            git("update-ref", "refs/remotes/backup/work", "private-marker")
            tags(status, int(status == "WARNING"))
        print("ok", object_format, "push addresses count, other repositories are unaffected")

        # A remote without an address cannot be judged. It matters only if it holds a tag.
        for name in ("backup", "school/me"):
            reset()
            git("config", f"remote.{name}.fetch", ALL.format(name))
            tags("WARNING", 1)
            git("update-ref", f"refs/remotes/{name}/work", "private-marker")
            tags("UNKNOWN", 1, note=", remotes not compared")
            git("update-ref", "refs/remotes/school/work", "private-marker")
            tags("PASS", 0)
        print("ok", object_format, "a remote that cannot be judged never vouches for a tag")

    # The branch evidence has the same overlap.
    reset()
    remote("school/me", ".")
    git("branch", "work", "private-marker")
    git("fetch", "--no-tags", "school/me")
    rows = departure(2)
    assert rows["other_branches"] == ("UNKNOWN", "1 total, 0 ahead or divergent, 0 behind, "
                                      "1 without cached upstream"), rows
    assert rows["tags"][0] == "WARNING", rows
    git("switch", "work")
    assert departure(2)["current_branch"][0] == "UNKNOWN"
    git("update-ref", "refs/remotes/school/work", "work")
    rows = departure(0)
    assert rows["current_branch"] == ("PASS", "commits on a cached remote branch"), rows
    git("switch", "main")
    print("ok branches do not count refs of a nested remote either")

    def sweep(code, local, same):
        proc = sp.run([binary, "sweep", "--json"], cwd=root, env=env, capture_output=True,
                      timeout=30)
        assert proc.returncode == code, (proc.returncode, proc.stdout, proc.stderr)
        row, = json.loads(proc.stdout)["projects"]
        assert (row["upstream_local_path"], row["upstream_same_repository"]) == (local, same), row

    # An upstream of the hosted remote can name a ref that another remote writes.
    folder = root / "folder"
    git("init", "--bare", f"--object-format={object_format}", folder, cwd=root)
    for name, url, specs in (("school/me", ".", ()), ("self", ".", (ALL.format("school/me"),)),
                             ("first", ".", (ALL.format("school/me"),)),
                             ("self", ".", ("refs/heads/work:remotes/school/me/work",)),
                             ("school/usb", str(folder), (ALL.format("school/me"),)),
                             ("backup", str(folder), ())):
        own, nested = url == ".", name != "backup"
        reset()
        remote(name, url, *specs)
        git("branch", "work", "private-marker")
        if not own:
            git("push", name, "work")
        git("fetch", "--no-tags", name)
        git("update-ref", "refs/remotes/school/me/work", "work")
        git("config", "branch.work.remote", "school")
        git("config", "branch.work.merge", "refs/heads/me/work")
        rows = departure(int(own))
        assert (", 1 matching only this same repository" in rows["other_branches"][1]) == own, rows
        assert ("other_remotes" in rows) == (nested and not own), rows
        git("switch", "work")
        rows = departure(int(own))
        assert rows["current_branch"][0] == ("WARNING" if own else "PASS"), rows
        assert ("upstream_remote" in rows) == nested, rows
        sp.run([binary, "pause"], cwd=repo, env=env, check=True, capture_output=True, timeout=30)
        sweep(int(own), nested, own)
        git("switch", "main")
        git("branch", "-D", "work")
    # A folder below the name of a hosted remote is still only a folder.
    reset()
    remote("school/usb", str(folder))
    git("branch", "work", "private-marker")
    git("push", "-u", "school/usb", "work")
    assert departure(0)["other_remotes"][1].startswith("1 only on a local path")
    git("update-ref", "refs/remotes/school/work", "work")
    assert "other_remotes" not in departure(0)
    git("branch", "-D", "work")
    sp.run([binary, "pause"], cwd=repo, env=env, check=True, capture_output=True, timeout=30)
    print("ok a cached ref that another remote writes follows that remote")

    # A failed query is unknown, and the process count follows the remotes only.
    wrapper, log = top / "bin" / "git", top / "calls"
    wrapper.parent.mkdir()
    path = f"{wrapper.parent}{os.pathsep}{env['PATH']}"
    plain = f"#!/bin/sh\necho >> '{log}'\nexec '{shutil.which('git')}' \"$@\"\n"

    def shim(case=""):
        wrapper.write_text(plain.replace("exec ", case + "\nexec "))
        wrapper.chmod(0o700)

    for pattern, detail in (
            ("*' config -z --get-regexp ^remote'*", "cannot compare tags with cached remote branches"),
            ("*' remote -v'", "1 total, 1 outside cached remote branches, 0 without a commit, "
                              "remotes not compared"),
            ("*' --git-dir=. '*--git-common-dir", "1 total, 1 outside cached remote branches, "
                                                  "0 without a commit, remotes not compared")):
        for action in ("kill -9 $$", "exit 3"):
            if action == "exit 3" and "git-dir" in pattern:
                continue  # Its files still identify it, see same_remote.py.
            reset()
            remote("self", ".")
            fetch("self")
            shim(f'case "$*" in {pattern}) {action};; esac')
            killed = "" if action == "exit 3" else "Git process was killed"
            assert departure(2, path=path)["tags"] == (
                "UNKNOWN", detail if not killed else killed if "compare tags" in detail else
                f"{detail}, {killed}")
    shim()

    def calls(status, outside, total):
        log.write_text("")
        tags(status, outside, total, path=path)
        return log.read_text().count("\n")

    reset()
    remote("self", ".")
    fetch("self")
    before = calls("WARNING", 1, 1)
    oid = git("rev-parse", "private-marker")
    git("update-ref", "--stdin", stdin="".join(
        f"create refs/tags/t{i} {oid}\ncreate refs/heads/b{i} main\n"
        f"create refs/remotes/self/b{i} {oid}\n" for i in range(200)).encode())
    with (repo / ".git" / "config").open("a") as config:
        for i in range(200):
            config.write(f'[branch "b{i}"]\n\tremote = school\n\tmerge = refs/heads/main\n')
    assert calls("WARNING", 201, 201) == before > 0
    print("ok failed queries are unknown and 200 more tags and branches cost no process")

    # Repeated refspecs cost nothing. Beyond the documented limit nothing is claimed.
    reset()
    config, saved = repo / ".git" / "config", (repo / ".git" / "config").read_text()
    row = "\tfetch = +refs/heads/work:refs/remotes/{}\n"
    section = '[remote "self"]\n\turl = .\n'
    config.write_text(saved + section + row.format("self/x") * 500)
    tags("WARNING", 1)
    for count in (99, 100):  # Plus one for the HEAD of the remote.
        config.write_text(saved + section + "".join(row.format(f"self/{i}") for i in range(count)))
        git("update-ref", "refs/remotes/self/1", "private-marker")
        if count == 99:
            tags("WARNING", 1)
        else:
            rows = departure(2)
            assert rows["tags"] == ("UNKNOWN", "cannot compare tags with cached remote branches"), rows
    # Every counted refspec repeats the exclusions, and all of them fit.
    git("branch", "work", "private-marker")
    hosted = "".join(row.format(f"school/{i}") for i in range(20))
    text = saved + section + "".join(row.format(f"self/{i}") for i in range(99))
    config.write_text(text + f'[remote "more"]\n\turl = {HOSTED}\n{hosted}')
    git("update-ref", "refs/remotes/school/work", "work")
    rows = departure(0)
    assert rows["other_branches"][1].endswith(", 1 on a cached remote branch"), rows
    git("branch", "-D", "work")
    git("update-ref", "-d", "refs/remotes/school/work")
    git("update-ref", "-d", "refs/remotes/self/1")
    # The text of the options is limited as well.
    for length, status in ((100, "WARNING"), (4000, "UNKNOWN")):
        names = ("/".join([f"{i}" + "x" * 90] * (length // 90)) for i in range(5))
        config.write_text(saved + section + "".join(row.format("self/" + n) for n in names))
        assert departure(1 if status == "WARNING" else 2)["tags"][0] == status
    print("ok exclusions are bounded")
