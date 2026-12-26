"""Files in a submodule folder without a usable .git belong to no repository.

Git then answers for the outer project and never mentions them. It is just as
silent about a repository there whose HEAD leads to no commit."""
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


def git(cwd, *args):
    return sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=cwd,
                  check=True, capture_output=True, timeout=15).stdout.decode()


def run(cwd, *args, code=0, **extra):
    proc = sp.run([binary, *args], cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode in (code if type(code) is tuple else (code,)), (args, cwd, proc.returncode, proc.stdout, proc.stderr)
    assert b"libs" not in proc.stdout or args[0] not in ("departure", "receipt"), proc.stdout
    return proc.stdout


def advised(cwd, code, report, **extra):
    """Receipt gives this advice, in both outputs, and none on a folder it cannot judge.

    report is the JSON receipt of the same folder, unchanged since."""
    lines = run(cwd, "receipt", code=code, **extra).decode().splitlines()
    for item in report["checks"]:
        if item["id"] in ("repository", "submodule_files", "submodule_commit"):
            hint = COPY.get((item["id"], item["detail"]))
            assert item.get("hint") == hint, item
            row, = [i for i, line in enumerate(lines) if line.split()[1:2] == [item["id"]]]
            assert (lines[row + 1] == f"  hint: {hint}") == bool(hint), lines


def parsed(cwd, *args, code, **extra):
    return json.loads(run(cwd, *args, "--json", code=code, **extra))


def by_id(report):
    return {item["id"]: (item["status"], item["detail"]) for item in report["checks"]}


def checks(cwd, *args, code, **extra):
    return by_id(parsed(cwd, *args, code=code, **extra))


def submodules(found):
    return {name: found[name] for name in ("submodule_files", "submodule_commit") if name in found}


def outer(code=0, detail=None, row="CLEAN", **extra):
    """The outer project from its top, a plain folder and its saved entry."""
    name = "submodule_commit" if detail == bare else "submodule_files"
    wanted = {name: ("UNKNOWN", detail)} if detail else {}
    for cwd in (top, top / "plain"):
        for command in ("departure", "receipt"):
            report = parsed(cwd, command, code=code, **extra)
            found = by_id(report)
            assert submodules(found) == wanted, (command, found)
            assert "FAIL" not in {status for status, _ in found.values()}, found
        advised(cwd, code, report, **extra)
    found = checks(root, "departure", "--project", "outer", code=code, **extra)
    assert submodules(found) == wanted, found
    # Run from the folder: a saved project never depends on the current directory.
    cwd = folder if folder.is_dir() and os.access(folder, os.X_OK) else root
    saved, = json.loads(run(cwd, "sweep", "--json", code=code, **extra))["projects"]
    assert saved["status"] == row and saved["current"], saved
    assert (saved["submodule_files"], saved["submodule_no_commit"]) == {
        None: (False, False), loose: (True, None), bare: (False, True)}.get(detail, (None, None))
    assert saved["reason"] == (None if code < 2 else {
        loose: "submodule_unusable", bare: "submodule_no_commit"}.get(detail, "query_failed")), saved


def views(detail=None, brief=None, null=False, counts="clean"):
    """Pause, resume and the dashboard warn in departure's words and still exit 0."""
    flags = [None, None] if null else {
        None: [False, False], loose: [True, None], bare: [False, True]}.get(detail, [None, None])
    warning = f"Warning  {detail}, run j departure\n".encode()
    for cwd in (top, top / "plain"):
        for args in (("pause", "--keep-note"), ("resume",)):
            text = run(cwd, *args)
            assert text.count(warning) == bool(detail), text
            assert detail or b"Warning" not in text, text
        text = run(cwd, "--plain").decode()
        following = text.split("NEXT")[1].splitlines()[0].strip()
        assert counts in text and (f"            {detail}\n" in text) == bool(detail), text
        assert (following == "j departure") == bool(detail), text
        assert detail or "submodule" not in text, text
        for args in (("pause", "--keep-note"), ("resume",), ("dashboard",)):
            report = json.loads(run(cwd, *args, "--json"))
            assert [report["submodule_files"], report["submodule_no_commit"]] == flags, report
            assert "submodule_files" not in report.get("session", {}), report
    assert b"submodule_" not in history.read_bytes()
    for rows, columns in ((14, 38), (24, 80)):
        (listed, cursor), (opened, _) = browse([binary, "-i"], top, {**env, "TERM": "xterm"},
                                               rows, columns, (b"\n",))
        assert listed[cursor[0]][cursor[1]] == ">", (listed, cursor)
        shown = brief if columns == 38 else detail
        assert ("            " + str(shown) in listed) == bool(detail), listed
        opened = " ".join(" ".join(opened).split())
        assert (f"Warning {detail}" in opened) == bool(detail), opened


def started(*args):
    """The commands of all Git processes that one Jalonne command starts."""
    trace = root / "views-trace"
    trace.unlink(missing_ok=True)
    run(top, *args, GIT_TRACE2_EVENT=str(trace))
    events = map(json.loads, trace.read_text().splitlines())
    return [event["argv"] for event in events if event["event"] == "start"]


def refused(cwd):
    """Nothing about the outer project is reported or saved."""
    before = history.read_bytes()
    found = checks(cwd, "departure", code=2)
    assert {name: status for name, (status, _) in found.items()} == {
        "live_remote": "SKIPPED", "scope": "SKIPPED", "repository": "UNKNOWN"}, found
    report = parsed(cwd, "receipt", code=2)
    found = by_id(report)
    assert list(found) == ["repository"] and found["repository"][0] == "UNKNOWN", found
    advised(cwd, 2, report)
    for args in (("pause", "note"), ("pause", "--keep-note"), ("pause", "note", "--json")):
        reply = run(cwd, *args, code=2)
    # Git itself refuses some folders that hold a damaged .git.
    assert json.loads(reply)["error_code"] in ("submodule_unusable", "worktree_unavailable")
    assert history.read_bytes() == before
    board = json.loads(run(cwd, "--json", code=2))
    assert board["current"] is None and board["repository_unreadable"] is True, board
    # Doctor and spec check already have another answer above a damaged .git.
    markers = [path / ".git" for path in (cwd, *cwd.parents) if top in path.parents]
    damaged = any(path.is_symlink() or path.is_file() or (path.is_dir() and any(path.iterdir()))
                  for path in markers)
    found = checks(cwd, "doctor", code=(1, 2) if damaged else 2)
    assert (found["worktree"][0] in ("FAIL", "UNKNOWN") if damaged else
            found["worktree"] == ("UNKNOWN", outside)), found
    assert not found.keys() & {"metadata", "filters", "remotes", "upstream"}, found
    for args in ((), ("--commit", git(top, "rev-parse", "HEAD").strip())):
        found = checks(cwd, "spec", "check", rules, *args, code=2)
        commit = found.pop("commit")
        assert commit[0] == "UNKNOWN" and (damaged or commit[1] == outside), commit
        assert found == {"required_file": ("UNKNOWN", "absent"),
                         "forbidden_path": ("UNKNOWN", "*.o")}, found


def described(cwd, name, code=0):
    """Git selects the right repository, as before."""
    assert "repository" not in checks(cwd, "departure", code=code)
    assert checks(cwd, "receipt", code=code)["repository"] == ("PASS", name)
    assert Path(json.loads(run(cwd, "--json"))["current"]["root"]).name == name
    report = json.loads(run(cwd, "doctor", "--json", code=(0, 1)))
    assert [item["status"] for item in report["checks"] if item["id"] == "worktree"] == ["PASS"]
    found = checks(cwd, "spec", "check", rules, code=1)
    assert found["commit"] == ("PASS", git(cwd, "rev-parse", "HEAD").strip()), found
    assert found["required_file"][0] == "FAIL" and found["forbidden_path"][0] == "PASS", found


loose = "files in a submodule folder without a usable .git"
bare = "submodule repository without a readable commit"
unread = "submodule folders unavailable"
outside = "submodule folder without a usable .git, Git only sees the outer project"
inside = "submodule folder without a usable .git"
# Departure and receipt print the same advice, to copy the folder before anything else.
COPY = {("repository", inside): "Copy this folder before any repair or git submodule update",
        ("submodule_files", loose): "Find it with git submodule status, copy it before any repair",
        ("submodule_commit", bare): "Run git log -1 in each submodule, copy the folder before any repair"}
with tempfile.TemporaryDirectory(prefix="jalonne-submodule-") as home:
    root = Path(home).resolve()
    history = root / ".local/state/jarvis/sessions.v1"
    rules = root / "handin.rules"
    rules.write_text("jarvis-spec 1\nrequire absent\nforbid *.o\n")
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    top, folder, away = root / "outer", root / "outer/libs/mod", root / "away"
    git(root, "init", "-b", "main", "leaf")
    git(root / "leaf", "commit", "--allow-empty", "-m", "leaf")
    git(root / "leaf", "remote", "add", "origin", "https://example.invalid/leaf")
    git(root / "leaf", "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "init", "-b", "main", "lib")
    (root / "lib/src").mkdir()
    (root / "lib/src/lib.c").write_text("one\n")
    git(root / "lib", "submodule", "add", root / "leaf", "deep")
    git(root / "lib", "config", "-f", ".gitmodules", "submodule.deep.url", "https://example.invalid/leaf")
    git(root / "lib", "add", ".")
    git(root / "lib", "commit", "-m", "lib")
    git(root, "init", "--bare", "-b", "main", "remote.git")
    git(root, "init", "-b", "main", top)
    git(top, "remote", "add", "origin", root / "remote.git")
    (top / "plain").mkdir()
    (top / "plain/file").touch()
    git(top, "submodule", "add", root / "lib", "libs/mod")
    # Others can fetch the recorded urls. The clone here uses its local sources.
    git(folder, "config", "submodule.deep.url", root / "leaf")
    git(top, "submodule", "update", "--init", "--recursive")
    git(top, "config", "-f", ".gitmodules", "submodule.libs/mod.url", "https://example.invalid/lib")
    git(top, "add", ".")
    git(top, "commit", "-m", "outer")
    git(top, "push", "-u", "origin", "main")
    run(top, "pause", "note")

    outer()
    views()
    described(folder / "src", "mod")
    marker, deep = folder / ".git", folder / "deep"
    usable = marker.read_bytes()
    marker.unlink()
    (folder / "src/lib.c").write_text("edited\n")
    (folder / "new.c").touch()
    assert not git(top, "status", "--porcelain"), "Git must hide the edit for this test"
    outer(2, loose, "UNKNOWN")
    views(loose, "submodule folder unusable")
    # Filters stop the scan before it lists the index. The folders still count.
    (top / ".git/info/attributes").write_text("* filter=any\n")
    git(top, "config", "filter.any.clean", "false")
    assert json.loads(run(top, "--json"))["submodule_files"] is True
    text = run(top, "resume", code=2)
    assert b"Warning  Git filters" in text and f"Warning  {loose}".encode() in text, text
    (top / ".git/info/attributes").unlink()
    git(top, "config", "--unset", "filter.any.clean")
    # An unfinished operation adds a second line, for which the smallest screen has no room.
    (top / ".git/MERGE_HEAD").write_text(git(top, "rev-parse", "HEAD"))
    for rows in (14, 15, 24):
        (listed, cursor), = browse([binary, "-i"], top, {**env, "TERM": "xterm"}, rows, 38, ())
        assert "            unfinished merge" in listed, listed
        assert ("            submodule folder unusable" in listed) == (rows > 14), listed
        assert listed[0].startswith("  JALONNE") and listed[cursor[0]][cursor[1]] == ">", listed
    text = run(top, "--plain")
    assert b"unfinished merge" in text and loose.encode() in text, text
    (top / ".git/MERGE_HEAD").unlink()
    for cwd in (folder, folder / "src"):
        refused(cwd)
        reply = json.loads(run(cwd, "pause", "--json", code=2))
        assert reply["error_code"] == "submodule_unusable", reply
    plain = run(folder, "departure", code=2)
    assert b"Git only sees the outer project" in plain and b"Copy this folder" in plain
    plain = run(top, "departure", code=2)
    assert b"git submodule status" in plain
    assert loose.encode() in run(root, "sweep", code=2)
    # An explicit repository is not the result of a search from this folder.
    chosen = dict(GIT_DIR=str(top / ".git"), GIT_WORK_TREE=str(top))
    found = checks(folder, "departure", code=2, **chosen)
    assert "repository" not in found and found["submodule_files"] == ("UNKNOWN", loose), found
    before = history.read_bytes()
    run(folder, "pause", "note", code=2, **chosen)
    assert history.read_bytes() == before
    found = checks(folder, "doctor", code=(0, 1), **chosen)
    assert found["worktree"][0] == "PASS", found
    assert checks(folder, "spec", "check", rules, code=1, **chosen)["commit"][0] == "PASS"
    # Neither a bare repository nor a .git directory has submodule folders.
    for cwd, named in ((root / "remote.git", {"GIT_DIR": "."}), (top / ".git", {})):
        assert checks(cwd, "spec", "check", rules, code=1, **named)["commit"][0] == "PASS"
    # A damaged index lists no link, so nothing excludes that this is one.
    index = (top / ".git/index").read_bytes()
    (top / ".git/index").write_bytes(b"junk")
    for cwd in (folder, top / "plain"):
        found = checks(cwd, "doctor", code=2)
        assert found["worktree"][0] == "UNKNOWN" and found["metadata"][0] == "FAIL", found
        found = checks(cwd, "spec", "check", rules, code=2)
        assert found["commit"] == ("UNKNOWN", unread) and found["required_file"][0] == "UNKNOWN"
    assert checks(top, "doctor", code=1)["worktree"][0] == "PASS"
    assert checks(top, "spec", "check", rules, code=1)["commit"][0] == "PASS"
    (top / ".git/index").write_bytes(index)
    # A nested submodule still has its own repository.
    described(deep, "deep", code=2)  # detached HEAD
    print("ok absent .git in a submodule folder")

    vacant = root / "vacant"
    vacant.mkdir()
    marker.mkdir()  # Git passes over an empty .git
    outer(2, loose, "UNKNOWN")
    refused(folder / "src")
    (marker / "config").touch()
    outer(2, loose, "UNKNOWN")
    refused(folder)
    (marker / "config").unlink()
    marker.rmdir()
    for text in (b"gitdir: ../../absent\n", b"junk\n", b""):
        marker.write_bytes(text)
        outer(2, loose, "UNKNOWN")
        refused(folder)
    marker.unlink()
    for target in ("absent", vacant):
        marker.symlink_to(target)
        outer(2, loose, "UNKNOWN")
        refused(folder)
        marker.unlink()
    marker.write_bytes(usable)
    store = top / ".git/modules/libs/mod"
    head = (store / "HEAD").read_bytes()
    (store / "HEAD").write_bytes(b"")
    outer(2, loose, "UNKNOWN")
    (store / "HEAD").write_bytes(head)
    outer()
    # Any kind of usable .git is accepted.
    marker.unlink()
    marker.symlink_to(store)
    outer()
    marker.unlink()
    marker.write_bytes(usable)
    print("ok empty, damaged and dangling .git")

    # HEAD names a branch without a commit, or a commit that cannot be read. Git
    # still reports a clean link: it could not compare anything.
    present = git(folder, "rev-parse", "HEAD").strip()
    kept = store / "objects" / present[:2] / present[2:]
    # A program configured in the submodule must not run, even to fetch a commit.
    ran, program = root / "ran", root / "program"
    program.write_text(f"#!/bin/sh\necho >> '{ran}'\nexit 1\n")
    program.chmod(0o700)
    config = (store / "config").read_bytes()
    with (store / "config").open("a") as file:
        file.write(f"[core]\n\tfsmonitor = {program}\n\tsshCommand = {program}\n"
                   f"\tpager = {program}\n\talternateRefsCommand = {program}\n"
                   f"\tgitProxy = {program}\n\thooksPath = {root}\n"
                   f"[alias]\n\trev-parse = !{program}\n[credential]\n\thelper = {program}\n"
                   f"[diff]\n\texternal = {program}\n"
                   f"[filter \"any\"]\n\tclean = {program}\n\tprocess = {program}\n"
                   f"[remote \"origin\"]\n\tpromisor = true\n\tuploadpack = {program}\n")
    outer()
    kept.rename(root / "kept")
    assert not git(top, "status", "--porcelain", "--ignore-submodules=dirty")
    outer(2, bare, "UNKNOWN")
    (root / "kept").rename(kept)
    (store / "HEAD").write_text("ref: refs/heads/none\n")
    assert not git(top, "status", "--porcelain", "--ignore-submodules=dirty")
    outer(2, bare, "UNKNOWN")
    assert not ran.exists(), "a program configured by a submodule ran"
    (store / "config").write_bytes(config)
    views(bare, "submodule without commit")
    assert b"git log -1" in run(top, "departure", code=2)
    assert bare.encode() in run(root, "sweep", code=2)
    # The outer repository has this branch, and Git must not look for it there.
    (store / "HEAD").write_text("ref: refs/heads/only-outside\n")
    git(top, "branch", "only-outside")
    common = dict(GIT_DIR=str(top / ".git"), GIT_WORK_TREE=str(top),
                  GIT_COMMON_DIR=str(top / ".git"), GIT_OBJECT_DIRECTORY=str(top / ".git/objects"))
    assert submodules(checks(top, "departure", code=2, **common)) == {
        "submodule_commit": ("UNKNOWN", bare)}
    git(top, "branch", "-D", "only-outside")
    (store / "HEAD").write_bytes(head)
    assert not submodules(checks(top, "departure", code=0, **common))
    # Its work tree setting does not matter to Git here either.
    git(top, "config", "--file", store / "config", "core.worktree", "../absent")
    outer()
    (store / "config").write_bytes(config)
    # A repository started in the folder of a submodule that was never fetched.
    folder.rename(away)
    folder.mkdir()
    git(folder, "init", "-b", "main")
    outer(2, bare, "UNKNOWN")
    (folder / "draft").touch()
    outer(2, bare, "UNKNOWN")
    assert checks(folder, "departure", code=2)["untracked"][0] == "WARNING"
    # An edit in the outer project does not turn the answer into a review.
    (top / "note").touch()
    saved, = json.loads(run(root, "sweep", "--json", code=2))["projects"]
    assert saved["status"] == "UNKNOWN" and saved["submodule_no_commit"] is True, saved
    assert saved["reason"] == "submodule_no_commit", saved
    (top / "note").unlink()
    # With a commit it is an ordinary difference again.
    git(folder, "commit", "--allow-empty", "-m", "first")
    outer(1, row="REVIEW")
    shutil.rmtree(folder)
    away.rename(folder)
    # Changes inside a healthy submodule stay excluded.
    (folder / "src/lib.c").write_text("again\n")
    (folder / "draft").touch()
    git(folder, "add", "draft")
    outer()
    git(folder, "reset", "--hard")
    print("ok submodule repositories without a readable commit")

    # A nested submodule belongs to the one around it, whose contents are excluded.
    nested = (deep / ".git").read_bytes()
    (deep / ".git").unlink()
    (deep / "draft").touch()
    outer()
    for command in ("departure", "receipt"):
        assert checks(folder, command, code=2)["submodule_files"] == ("UNKNOWN", loose)
    refused(deep)
    marker.unlink()
    refused(deep)
    (deep / "draft").unlink()
    (deep / ".git").write_bytes(nested)
    print("ok nested submodules")

    # Nothing is lost in an empty or absent folder.
    folder.rename(away)
    views(counts="1 modified")
    folder.mkdir()
    outer()
    views()
    described(folder, "outer")
    marker.mkdir()
    outer()
    described(folder, "outer")
    marker.rmdir()
    # Empty directories hold no work either. A file below them may.
    build = folder / "build/tmp"
    build.mkdir(parents=True)
    outer()
    described(build, "outer")
    (build / "draft").touch()
    outer(2, loose, "UNKNOWN")
    refused(build)
    (build / "draft").unlink()
    # Finder leaves this file where it shows a folder. It hides nothing beside it.
    finder = [path / ".DS_Store" for path in (folder, build.parent, build)]
    for path in finder:
        path.write_bytes(b"Bud1")
        outer()
    views()
    described(build, "outer")
    for path in (folder / "a", folder / "z", build / ".ds_store2", build / ".DS_Store.c"):
        path.touch()
        outer(2, loose, "UNKNOWN")
        refused(build)
        path.unlink()
    for path in finder:
        path.unlink()
        path.symlink_to("absent")  # A link, even a dangling one, is no such file.
        outer(2, loose, "UNKNOWN")
        path.unlink()
        path.mkdir()
        outer()  # An empty directory, like any other.
        (path / "draft").touch()
        outer(2, loose, "UNKNOWN")
        (path / "draft").unlink()
        path.rmdir()
        path.write_bytes(b"Bud1")
    outer()
    for path in finder:
        path.unlink()
    # An unusable .git that holds only this file is as good as an empty one.
    marker.mkdir()
    (marker / ".DS_Store").touch()
    outer()
    (marker / "config").touch()
    outer(2, loose, "UNKNOWN")
    (marker / "config").unlink()
    (marker / ".DS_Store").unlink()
    marker.rmdir()
    if os.geteuid():
        build.chmod(0)
        outer(2, unread, "UNKNOWN")
        refused(build.parent)
        build.chmod(0o700)
    build.rmdir()
    build.parent.rmdir()
    if os.geteuid():
        folder.chmod(0)
        outer(2, unread, "UNKNOWN")
        views(unread, "submodule folders unknown")
        assert b"submodule folders unknown" in run(root, "sweep", code=2)
        folder.chmod(0o700)
    folder.rmdir()

    def reported():
        """Git itself compares a link whose path is not a real directory."""
        outer(1, row="REVIEW")
        assert checks(top, "departure", code=1)["modified"][0] == "WARNING"

    reported()
    folder.symlink_to(away)
    reported()
    folder.unlink()
    folder.touch()
    reported()
    folder.unlink()
    folder.parent.rmdir()
    away.rename(root / "mod")
    folder.parent.symlink_to(root)
    (top / ".git/info/exclude").write_text("/libs\n")
    reported()
    folder.parent.unlink()
    folder.parent.mkdir()
    (root / "mod").rename(folder)
    marker.write_bytes(usable)
    outer()
    git(top, "submodule", "deinit", "--force", "libs/mod")
    assert not list(folder.iterdir())
    outer()
    described(folder, "outer")
    git(top, "submodule", "update", "--init")
    outer()
    print("ok empty, absent, replaced and deinitialized folders")

    # Several batches of links. Only the last one is unusable, then none.
    commit = git(root / "leaf", "rev-parse", "HEAD").strip()
    names = [f"libs/n{number:02}" for number in range(70)]
    with (top / ".gitmodules").open("a") as declared:
        for name in names:
            declared.write(f'[submodule "{name}"]\n\tpath = {name}\n\turl = https://example.invalid/leaf\n')
            git(top, "update-index", "--add", "--cacheinfo", f"160000,{commit},{name}")
            (top / name).mkdir()
            (top / name / ".git").write_text(f"gitdir: {root / 'leaf/.git'}\n")
    git(top, "commit", "-am", "links")
    git(top, "push")
    run(top, "pause", "note")
    trace = root / "trace"
    outer()
    # Git starts no process of its own, so none runs in a submodule.
    checks(top, "departure", code=0, GIT_TRACE2_EVENT=str(trace))
    checks(top, "receipt", "--offline", code=2, GIT_TRACE2_EVENT=str(trace))
    events = trace.read_text()
    # One process checks up to 64 folders. Departure and receipt each look twice, and
    # departure once more before it compares the recorded commits.
    asked = [line for line in events.splitlines()
             if '"event":"start"' in line and "--resolve-git-dir" in line]
    assert len(asked) == 10, len(asked)
    assert '"event":"start"' in events and '"event":"child_start"' not in events
    last = top / names[-1]
    (last / ".git").write_text("gitdir: absent\n")
    outer(2, loose, "UNKNOWN")
    found = checks(last, "departure", code=2)
    assert found["repository"][0] == "UNKNOWN"
    (last / ".git").unlink()
    (last / "draft").touch()
    refused(last)
    # A neighbor stays usable, even next to unusable ones.
    assert "repository" not in checks(top / names[0], "departure", code=0)
    (last / "draft").unlink()

    # The number of folders that Git checks is bounded. Failures stay unknown.
    shim, calls, listing = root / "shim/git", root / "calls", root / "listing"
    shim.parent.mkdir()
    listing.write_bytes(f"160000 {commit} 0 {names[0]}\0".encode() * 4097)
    shim.write_text("#!/bin/sh\n"
                    "for arg; do\n"
                    "    case $MODE$arg in\n"
                    f"    drift--resolve-git-dir) '{shutil.which('git')}' \"$@\"; code=$?\n"
                    f"        rm -f '{top / names[0] / '.git'}'; exit $code;;\n"
                    f"    filled--resolve-git-dir) touch '{top / names[0] / 'draft'}';;\n"
                    f"    unborn--resolve-git-dir) '{shutil.which('git')}' \"$@\"; code=$?\n"
                    f"        echo 'ref: refs/heads/none' > '{store / 'HEAD'}'; exit $code;;\n"
                    f"    broken--git-dir={names[-2]}/.git) exit 125;;\n"
                    f"    cut--git-dir={names[-2]}/.git) printf {commit[:-1]}; exit;;\n"
                    f"    fail--resolve-git-dir|many--resolve-git-dir) echo >> '{calls}'; [ $MODE = many ]; exit;;\n"
                    f"    many--full-name) exec cat '{listing}';;\n"
                    "    esac\n"
                    "done\n"
                    f"exec '{shutil.which('git')}' \"$@\"\n")
    shim.chmod(0o700)
    path = f"{shim.parent}{os.pathsep}{env['PATH']}"
    for mode, most in (("fail", 1), ("many", 64)):
        calls.write_text("")
        found = checks(top, "receipt", code=2, PATH=path, MODE=mode)
        assert found["submodule_files"] == ("UNKNOWN", unread), found
        assert calls.read_text() == "\n" * most, mode
    for mode in ("broken", "cut"):
        for command in ("departure", "receipt"):
            found = checks(top, command, code=2, PATH=path, MODE=mode)
            detail = unread if mode == "cut" else "Git could not start"
            assert submodules(found) == {"submodule_files": ("UNKNOWN", detail)}, found
        saved, = json.loads(run(root, "sweep", "--json", code=2, PATH=path, MODE=mode))["projects"]
        assert saved["submodule_files"] is None and saved["submodule_no_commit"] is None, saved
    # A .git lost after the first look must not leave a clean result.
    first = top / names[0]
    (first / "draft").touch()
    lost = (first / ".git").read_bytes()
    for command in ("departure", "receipt"):
        found = checks(top, command, code=2, PATH=path, MODE="drift")
        assert found["snapshot"][0] == "UNKNOWN" and "submodule_files" not in found, found
        (first / ".git").write_bytes(lost)
    saved, = json.loads(run(root, "sweep", "--json", code=2, PATH=path, MODE="drift"))["projects"]
    assert saved["status"] == "UNKNOWN" and saved["submodule_files"] is True, saved
    assert saved["reason"] == "submodule_unusable", saved
    # Started in an empty folder that receives its first file meanwhile.
    for command in ("departure", "receipt"):
        (first / "draft").unlink()
        found = checks(first, command, code=2, PATH=path, MODE="filled")
        assert found["snapshot"][0] == "UNKNOWN", found
    (first / ".git").write_bytes(lost)
    (first / "draft").unlink()
    # The same for a HEAD that loses its commit.
    for command in ("departure", "receipt"):
        found = checks(top, command, code=2, PATH=path, MODE="unborn")
        assert submodules(found) == {"submodule_commit": ("UNKNOWN", bare)}, found
        (store / "HEAD").write_bytes(head)
    saved, = json.loads(run(root, "sweep", "--json", code=2, PATH=path, MODE="unborn"))["projects"]
    assert saved["status"] == "UNKNOWN" and saved["submodule_no_commit"] is True, saved
    assert saved["reason"] == "submodule_no_commit", saved
    (store / "HEAD").write_bytes(head)
    print("ok many submodules, failed checks and a change during inspection")

    # Without a declaration the same files are just as invisible.
    git(top, "rm", "--cached", ".gitmodules")
    (top / ".git/info/exclude").write_text(".gitmodules\n")
    git(top, "commit", "-m", "undeclared")
    git(top, "push")
    (last / "draft").touch()
    for command in ("departure", "receipt"):
        found = checks(top, command, code=2)
        assert found["embedded_repos"][0] == "WARNING", found
        assert found["submodule_files"] == ("UNKNOWN", loose), found
    refused(last)
    (last / "draft").unlink()

    # A sparse index can hide a link inside a collapsed folder. Finding it must not
    # expand the index, because Git would then write objects.
    (top / "out").mkdir()
    (top / "out/file").touch()
    git(top, "add", "out")
    git(top, "commit", "-m", "out")
    git(top, "update-index", "--add", "--cacheinfo", f"160000,{commit},out/link")
    git(top, "commit", "-m", "link")
    git(top, "push")
    git(top, "reset", "--hard", "HEAD~")
    git(top, "sparse-checkout", "set", "--cone", "--sparse-index", "plain")
    git(top, "merge", "--ff-only", "origin/main")
    assert "out/link" not in git(top, "ls-files", "--sparse", "--stage")
    link = top / "out/link"
    link.mkdir(parents=True)
    for command in ("departure", "receipt"):
        assert "submodule_files" not in checks(top, command, code=1)
    (link / "draft").touch()
    objects = sorted((top / ".git/objects").rglob("*"))
    for command in ("departure", "receipt"):
        assert checks(top, command, code=2)["submodule_files"] == ("UNKNOWN", loose)
    refused(link)
    assert sorted((top / ".git/objects").rglob("*")) == objects
    print("ok undeclared links and a sparse index")

    # Without submodules, the views list the index once, as before, and ask no more.
    top = root / "simple"
    git(root, "init", "-b", "main", top)
    (top / "plain").mkdir()
    (top / "plain/file").touch()
    git(top, "add", ".")
    git(top, "commit", "-m", "simple")
    run(top, "pause", "note")
    for args in (("--plain",), ("--json",), ("pause", "--keep-note"), ("resume",)):
        commands = started(*args)
        listings = [argv for argv in commands if "ls-files" in argv]
        assert len(listings) == 1 and not any("--resolve-git-dir" in argv for argv in commands), commands
    views()
    # Nothing was listed and nothing suggests submodules, so the answer is only absent.
    git(top, "config", "filter.any.clean", "false")
    (top / ".git/info/attributes").write_text("* filter=any\n")
    report = json.loads(run(top, "--json"))
    assert report["submodule_files"] is report["submodule_no_commit"] is None, report
    assert not any("--full-name" in argv and "--unmerged" not in argv for argv in started("--json"))
    assert b"submodule" not in run(top, "--plain")
    print("ok pause, resume and the dashboard")
