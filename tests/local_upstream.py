"""Departure and sweep say when the upstream remote is a path, never which one."""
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


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout, proc.stderr)
    if args[0] == binary:
        assert b"private-marker" not in proc.stdout + proc.stderr
    return proc.stdout


def git(*args):
    return run(repo, "git", "-c", "maintenance.auto=false", *args)


def expect(local, code=0):
    report = json.loads(run(repo, binary, "departure", "--json", code=code))
    rows = {c["id"]: (c["status"], c["detail"]) for c in report["checks"]}
    assert rows["current_branch"] == ("PASS", "matches cached upstream")
    status, detail = rows.get("upstream_remote", (None, ""))
    assert status == {True: "SKIPPED", False: None, None: "UNKNOWN"}[local], rows
    assert ("local path" in detail) == (local is True)
    named = run(root, binary, "departure", "--project", "repo", code=code)
    assert (b"upstream_remote" in named) == (local is not False)
    assert (b"only on this machine" in named) == (local is True)

    report = json.loads(run(root, binary, "sweep", "--json", code=code))
    row, = report["projects"]
    assert row["upstream_local_path"] is local, row
    assert row["status"] == ("UNKNOWN" if code else "CLEAN")
    assert row["cached_upstream"] == {"ahead": 0, "behind": 0}
    plain = run(root, binary, "sweep", code=code)
    assert (b"upstream is a local path" in plain) == (local is True)
    assert (b"upstream address unknown" in plain) == (local is None)


with tempfile.TemporaryDirectory(prefix="jalonne-local-upstream-") as directory:
    root = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo, remote = root / "repo", root / "private-marker.git"
    run(root, "git", "init", "-b", "main", repo)
    git("commit", "--allow-empty", "-m", "base")
    git("clone", "--bare", ".", remote)
    git("remote", "add", "origin", remote)
    git("fetch", "origin")
    git("branch", "--set-upstream-to=origin/main")
    run(repo, binary, "pause")

    for url in (str(remote), "../private-marker.git", remote.as_uri(), "./private-marker:odd"):
        git("remote", "set-url", "origin", url)
        expect(True)
    for url in ("ssh://git@example.invalid/private-marker.git",
                "git@example.invalid:private-marker.git",
                "https://example.invalid/private-marker.git"):
        git("remote", "set-url", "origin", url)
        expect(False)

    # A rewrite can hide a path behind a hosted address, and the reverse.
    git("config", f"url.{root}/.insteadOf", "https://example.invalid/")
    expect(True)
    git("config", "--unset", f"url.{root}/.insteadOf")
    git("remote", "set-url", "origin", str(remote))
    git("config", "url.https://example.invalid/.insteadOf", f"{root}/")
    expect(False)
    git("config", "--unset", "url.https://example.invalid/.insteadOf")

    # A separate push address does not say where the cached upstream came from.
    git("remote", "set-url", "--push", "origin", "https://example.invalid/private-marker.git")
    expect(True)
    git("config", "--unset", "remote.origin.pushurl")

    # A partial clone adds a filter to Git's list. Only the first address is fetched.
    git("config", "remote.origin.promisor", "true")
    git("config", "remote.origin.partialclonefilter", "blob:none")
    git("config", "--replace-all", "remote.origin.url", "private-marker.git")
    expect(True)
    git("config", "--unset", "remote.origin.promisor")
    git("config", "--unset", "remote.origin.partialclonefilter")
    git("config", "--add", "remote.origin.url", "https://example.invalid/private-marker.git")
    expect(True)

    # A relative path can equal the remote name.
    git("config", "--replace-all", "remote.origin.url", "origin")
    expect(True)

    # No address leaves the location unknown rather than hosted or local.
    git("config", "--unset", "remote.origin.url")
    expect(None, code=2)
    git("remote", "add", "origin2", "https://example.invalid/private-marker.git")
    git("config", "remote.origin.pushurl", "https://example.invalid/private-marker.git")
    expect(None, code=2)
    git("remote", "remove", "origin2")
    git("config", "--unset", "remote.origin.pushurl")

    # A user configuration file can define the whole remote.
    git("config", "--remove-section", "remote.origin")
    shared = root / "shared.config"
    shared.write_text('[remote "origin"]\n\turl = https://example.invalid/private-marker.git\n'
                      "\tfetch = +refs/heads/*:refs/remotes/origin/*\n")
    env["GIT_CONFIG_GLOBAL"] = str(shared)
    expect(False)
    env["GIT_CONFIG_GLOBAL"] = os.devnull

    git("remote", "add", "origin", remote)

    # Without a cached remote upstream there is no remote to describe.
    # Its cached branch still counts as published for departure, not for sweep.
    git("branch", "--unset-upstream")
    report = json.loads(run(repo, binary, "departure", "--json"))
    rows = {c["id"]: (c["status"], c["detail"]) for c in report["checks"]}
    assert rows["current_branch"] == ("PASS", "commits on a cached remote branch")
    # The remote that holds the commits is still only a folder on this machine.
    assert rows["upstream_remote"][0] == "SKIPPED" and "local path" in rows["upstream_remote"][1]
    row, = json.loads(run(root, binary, "sweep", "--json", code=2))["projects"]
    assert row["cached_upstream"] is None and row["upstream_local_path"] is None
    git("remote", "set-url", "origin", "https://example.invalid/private-marker.git")
    report = json.loads(run(repo, binary, "departure", "--json"))
    assert "upstream_remote" not in {c["id"] for c in report["checks"]}
    # A hosted upstream does not hide that only a local backup has the commit.
    git("branch", "--set-upstream-to=origin/main")
    git("commit", "--allow-empty", "-m", "ahead")
    report = json.loads(run(repo, binary, "departure", "--json", code=1))
    assert "upstream_remote" not in {c["id"] for c in report["checks"]}
    git("remote", "add", "backup", remote)
    git("push", "backup", "main")
    report = json.loads(run(repo, binary, "departure", "--json"))
    rows = {c["id"]: c["status"] for c in report["checks"]}
    assert rows["current_branch"] == "PASS" and rows["upstream_remote"] == "SKIPPED", rows
    # Without any remote branch there is nothing to describe.
    git("remote", "remove", "backup")
    git("branch", "--unset-upstream")
    report = json.loads(run(repo, binary, "departure", "--json", code=2))
    assert "upstream_remote" not in {c["id"] for c in report["checks"]}
    print("ok local upstream paths, hosted remotes, rewrites and unknown addresses")

    # The notice must not depend on which branch is checked out.
    def rows(code=0):
        """The two notices, None when absent. The verdict stays the same."""
        found = []
        for extra in ((), ("--project", "repo")):
            text = run(root if extra else repo, binary, "departure", *extra, "--json", code=code)
            checks = {c["id"]: (c["status"], c["detail"]) for c in json.loads(text)["checks"]}
            if not code:
                assert checks["current_branch"][0] == checks["other_branches"][0] == "PASS"
            found.append((checks.get("upstream_remote"), checks.get("other_remotes")))
        assert found[0] == found[1], found
        return found[0]

    folder = ("SKIPPED", "local path, commits may exist only on this machine")

    def only(count):
        return "SKIPPED", f"{count} only on a local path, commits may exist only on this machine"

    hosted = "https://example.invalid/private-marker.git"
    git("update-ref", "refs/remotes/origin/main", "main")
    git("branch", "--set-upstream-to=origin/main")
    git("switch", "-c", "private-marker-dev")
    git("commit", "--allow-empty", "-m", "dev")
    git("remote", "add", "backup", remote)
    git("push", "-u", "backup", "private-marker-dev")
    assert rows() == (folder, None)
    git("switch", "main")
    assert rows() == (None, only(1))
    assert only(1)[1].encode() in run(repo, binary, "departure")
    # The same holds without an upstream, when the backup alone has the commit.
    git("branch", "--no-track", "copy", "private-marker-dev")
    assert rows() == (None, only(2))
    # A hosted cache with the commits makes the folder irrelevant.
    git("update-ref", "refs/remotes/origin/dev", "private-marker-dev")
    assert rows() == (None, None)
    git("update-ref", "-d", "refs/remotes/origin/dev")
    git("branch", "-D", "copy")

    for url, expected in ((remote.as_uri(), only(1)), ("../private-marker.git", only(1)),
                          (hosted, None), ("git@example.invalid:private-marker.git", None)):
        git("remote", "set-url", "backup", url)
        assert rows() == (None, expected), url
    git("remote", "set-url", "backup", hosted + "/x")
    git("config", f"url.{remote}.insteadOf", hosted + "/x")
    assert rows() == (None, only(1))
    git("config", "--unset", f"url.{remote}.insteadOf")

    # Without an address the branch is not called local, and not called hosted.
    git("config", "--unset", "remote.backup.url")
    unread = "SKIPPED", "1 with an unreadable upstream address"
    assert rows() == (None, unread)
    git("remote", "add", "disk", remote)
    git("switch", "-c", "third")
    git("commit", "--allow-empty", "-m", "third")
    git("push", "-u", "disk", "third")
    git("switch", "main")
    assert rows() == (None, (unread[0], f"{only(1)[1]}, {unread[1]}"))

    # A branch with an alert of its own needs no notice.
    git("branch", "-D", "private-marker-dev")
    git("branch", "-f", "third", "main")
    assert rows(code=1) == (None, None)

    # Cut history hides whether a hosted cache has the commits.
    git("branch", "-f", "third", "disk/third")
    head = git("rev-parse", "disk/third").decode()
    assert rows() == (None, only(1))
    (repo / ".git" / "shallow").write_text(head)
    assert rows(code=2) == (None, only(1))
    print("ok other branches published only to a folder on this machine")

    # Git moves the one cached branch once any of several push addresses accepts.
    env["HOME"] = str(root / "pushes-home")  # Only this project is paused there.
    repo = root / "pushes"
    school, mirror = root / "private-marker-school.git", root / "private-marker-mirror.git"
    for bare in (school, mirror):
        run(root, "git", "init", "--bare", "-b", "main", bare)
    run(root, "git", "init", "-b", "main", repo)
    git("commit", "--allow-empty", "-m", "base")
    git("remote", "add", "origin", school.as_uri())
    git("push", "-u", "origin", "main")
    detail = "several push addresses, a match proves only that one got the commits"

    def pushes(row, mark, current="PASS", code=0):
        """The notices of both commands. No verdict or exit code depends on them."""
        run(repo, binary, "pause")
        for extra in ((), ("--project", "pushes")):
            command = (root if extra else repo, binary, "departure", *extra)
            checks = {c["id"]: (c["status"], c["detail"]) for c in
                      json.loads(run(*command, "--json", code=code))["checks"]}
            assert checks["current_branch"][0] == current, checks
            assert checks.get("push_addresses") == (("SKIPPED", detail) if row else None), checks
            assert (b"run j receipt --remote NAME for each" in run(*command, code=code)) is row
        project, = json.loads(run(root, binary, "sweep", "--json", code=code))["projects"]
        assert project["upstream_several_push_addresses"] is mark, project
        assert project["status"] == ("CLEAN", "REVIEW", "UNKNOWN")[code], project
        plain = run(root, binary, "sweep", code=code)
        assert (b"upstream has several push addresses" in plain) is (mark is True), plain

    def addresses(*urls):
        run(repo, "git", "config", "--unset-all", "remote.origin.pushurl", code=configured[0])
        for url in urls:
            git("config", "--add", "remote.origin.pushurl", url)
        configured[0] = 0 if urls else 5

    configured = [5]  # Git exits 5 when there is nothing to unset.
    pushes(False, False)
    for single in ((school.as_uri(),), (school.as_uri(),) * 2, (mirror.as_uri(),)):
        addresses(*single)
        pushes(False, False)

    # Both accept, then the school refuses. The cache looks the same each time.
    addresses(school.as_uri(), mirror.as_uri())
    git("commit", "--allow-empty", "-m", "accepted")
    git("push")
    pushes(True, True)
    hook = school / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    git("commit", "--allow-empty", "-m", "refused")
    run(repo, "git", "push", code=1)
    head = git("rev-parse", "HEAD")
    assert run(mirror, "git", "rev-parse", "main") == head
    assert run(school, "git", "rev-parse", "main") != head
    pushes(True, True)
    # The advice of the row finds the address that lacks the commit.
    for name, url, code in (("one", school, 1), ("two", mirror, 0)):
        git("remote", "add", name, url.as_uri())
        run(repo, binary, "receipt", "--remote", name, "--branch", "main", code=code)
        run(repo, binary, "receipt", "--remote", name, code=code)
        git("remote", "remove", name)
    # Without a match there is nothing to qualify, but sweep still marks the remote.
    git("fetch", "origin")
    pushes(False, True, "WARNING", 1)

    # Git pushes to every url without a pushurl. A rewrite can make two addresses one.
    hook.unlink()
    git("push")
    addresses()
    git("config", "--add", "remote.origin.url", mirror.as_uri())
    pushes(True, True)
    git("config", f"url.{school.as_uri()}.insteadOf", mirror.as_uri())
    pushes(False, False)
    git("config", "--unset", f"url.{school.as_uri()}.insteadOf")
    git("config", "--replace-all", "remote.origin.url", school.as_uri())
    # Another remote, even one that shares the start of the name, does not count.
    git("remote", "add", "origin2", school.as_uri())
    git("config", "--add", "remote.origin2.url", mirror.as_uri())
    pushes(False, False)
    git("remote", "remove", "origin2")
    git("branch", "--unset-upstream")
    addresses(school.as_uri(), mirror.as_uri())
    project, = json.loads(run(root, binary, "sweep", "--json", code=2))["projects"]
    assert project["upstream_several_push_addresses"] is None, project
    print("ok several push addresses after accepted and refused pushes")

    # A push to a folder moves the cached branch of a hosted remote as well.
    env["HOME"] = str(root / "served-home")
    repo, usb = root / "served", root / "private-marker-usb.git"
    run(root, "git", "init", "-b", "main", repo)
    git("commit", "--allow-empty", "-m", "base")
    git("clone", "--bare", ".", usb)
    git("remote", "add", "origin", hosted)
    git("config", "remote.origin.pushurl", str(usb))
    git("commit", "--allow-empty", "-m", "only on this machine")
    git("push", "-u", "origin", "main")
    git("branch", "--track", "other", "origin/main")
    run(repo, binary, "pause")

    def served(current, other, local, code=0):
        """The two notices of departure and the field of sweep."""
        for extra in ((), ("--project", "served")):
            text = run(root if extra else repo, binary, "departure", *extra, "--json", code=code)
            checks = {c["id"]: (c["status"], c["detail"]) for c in json.loads(text)["checks"]}
            assert checks["current_branch"] == ("PASS", "matches cached upstream"), checks
            assert checks.get("upstream_remote") == current, checks
            assert checks.get("other_remotes") == other, checks
            if not code:
                assert checks["other_branches"][0] == "PASS", checks
        project, = json.loads(run(root, binary, "sweep", "--json", code=code))["projects"]
        assert project["upstream_local_path"] is local, project
        assert project["upstream_same_repository"] is (None if code else False), project
        assert project["status"] == ("UNKNOWN" if code else "CLEAN"), project
        plain = run(root, binary, "sweep", code=code)
        assert (b"upstream is a local path" in plain) is (local is True), plain

    noticed, silent = (folder, only(1), True), (None, None, False)
    for push in (str(usb), "../private-marker-usb.git", usb.as_uri(), str(root / "absent"),
                 "C:/private-marker.git", "c:\\private-marker.git"):
        git("config", "remote.origin.pushurl", push)
        served(*noticed)
    # One path among several push addresses may be the only one that accepted.
    git("config", "--add", "remote.origin.pushurl", hosted)
    served(*noticed)
    for push in (hosted, "git@example.invalid:private-marker.git", "C:private-marker.git",
                 "CD:/private-marker.git", "1:/private-marker.git"):
        git("config", "--replace-all", "remote.origin.pushurl", push)
        served(*silent)
    git("config", "--unset", "remote.origin.pushurl")
    served(*silent)
    git("config", f"url.{usb}.pushInsteadOf", hosted)
    served(*noticed)
    git("config", "--unset", f"url.{usb}.pushInsteadOf")
    git("config", "remote.origin.pushurl", str(usb))

    # A cached branch of a remote without such an address settles it for the others.
    git("remote", "add", "school", hosted)
    served(*noticed)
    git("update-ref", "refs/remotes/school/main", "main")
    served(folder, None, True)
    git("remote", "remove", "school")
    # The current branch can also rely on that remote without tracking it.
    git("branch", "--unset-upstream")
    text = run(repo, binary, "departure")
    assert b"one remote is a local path, commits may exist only on this machine" in text, text
    git("branch", "--set-upstream-to=origin/main")

    # Nothing about the notice changes a verdict: neither a warning of Git while it
    # compares, nor many fetch settings, nor a remote from the user's settings.
    wrapper, path = root / "bin" / "git", env["PATH"]
    wrapper.parent.mkdir()
    wrapper.write_text("#!/bin/sh\ncase \"$*\" in *'rev-list --branches '*)\n"
                       "    echo 'warning: ignoring broken ref refs/remotes/x' >&2 ;;\nesac\n"
                       f"exec '{shutil.which('git')}' \"$@\"\n")
    wrapper.chmod(0o700)
    env["PATH"] = f"{wrapper.parent}{os.pathsep}{path}"
    served(*noticed)
    env["PATH"] = path
    git("branch", "--no-track", "loose", "main")
    noticed = (folder, only(2), True)
    config = repo / ".git" / "config"
    kept = config.read_text()
    config.write_text(kept + '[remote "origin"]\n' + "".join(
        f"\tfetch = +refs/heads/x{i}:refs/remotes/origin/x{i}\n" for i in range(120)))
    served(*noticed)
    git("config", "--remove-section", "remote.origin")
    shared.write_text(f'[remote "origin"]\n\turl = {hosted}\n\tpushurl = {usb}\n'
                      "\tfetch = +refs/heads/*:refs/remotes/origin/*\n")
    env["GIT_CONFIG_GLOBAL"] = str(shared)
    served(*noticed)
    # A path here says nothing about where an unreadable address leads.
    shared.write_text(shared.read_text().replace(f"\turl = {hosted}\n", ""))
    git("branch", "-D", "loose")
    served(("UNKNOWN", "cannot read the upstream remote address"),
           ("SKIPPED", "1 with an unreadable upstream address"), None, 2)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    print("ok a push address that is a folder, behind a hosted fetch address")

    # A remote on a Windows drive, in a clone that is opened from WSL.
    config.write_text(kept)
    git("config", "--unset", "remote.origin.pushurl")
    for drive in ("C:/Users/private-marker.git", "C:\\Users\\private-marker.git", "d:/x"):
        git("config", "remote.origin.url", drive)
        served(folder, only(1), True)
        text = run(repo, binary, "receipt", "--offline", "--json", code=2)
        assert b"local_remote" not in text, text
    # A remote of the user's settings is judged without asking Git about it.
    git("branch", "--no-track", "loose", "main")
    git("config", "--remove-section", "remote.origin")
    shared.write_text('[remote "origin"]\n\turl = C:/private-marker.git\n'
                      "\tfetch = +refs/heads/*:refs/remotes/origin/*\n")
    env["GIT_CONFIG_GLOBAL"] = str(shared)
    served(folder, only(2), True)
    print("ok a remote on a Windows drive")
