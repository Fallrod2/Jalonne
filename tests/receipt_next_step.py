"""Check the next step named after a failed comparison with the remote."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, "git", "-c", "maintenance.auto=false", *args).decode().strip()


def hint(row, status, detail, *args, code=1, cwd=None):
    """Return the hint of one row, after checking that both reports carry it."""
    cwd = cwd or repo
    report = json.loads(run(cwd, BIN, "receipt", "--json", *args, code=code))
    assert report["schema"] == 1 and report["exit_code"] == code
    found = [c for c in report["checks"] if c["id"] == row]
    assert [(c["status"], c["detail"]) for c in found] == [(status, detail)], (args, report)
    text = found[0].get("hint")
    lines = run(cwd, BIN, "receipt", *args, code=code).decode().splitlines()
    after = lines[lines.index(f"{status:<8} {row:<16} {detail}") + 1]
    assert after == f"  hint: {text}" if text else not after.startswith("  hint:"), after
    for check in report["checks"]:
        words = check.get("hint", "").lower()
        assert not re.search(r"(?<!do not )\bforce|\bmove", words), words
        assert str(root) not in words and "origin" not in words, words
    return text


with tempfile.TemporaryDirectory(prefix="jalonne-next-step-") as directory:
    root = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo, server = root / "work", root / "server.git"
    git(root, "init", "--bare", "-b", "main", server)
    git(root, "init", "-b", "main", repo)
    git(repo, "remote", "add", "origin", server)
    git(repo, "commit", "--allow-empty", "-m", "first")
    first = git(repo, "rev-parse", "HEAD")
    tag, main_only = ("--tag", "handin"), ("--branch", "main")

    text = hint("remote_commit", "FAIL", "ref not advertised")
    assert "push that branch" in text and "tag" not in text, text
    text = hint("remote_commit", "FAIL", "ref not advertised", *tag)
    assert "create the tag" in text, text

    # The name is there as the other kind of ref, or in another letter case. Pushing the
    # requested name would send that other ref or fail.
    names = root / "names"
    git(root, "init", "--bare", "-b", "main", root / "names.git")
    git(root, "init", "-b", "main", names)
    git(names, "remote", "add", "origin", root / "names.git")
    git(names, "commit", "--allow-empty", "-m", "first")
    git(names, "push", "-u", "origin", "main")
    push_branch = "check the branch name, push that branch, then run receipt again"
    push_tag = "check the tag name, push that tag by name, then run receipt again"
    use_tag = ("this clone has a tag of that name but no such branch; if you meant the tag, "
               "run receipt again with --tag NAME")
    use_branch = ("this clone has a branch of that name but no such tag; if you meant the "
                  "branch, run receipt again with --branch NAME")
    no_branch = ("this clone has no branch of that name; check the instructions, then push "
                 "your current branch under it with git push REMOTE HEAD:refs/heads/NAME")
    no_tag = ("this clone has no tag of that name; check the name, create the tag on the "
              "commit to submit, then push it by name")
    letters = ("the local tag has different letter case; compare git tag with the "
               "instructions before you create or push a tag")
    either = ("this clone has a branch of that name, and a tag in different letter case; "
              "check the instructions, then run receipt again with --branch NAME or the "
              "exact tag name")

    def wrong(option, name, expected):
        text = hint("remote_commit", "FAIL", "ref not advertised", option, name, cwd=names)
        assert text == expected, (option, name, text)

    wrong("--branch", "submission", no_branch)
    wrong("--tag", "submission", no_tag)
    git(names, "tag", "submission/older")  # Only below that name.
    wrong("--branch", "submission", no_branch)
    wrong("--tag", "submission", no_tag)
    git(names, "tag", "-d", "submission/older")
    for options in ((), ("-a", "-m", "note")):
        git(names, "tag", "-f", *options, "submission")
        wrong("--branch", "submission", use_tag)
    git(names, "push", "origin", "submission")
    wrong("--branch", "submission", use_tag)
    wrong("--branch", "Submission", no_branch)  # Neither kind has that exact name.
    git(names, "branch", "submission")
    wrong("--branch", "submission", push_branch)  # Both kinds are here.
    git(names, "branch", "work/one")
    wrong("--tag", "work/one", use_branch)
    git(names, "tag", "work/one")
    wrong("--tag", "work/one", push_tag)
    git(names, "tag", "Rendu")
    wrong("--tag", "rendu", letters)
    git(names, "push", "origin", "Rendu")
    wrong("--tag", "rendu", letters)
    git(names, "branch", "rendu")
    wrong("--tag", "rendu", either)
    git(names, "branch", "-D", "rendu")
    # Two candidates, so none is named. A case-insensitive volume needs one packed.
    git(names, "pack-refs", "--all")
    git(names, "tag", "RENDU")
    wrong("--tag", "rendu", no_tag)
    git(names, "tag", "-d", "RENDU")
    # A failed or partial lookup proves nothing, and a mirror keeps its warning.
    lookup, usual_path = root / "lookup/git", env["PATH"]
    lookup.parent.mkdir()
    for action in ("exit 128", "echo refs/tags/Rendu; echo warning: fixture >&2; exit 0"):
        lookup.write_text("#!/bin/sh\nfor a; do [ \"$a\" = --ignore-case ] && "
                          f"{{ {action}; }}; done\nexec '{shutil.which('git')}' \"$@\"\n")
        lookup.chmod(0o700)
        env["PATH"] = f"{lookup.parent}{os.pathsep}{usual_path}"
        wrong("--tag", "rendu", push_tag)
        wrong("--tag", "absent", push_tag)
        wrong("--branch", "absent", push_branch)
        env["PATH"] = usual_path
    # A reply that lost its end does not prove that the ref is absent.
    git(names, "branch", "lonely")
    for option, cut_ref in (("--branch", "refs/heads/lone"), ("--tag", "refs/tags/lone")):
        lookup.write_text("#!/bin/sh\nfor a; do [ \"$a\" = --ignore-case ] && "
                          f"{{ printf {cut_ref}; exit 0; }}; done\n"
                          f"exec '{shutil.which('git')}' \"$@\"\n")
        env["PATH"] = f"{lookup.parent}{os.pathsep}{usual_path}"
        wrong(option, "lonely", push_tag if option == "--tag" else push_branch)
        env["PATH"] = usual_path
    # Pushing HEAD under these names would publish other work or create a stray branch.
    alone = ("that name starts with refs/ or the remote; if you meant the branch or tag after "
             "it, run receipt again with that name alone")
    wrong("--branch", "origin/main", alone)
    wrong("--branch", "refs/heads/main", alone)
    wrong("--tag", "refs/tags/submission", alone)
    wrong("--branch", "HEAD", push_branch)
    wrong("--branch", "Lonely", "a local branch has that name in different letter case; check "
          "the instructions, then switch to that branch and run receipt again")
    git(names, "switch", "lonely")
    wrong("--branch", "Lonely", no_branch)
    git(names, "switch", "main")
    git(names, "update-ref", "refs/remotes/other/release", "HEAD")
    wrong("--branch", "release", "this clone has that branch only as a copy from another "
          "remote; run git switch NAME, review it, then run receipt again")
    git(names, "update-ref", "refs/remotes/origin/release", "HEAD")
    for query in ("*show-ref*", "*'refs/remotes/*/release'*"):
        lookup.write_text(f"#!/bin/sh\ncase \"$*\" in {query}) kill -9 $$;; esac\n"
                          f"exec '{shutil.which('git')}' \"$@\"\n")
        env["PATH"] = f"{lookup.parent}{os.pathsep}{usual_path}"
        text = hint("remote_commit", "FAIL", "ref not advertised", "--branch", "release",
                    code=2 if "show-ref" in query else 1, cwd=names)
        assert text == push_branch, (query, text)
        env["PATH"] = usual_path
        git(names, "update-ref", "-d", "refs/remotes/origin/release")
    git(names, "update-ref", "-d", "refs/remotes/other/release")
    git(names, "tag", "topic")
    git(names, "config", "remote.other.mirror", "true")
    wrong("--branch", "topic", use_tag)  # No push is advised, so no mirror matters.
    git(names, "config", "--unset", "remote.other.mirror")
    git(names, "config", "remote.origin.mirror", "true")
    for args in (("--branch", "topic"), ("--tag", "rendu")):
        text = hint("remote_commit", "FAIL", "ref not advertised", *args, cwd=names)
        assert text.startswith("git push mirrors all refs here"), text
    git(names, "config", "--unset", "remote.origin.mirror")

    # A branch that follows a pull request, or the address of a fork, can hold the work of
    # somebody else. Its settings are never shown.
    follows = ("in this clone, that branch follows another place, which may be a pull or "
               "merge request; ")
    review = follows + "push it only if the work is yours"
    fork = "https://git.example.invalid/author/p.git"
    git(names, "switch", "-c", "review")
    git(names, "commit", "--allow-empty", "-m", "work of the author")

    def follow(source=None, merge=None):
        for key, value in (("remote", source), ("merge", merge)):
            git(names, "config", "--replace-all", f"branch.review.{key}", value or "none")
            if not value:
                git(names, "config", "--unset", f"branch.review.{key}")

    def reviewed(expected):
        """Checked out or not, with and without a remote on the command line."""
        for branch in ("review", "main"):
            git(names, "switch", branch)
            text = hint("remote_commit", "FAIL", "ref not advertised", "--remote", "origin",
                        "--branch", "review", cwd=names)
            assert text == expected, (branch, text)

    reviewed(push_branch)
    for source, merge, expected in (
            ("origin", "refs/pull/7/head", review), ("origin", "refs/merge-requests/7/head", review),
            (fork, "refs/heads/review", review), (fork, "refs/pull/7/head", review),
            ("git@git.example.invalid:author/p.git", "refs/heads/main", review),
            ("../author.git", "refs/heads/main", review), ("..", "refs/heads/main", review),
            ("forks/author", "refs/heads/main", review),  # A folder, as no remote has that name.
            (fork, None, review), (None, "refs/pull/7/head", review),
            # An ordinary branch, also one that follows another branch, here or on a named remote.
            ("origin", "refs/heads/main", push_branch),
            ("other", "refs/heads/main", push_branch), (".", "refs/heads/main", push_branch),
            ("origin", None, push_branch)):
        follow(source, merge)
        reviewed(expected)
    git(names, "config", "remote.forks/author.url", fork)
    follow("forks/author", "refs/heads/main")
    reviewed(push_branch)
    git(names, "config", "--remove-section", "remote.forks/author")
    # Without an explicit remote, receipt still asks for a branch, and that name then fails.
    follow("origin", "refs/pull/7/head")
    git(names, "switch", "review")
    assert hint("target", "UNKNOWN", "upstream is not a branch; use --branch or --tag", code=2,
                cwd=names) is None
    wrong("--branch", "review", review)
    # A tag of that name is another target.
    git(names, "tag", "review")
    wrong("--tag", "review", push_tag)
    git(names, "tag", "-d", "review")
    # A mirror setting is named first, but the advice stays.
    git(names, "config", "remote.other.mirror", "true")
    text = hint("remote_commit", "FAIL", "ref not advertised", "--branch", "review", cwd=names)
    assert text.startswith(follows + "only if the work is yours, run git push REMOTE BRANCH"), text
    git(names, "config", "--unset", "remote.other.mirror")
    git(names, "config", "remote.origin.mirror", "true")
    text = hint("remote_commit", "FAIL", "ref not advertised", "--branch", "review", cwd=names)
    assert text.startswith("git push mirrors all refs here") and (
        follows + "only if the work is yours, run git config") in text, text
    git(names, "config", "--unset", "remote.origin.mirror")
    # Settings that cannot be read, or that name several refs, keep the usual hint. The
    # address of the fork is never an argument of a command.
    follow(fork, "refs/pull/7/head")
    for query, expected in (("never", review), ("*branch.review.merge*", push_branch),
                            ("*'--name-only --get-regexp'*", push_branch),
                            ("*--verify*refs/heads/review*", push_branch)):
        lookup.write_text(f"#!/bin/sh\ncase \"$*\" in {query}) exit 128;; *author/p.git*) "
                          f"echo called >'{root / 'leaked'}';; esac\n"
                          f"exec '{shutil.which('git')}' \"$@\"\n")
        env["PATH"] = f"{lookup.parent}{os.pathsep}{usual_path}"
        reviewed(expected)
        env["PATH"] = usual_path
    assert not (root / "leaked").exists()
    git(names, "config", "--add", "branch.review.merge", "refs/pull/8/head")
    reviewed(push_branch)
    git(names, "switch", "main")
    git(names, "branch", "-D", "review")

    # Until the first push, the tag can still be put on the commit to submit.
    git(names, "branch", "early")  # A branch of that name must not answer for the tag.
    off = ("in this clone, that tag leads to another commit than HEAD; check which commit "
           "to submit before you push the tag")
    for options in ((), ("-a", "-m", "note")):
        git(names, "tag", "-f", *options, "early")
        wrong("--tag", "early", push_tag)
        git(names, "commit", "--allow-empty", "-m", "last fix")
        wrong("--tag", "early", off)
        git(names, "branch", "-f", "early")
        wrong("--tag", "early", off)
        # A failed lookup of its commit, or none to find, keeps the usual hint.
        lookup.write_text("#!/bin/sh\ncase \"$*\" in *'refs/tags/early^{commit}'*) exit 128;; esac\n"
                          f"exec '{shutil.which('git')}' \"$@\"\n")
        env["PATH"] = f"{lookup.parent}{os.pathsep}{usual_path}"
        wrong("--tag", "early", push_tag)
        env["PATH"] = usual_path
    git(names, "tag", "files", "HEAD^{tree}")
    wrong("--tag", "files", push_tag)
    git(names, "config", "remote.origin.mirror", "true")
    text = hint("remote_commit", "FAIL", "ref not advertised", "--tag", "early", cwd=names)
    assert text.startswith("git push mirrors all refs here"), text
    git(names, "config", "--unset", "remote.origin.mirror")
    git(names, "push", "origin", "refs/tags/early")  # Published, so another rule applies.
    text = hint("revision", "FAIL", "ahead", "--tag", "early", cwd=names)
    assert "resubmission rules" in text, text

    # The instructions ask for main, but git init created master. Follow the hint, also
    # when the server and this clone have a tag of either name.
    init, asked = root / "init", root / "asked.git"
    git(root, "init", "--bare", "-b", "main", asked)
    git(root, "init", "-b", "master", init)
    git(init, "remote", "add", "origin", asked)
    text = hint("remote_commit", "FAIL", "ref not advertised", *main_only, code=2, cwd=init)
    assert text == push_branch, text  # Without a commit there is nothing to push.
    git(init, "commit", "--allow-empty", "-m", "first")
    git(init, "tag", "master")
    git(init, "push", "origin", "refs/tags/master:refs/tags/main")
    git(init, "switch", "--detach")
    text = hint("remote_commit", "FAIL", "ref not advertised", *main_only, cwd=init)
    assert "HEAD is on no branch" in text and "push" not in text, text
    git(init, "switch", "master")
    text = hint("remote_commit", "FAIL", "ref not advertised", *main_only, cwd=init)
    assert text == no_branch, text
    command = text.partition(" with ")[2].replace("REMOTE", "origin").replace("NAME", "main")
    run(init, *command.split())
    assert hint("revision", "PASS", "synchronized", *main_only, code=0, cwd=init) is None
    git(init, "tag", "handin")
    text = hint("remote_commit", "FAIL", "ref not advertised", *tag, cwd=init)
    assert text == push_tag, text
    git(names, "update-ref", "refs/remotes/origin/topic", "HEAD")
    text = hint("remote_commit", "FAIL", "ref not advertised", "--branch", "topic", cwd=names)
    assert "merged and deleted" in text, text

    git(repo, "tag", "handin")
    git(repo, "push", "origin", "main", "handin")
    assert hint("revision", "PASS", "synchronized", code=0) is None
    assert hint("revision", "PASS", "synchronized", *tag, code=0) is None

    git(repo, "commit", "--allow-empty", "-m", "second")
    assert "push your latest commits" in hint("revision", "FAIL", "ahead")
    text = hint("revision", "FAIL", "ahead", *tag)
    assert "resubmission rules" in text and "push" not in text, text

    git(repo, "push", "origin", "main", "HEAD:refs/tags/later")
    git(repo, "reset", "--hard", first)
    text = hint("revision", "FAIL", "behind")
    assert "review the server's commits" in text and "push" not in text, text
    text = hint("revision", "FAIL", "behind", "--tag", "later")
    assert "review" in text and "push" not in text, text

    git(repo, "commit", "--allow-empty", "-m", "sibling")
    text = hint("revision", "FAIL", "divergent")
    assert text.startswith("review and integrate") and "before you push" in text, text
    text = hint("revision", "FAIL", "divergent", "--tag", "later")
    assert "review both" in text and "push" not in text, text

    # The advertised commit is absent here, then present without its history.
    other, shallow = root / "other", root / "shallow"
    git(root, "clone", server, other)
    git(root, "clone", "--depth", "1", f"file://{server}", shallow)
    git(other, "commit", "--allow-empty", "-m", "third")
    git(other, "push", "origin", "main")
    text = hint("revision", "FAIL", "different", code=2)
    assert "fetch" in text and "before you push" in text, text
    git(shallow, "fetch", "--depth", "1", "origin", "main")
    cut = ("this clone is shallow; run git fetch --unshallow REMOTE, then run receipt again "
           "before you push")
    assert hint("revision", "FAIL", "different", code=2, cwd=shallow) == cut
    # An unknown depth keeps the general advice.
    shim = root / "shim/git"
    shim.parent.mkdir()
    shim.write_text("#!/bin/sh\ncase \" $* \" in *' rev-parse --is-shallow-repository '*) exit 3;; "
                    f"esac\nexec '{shutil.which('git')}' \"$@\"\n")
    shim.chmod(0o700)
    usual_path = env["PATH"]
    env["PATH"] = f"{shim.parent}{os.pathsep}{usual_path}"
    assert hint("revision", "FAIL", "different", code=2, cwd=shallow) == text
    env["PATH"] = usual_path

    # Follow the advice of a clone that has the server's commit but not its history.
    line = root / "line"
    git(root, "clone", server, line)
    git(line, "switch", "-c", "old", "--no-track", "origin/main~2")
    git(line, "push", "origin", "old")
    for result, start, target in (("ahead", "main", "old"), ("behind", "old", "main"),
                                  ("divergent", "old", "main")):
        for kind in ("branch", "other", "detached", "tag"):
            copy = root / "copy"
            git(root, "clone", "--depth", "1", "--branch", start, server.as_uri(), copy)
            git(copy, "remote", "rename", "origin", "school")
            git(copy, "remote", "add", "origin", root / "absent.git")
            if kind == "branch":
                git(copy, "branch", "-m", start, target)
            elif kind == "detached":
                git(copy, "switch", "--detach")
            if result == "divergent":
                git(copy, "commit", "--allow-empty", "-m", "local")
            args = ("--remote", "school", "--branch", target)
            ref = f"refs/heads/{target}"
            if kind == "tag":
                args = ("--remote", "school", "--tag", "point")
                ref = "refs/tags/point"
                git(line, "push", "--force", "origin", f"origin/{target}:{ref}")
            git(copy, "fetch", "--depth", "1", "school", f"{ref}:refs/kept")
            text = hint("revision", "FAIL", "different", *args, code=2, cwd=copy)
            assert "run git fetch --unshallow REMOTE" in text, text
            assert text.startswith({"other": "another branch is checked out",
                                    "detached": "HEAD is on no branch"}.get(kind, "this clone")), text
            assert ("before you push" in text) == (kind == "branch"), text
            git(copy, "fetch", "--unshallow", "school")
            text = hint("revision", "FAIL", result, *args, cwd=copy)
            assert "--unshallow" not in text, text
            shutil.rmtree(copy)
    git(line, "push", "origin", ":old", ":refs/tags/point")
    shutil.rmtree(line)

    # The target is not the branch in HEAD, so pushing would send other work or nothing.
    def elsewhere(row, *args, detached=False, **more):
        text = hint("revision", "FAIL", row, *args, **more)
        assert text.startswith("HEAD is on no branch" if detached else
                               "another branch is checked out"), text
        assert "push" not in text and "pull" not in text and "feature" not in text, text
        return text

    main = ("--branch", "main")
    git(repo, "fetch", "origin")
    git(repo, "branch", "saved")
    for detached in (False, True):
        git(repo, "switch", *(["--detach"] if detached else ["-c", "feature"]), "origin/main",
            *([] if detached else ["--no-track"]))
        git(repo, "commit", "--allow-empty", "-m", "unfinished")
        text = elsewhere("ahead", *main, detached=detached)
        assert ("before you leave them" if detached else "--branch") in text, text
        git(repo, "reset", "--hard", "saved")
        assert elsewhere("divergent", *main, detached=detached) == text
        git(repo, "reset", "--hard", first)
        assert "switch to the branch you submit" in elsewhere("behind", *main, detached=detached)
        assert "resubmission" not in hint("revision", "FAIL", "behind", "--tag", "later")
        git(repo, "reset", "--hard", "origin/main")
        assert hint("revision", "PASS", "synchronized", *main) is None
        git(shallow, "switch", *(["--detach"] if detached else ["-c", "feature"]))
        elsewhere("different", *main, detached=detached, code=2, cwd=shallow)

    # A branch that tracks the target is pushed there only if a setting says so.
    git(repo, "switch", "feature")
    git(repo, "commit", "--allow-empty", "-m", "unfinished")
    git(repo, "branch", "--set-upstream-to=origin/main")
    elsewhere("ahead")
    elsewhere("ahead", *main)
    usual = "push your latest commits"
    for key, value in (("push.default", "upstream"),
                       ("remote.origin.push", "refs/heads/feature:refs/heads/main")):
        git(repo, "config", key, value)
        for args in ((), main):
            assert usual in hint("revision", "FAIL", "ahead", *args), (key, args)
        git(repo, "config", "--unset", key)
    git(repo, "config", "remote.origin.push", "refs/heads/saved:refs/heads/main")
    elsewhere("ahead")
    git(repo, "config", "--unset", "remote.origin.push")
    git(repo, "push", "origin", "feature~1:refs/heads/feature")
    assert usual in hint("revision", "FAIL", "ahead", "--branch", "feature")
    git(repo, "branch", "--unset-upstream")

    # The team merged a branch and deleted it on the server. A push would restore it.
    def departure(status, detail, code):
        report = json.loads(run(repo, BIN, "departure", "--json", code=code))
        found, = [c for c in report["checks"] if c["id"] == "current_branch"]
        assert (found["status"], found["detail"]) == (status, detail), report

    def dropped(*args):
        text = hint("remote_commit", "FAIL", "ref not advertised", *args)
        assert text == gone_there, text

    gone_there = ("the branch may have been renamed, or merged and deleted; run git fetch "
                  "--prune REMOTE, check its name with your team, and push it again only if "
                  "its work is missing on the server")
    renamed = ("the branch may have been renamed or merged; run git fetch --prune REMOTE, find "
               "where with git branch -r --contains HEAD, switch to the branch your team uses now, then run receipt again")
    gone = "cached upstream is gone, the branch may have been merged and deleted"
    git(repo, "tag", "-d", "handin")  # Its commit is on every remote branch anyway.
    git(repo, "switch", "-C", "main", "origin/main")
    git(repo, "branch", "-D", "feature", "saved")
    git(repo, "push", "origin", "--delete", "feature")
    for squash in (True, False):
        git(repo, "switch", "-C", "main", "origin/main")
        git(repo, "switch", "-c", "topic")
        git(repo, "commit", "--allow-empty", "-m", "topic")
        assert "push that branch" in hint("remote_commit", "FAIL", "ref not advertised")
        never = "remote configured, but no cached remote branch for the current branch"
        departure("UNKNOWN", never, 2)
        git(repo, "push", "-u", "origin", "topic")
        git(other, "fetch", "origin")
        git(other, "reset", "--hard", "origin/main")
        if squash:  # An empty commit stands in for the squashed changes.
            git(other, "commit", "--allow-empty", "-m", "squashed")
        else:
            git(other, "merge", "--no-ff", "-m", "merged", "origin/topic")
        git(other, "push", "origin", "main", ":topic")
        dropped()
        departure("PASS", "matches cached upstream", 0)  # Not fetched yet.
        git(repo, "fetch", "--prune", "origin")
        if squash:
            dropped()
            departure("UNKNOWN", gone, 2)
        else:
            assert hint("remote_commit", "FAIL", "ref not advertised") == renamed
            departure("PASS", "commits on a cached remote branch", 1)  # main is behind
        git(repo, "switch", "main")
        dropped("--branch", "topic")
        git(repo, "branch", "-D", "topic")
        assert hint("remote_commit", "FAIL", "ref not advertised",
                    "--branch", "topic") == no_branch

    # Two students share a server. Each case gets its own clones.
    def pair(name):
        shared, alice, bob = (root / f"{name}-{part}" for part in ("server.git", "alice", "bob"))
        git(root, "init", "--bare", "-b", "main", shared)
        git(root, "clone", shared, alice)
        add(alice, "main.c")
        git(alice, "push", "-u", "origin", "main")
        git(root, "clone", shared, bob)
        return shared, alice, bob

    def add(clone, name):
        (clone / name).write_text(f"{name}\n")
        git(clone, "add", name)
        git(clone, "commit", "-m", name)

    def drop(*paths):
        for path in paths:
            shutil.rmtree(path)

    @contextmanager
    def broken(pattern, action):
        """Replace the answer to the Git calls whose arguments match a shell pattern."""
        fake, usual_path = root / "broken/git", env["PATH"]
        fake.parent.mkdir(exist_ok=True)
        fake.write_text(f"#!/bin/sh\ncase \"$*\" in {pattern}) {action};; esac\n"
                        f"exec '{shutil.which('git')}' \"$@\"\n")
        fake.chmod(0o700)
        env["PATH"] = f"{fake.parent}{os.pathsep}{usual_path}"
        try:
            yield
        finally:
            env["PATH"] = usual_path

    def unadvertised(clone, *args):
        return hint("remote_commit", "FAIL", "ref not advertised", *args, cwd=clone)

    # A teammate renames the work branch. The old name must not come back.
    shared, alice, bob = pair("rename")
    git(alice, "switch", "-c", "dev")
    add(alice, "a1.c")
    git(alice, "push", "-u", "origin", "dev")
    git(bob, "fetch")
    git(bob, "switch", "dev")
    git(bob, "branch", "-m", "rendu")
    git(bob, "push", "-u", "origin", "rendu")
    git(bob, "push", "origin", ":dev")
    assert unadvertised(alice) == gone_there
    git(alice, "fetch")  # The cached copy of dev is left over beside the new branch.
    assert git(alice, "for-each-ref", "refs/remotes/origin/dev")
    assert unadvertised(alice) == renamed
    git(alice, "update-ref", "-d", "refs/remotes/origin/rendu")
    git(alice, "remote", "set-head", "origin", "dev")  # A name for the copy that is left.
    assert unadvertised(alice) == gone_there
    git(alice, "fetch", "--prune", "origin")
    assert unadvertised(alice) == renamed
    git(alice, "branch", "-m", "mine")  # Its upstream still has the old name.
    assert unadvertised(alice) == renamed
    git(alice, "branch", "-m", "dev")
    git(alice, "tag", "dev")  # A tag of the same name changes nothing.
    git(alice, "tag", "rendu")
    assert unadvertised(alice) == renamed
    contains = "*--contains=*refs/remotes/origin/*"
    for action in ("exit 128", "kill -9 $$", "echo warning: fixture >&2; exit 0",
                   "printf refs/remotes/origin/rendu; exit 0"):
        with broken(contains, action):
            assert unadvertised(alice) == gone_there, action
    # A ref that no fetch updates, or that two settings write, proves nothing.
    for value in ("^refs/heads/rendu", "+refs/pull/*:refs/remotes/origin/*"):
        git(alice, "config", "--add", "remote.origin.fetch", value)
        assert unadvertised(alice) == gone_there, value
        git(alice, "config", "--fixed-value", "--unset", "remote.origin.fetch", value)
    # Pruning would delete local tags or branches that these settings write.
    for value in ("+refs/tags/*:refs/tags/*", "+refs/heads/*:refs/heads/copy/*"):
        with broken(contains, "exit 128"):
            git(alice, "config", "--add", "remote.origin.fetch", value)
            assert unadvertised(alice) == gone_there.replace(
                "run git fetch --prune REMOTE, ", ""), value
            git(alice, "config", "--fixed-value", "--unset", "remote.origin.fetch", value)
    # With pruneTags, that command would also delete tags that were never pushed.
    for key in ("fetch.pruneTags", "remote.origin.pruneTags"):
        for value, safe in (("true", False), ("TRUE", False), ("1", False), ("false", True)):
            git(alice, "config", key, value)
            assert unadvertised(alice) == (renamed if safe else renamed.replace(
                "run git fetch --prune REMOTE, ", "")), (key, value)
        git(alice, "config", "--unset", key)
    for action in ("exit 128", "kill -9 $$", "exit 0", "printf 'fetch.prunetags false'; exit 0"):
        with broken("*prunetags*", action):
            assert "--prune" not in unadvertised(alice), action
    # Another branch in HEAD says nothing about the missing one.
    git(alice, "switch", "main")
    assert unadvertised(alice, "--branch", "dev") == gone_there
    git(alice, "switch", "dev")
    add(alice, "later.c")
    assert unadvertised(alice) == gone_there  # The new commit is nowhere else.
    git(alice, "reset", "--hard", "HEAD~1")
    # Follow the hint.
    assert "origin/rendu" in git(alice, "branch", "-r", "--contains", "HEAD")
    git(alice, "switch", "-c", "rendu", "--track", "refs/remotes/origin/rendu")
    assert hint("revision", "PASS", "synchronized", code=0, cwd=alice) is None
    assert git(shared, "for-each-ref", "--format=%(refname)", "refs/heads") == (
        "refs/heads/main\nrefs/heads/rendu")
    # Renamed again: only a prune shows that the cached rendu is gone as well.
    git(bob, "push", "origin", "rendu:final", ":rendu")
    git(alice, "switch", "dev")
    assert unadvertised(alice) == renamed
    git(alice, "fetch", "--prune", "origin")
    assert git(alice, "branch", "-r", "--contains", "HEAD") == "origin/final"
    # Pushed without -u, nothing shows after a prune that the server had the branch.
    git(alice, "branch", "--unset-upstream")
    already = ("another branch of this remote already has the commits of HEAD; find it with git "
               "branch -r --contains HEAD, and check the branch name with your team before you "
               "push it")
    push_new = "check the branch name, push that branch, then run receipt again"
    assert unadvertised(alice) == already
    with broken(contains, "exit 128"):
        assert unadvertised(alice) == push_new
    add(alice, "new.c")
    assert unadvertised(alice) == push_new
    drop(shared, alice, bob)

    # The default branch gets another name, so no hint can send the reader to main.
    shared, alice, bob = pair("default")
    git(bob, "branch", "-m", "main", "master")
    git(bob, "push", "-u", "origin", "master")
    git(shared, "symbolic-ref", "HEAD", "refs/heads/master")
    git(bob, "push", "origin", ":main")
    assert unadvertised(alice, "--branch", "main") == gone_there
    git(alice, "fetch", "--prune", "origin")  # origin/HEAD can now lead nowhere.
    assert unadvertised(alice, "--branch", "main") == renamed
    add(alice, "more.c")
    assert unadvertised(alice) == gone_there
    git(alice, "reset", "--hard", "HEAD~1")
    git(alice, "switch", "master")
    assert hint("revision", "PASS", "synchronized", code=0, cwd=alice) is None
    drop(shared, alice, bob)

    # A teammate took back a published commit. A plain push or a merge would restore it.
    taken = ("this remote had the commits of HEAD before; someone may have removed them on "
             "purpose, or its address changed, so agree with your team before you merge or push")
    ahead_push = "push your latest commits to this branch, then run receipt again"
    integrate = "review and integrate the server's commits before you push"

    def revision(clone, relation, *args):
        return hint("revision", "FAIL", relation, *args, cwd=clone)

    def taken_back(name, amend=False):
        shared, alice, bob = pair(name)
        add(bob, "prog.o")
        git(bob, "push")
        git(alice, "pull", "--ff-only")
        if amend:
            git(bob, "mv", "prog.o", "code.c")
            git(bob, "commit", "--amend", "-m", "code")
        else:
            git(bob, "reset", "--hard", "HEAD~1")
        git(bob, "push", "--force")
        return shared, alice, bob

    shared, alice, bob = taken_back("rewound")
    copy = "refs/remotes/origin/main"
    cases = ("exit 128", "kill -9 $$", "echo warning: fixture >&2; exit 0",
             "git rev-parse HEAD | tr -d '\\n'; exit 0")
    for fetched in (False, True):  # The cached branch, then only its reflog, has the commit.
        if fetched:
            git(alice, "fetch", "origin")
        query = "*--fork-point*" if fetched else f"*--contains=*{copy}*"
        for args in ((), main_only, ("--remote", "origin")):
            assert revision(alice, "ahead", *args) == taken, (fetched, args)
        for action in cases:
            with broken(query, action):
                assert revision(alice, "ahead") == ahead_push, (fetched, action)
        for value in ("^refs/heads/main", "+refs/pull/*:refs/remotes/origin/*"):
            git(alice, "config", "--add", "remote.origin.fetch", value)
            assert revision(alice, "ahead") == ahead_push, value
            git(alice, "config", "--fixed-value", "--unset", "remote.origin.fetch", value)
        git(alice, "tag", "main")  # The queries use full names.
        git(alice, "tag", "origin/main")
        assert revision(alice, "ahead") == taken
        git(alice, "tag", "-d", "main", "origin/main")
        # A setting that mirrors keeps its warning first, but advises no push either.
        git(alice, "config", "remote.origin.mirror", "true")
        text = revision(alice, "ahead")
        assert text.startswith("git push mirrors all refs here") and text.endswith(taken), text
        git(alice, "config", "--unset", "remote.origin.mirror")
        # A merge from another branch into the target would restore it too.
        git(alice, "switch", "-c", "work")
        assert revision(alice, "ahead", *main_only) == taken
        with broken(query, "exit 128"):
            assert revision(alice, "ahead", *main_only).startswith("another branch is checked out")
        git(alice, "switch", "--detach")
        assert revision(alice, "ahead", *main_only).startswith("HEAD is on no branch")
        git(alice, "switch", "main")
        git(alice, "branch", "-D", "work")
        # Real unpushed work on top keeps the usual hint.
        add(alice, "own.c")
        assert revision(alice, "ahead") == ahead_push
        git(alice, "reset", "--hard", "HEAD~1")
    # Commits that another remote also has keep the hint about the choice of the remote.
    git(alice, "remote", "add", "fork", root / "nowhere.git")
    git(alice, "update-ref", "refs/remotes/fork/main", "HEAD")
    git(alice, "config", "remote.fork.url", "https://example.invalid/fork.git")
    assert revision(alice, "ahead").startswith("another remote already has these commits")
    # A copy there that no fetch updates leaves the choice open, but not this evidence.
    git(alice, "config", "--add", "remote.fork.fetch", "^refs/heads/main")
    assert revision(alice, "ahead") == taken
    git(alice, "remote", "remove", "fork")
    git(alice, "reflog", "expire", "--expire=all", copy)
    assert revision(alice, "ahead") == ahead_push  # Nothing shows it any more.
    drop(shared, alice, bob)

    # The address now leads to a server that never had the commit. The text allows for it.
    shared, alice, bob = pair("address")
    git(root, "clone", "--bare", shared, root / "address-new.git")
    add(alice, "answer.c")
    assert revision(alice, "ahead") == ahead_push
    git(alice, "push")
    git(alice, "remote", "set-url", "origin", root / "address-new.git")
    assert revision(alice, "ahead") == taken and "or its address changed" in taken
    drop(shared, alice, bob, root / "address-new.git")

    shared, alice, bob = taken_back("amended", amend=True)
    text = hint("revision", "FAIL", "different", code=2, cwd=alice)
    assert text.startswith("fetch missing history"), text
    git(alice, "fetch", "origin")
    assert revision(alice, "divergent") == revision(alice, "divergent", *main_only) == taken
    for action in cases[:3] + ("exit 1",):
        with broken("*--fork-point*", action):
            assert revision(alice, "divergent") == integrate, action
    add(alice, "own.c")
    assert revision(alice, "divergent") == integrate
    git(alice, "reset", "--hard", "HEAD~1")
    git(alice, "reflog", "expire", "--expire=all", copy)
    assert revision(alice, "divergent") == integrate
    # The steps of the guide keep the old state on a branch, then drop the commit.
    git(alice, "branch", "before-reset")
    git(alice, "reset", "--keep", "origin/main")
    assert hint("revision", "PASS", "synchronized", code=0, cwd=alice) is None
    assert (alice / "code.c").exists() and not (alice / "prog.o").exists()
    assert git(alice, "cat-file", "-t", "before-reset:prog.o") == "blob"
    drop(shared, alice, bob)

    # Both guides name the steps that keep a commit which a forced push removed.
    rows = {}
    for guide in ("docs/commands.md", "docs/fr/README.md"):
        lines = (Path(__file__).resolve().parents[1] / guide).read_text("utf-8").splitlines()
        row, = [line for line in lines if line.startswith("| `divergent` |")]
        rows[guide] = re.findall(r"`(git [^`]*)`", row)
        assert rows[guide] == ["git merge origin/main", "git rebase origin/main",
                               "git pull --rebase", "git rebase"], rows
        rescue, = [line.split() for line in lines
                   if re.fullmatch(r" *git branch \w+ COMMIT", line)]
    row, = [line for line in lines if line.startswith("| `diverged from cached upstream` |")]
    assert "`git merge '@{upstream}'`" in row and "`git pull --rebase`" in row, row
    shared, alice, bob = pair("overwritten")
    add(alice, "a1.c")
    lost = git(alice, "rev-parse", "HEAD")
    git(alice, "push")
    add(bob, "b1.c")
    git(bob, "push", "--force")
    git(alice, "fetch")
    for step in (*rows[guide], "git merge @{upstream}"):
        git(alice, "reset", "--hard", lost)
        assert revision(alice, "divergent") == taken
        git(alice, *step.split()[1:])
        drops = step in rows[guide][2:]
        assert (alice / "b1.c").exists() and (alice / "a1.c").exists() != drops, step
        if drops:  # Nothing warns any more, so follow the way back.
            assert hint("revision", "PASS", "synchronized", code=0, cwd=alice) is None
            assert lost in git(alice, "reflog", "--no-abbrev")
            git(alice, *[lost if word == "COMMIT" else word for word in rescue[1:]])
            git(alice, "merge", "--no-edit", rescue[2])
            assert (alice / "a1.c").exists() and (alice / "b1.c").exists(), step
            git(alice, "branch", "-D", rescue[2])
    drop(shared, alice, bob)

    # The clone of an empty server names an upstream that was never there.
    git(root, "init", "--bare", "-b", "main", root / "empty.git")
    git(root, "clone", root / "empty.git", root / "new")
    git(root / "new", "commit", "--allow-empty", "-m", "first")
    assert git(root / "new", "config", "branch.main.merge") == "refs/heads/main"
    text = hint("remote_commit", "FAIL", "ref not advertised", cwd=root / "new")
    assert "push that branch" in text, text
    repo_now, repo = repo, root / "new"
    departure("UNKNOWN", never, 2)
    repo = repo_now

    # Git knows why a query failed. Only that failure leads to it.
    ask = "run git ls-remote with this remote to see why, then run receipt again"
    git(repo, "remote", "add", "refused", "ssh://127.0.0.1:1/PRIVATE_MARKER")
    git(repo, "remote", "add", "gone", root / "PRIVATE_MARKER")
    for name in ("refused", "gone"):
        assert hint("remote_commit", "UNKNOWN", "remote unavailable", "--remote", name,
                    code=2) == ask
        assert "PRIVATE_MARKER" not in run(repo, BIN, "receipt", "--remote", name, code=2).decode()
        assert hint("remote_commit", "UNKNOWN", "offline by request", "--remote", name,
                    "--offline", code=2) is None
    # Replace only the answer to the query.
    shim, real = root / "bin/git", shutil.which("git")
    shim.parent.mkdir()
    normal = env["PATH"]
    for action, detail in (("kill -9 $$", "Git process was killed"),
                           ("exit 127", "Git could not start"),
                           ("echo malformed; exit 0", None)):
        shim.write_text("#!/bin/sh\nfor a in \"$@\"; do\n"
                        f"[ \"$a\" = ls-remote ] && {{ {action}; }}\ndone\n"
                        f"exec '{real}' \"$@\"\n")
        shim.chmod(0o700)
        env["PATH"] = f"{shim.parent}:{normal}"
        if detail:
            assert hint("remote_commit", "UNKNOWN", detail, code=2) is None
        else:
            assert ask.encode() not in run(repo, BIN, "receipt", code=2)
        env["PATH"] = normal

    # Plain Git accepts http:// and git://, so its diagnosis would not help. The shim
    # records each query and answers none, so nothing here reaches a network.
    log = root / "queries"
    shim.write_text("#!/bin/sh\nfor a in \"$@\"; do\n"
                    f"[ \"$a\" = ls-remote ] && {{ echo query >> '{log}'; exit 128; }}\ndone\n"
                    f"exec '{real}' \"$@\"\n")
    env["PATH"] = f"{shim.parent}:{normal}"
    git(repo, "remote", "add", "plain", server)

    def transport(address, detail, *args):
        git(repo, "config", "remote.plain.url", address)
        log.write_text("")
        text = hint("remote_commit", "UNKNOWN", detail, "--remote", "plain", *args, code=2)
        for form in ((), ("--json",)):
            out = run(repo, BIN, "receipt", "--remote", "plain", *args, *form, code=2)
            assert b"PRIVATE" not in out and b"example" not in out, out
        return text, bool(log.read_text())

    skipped = "http:// and git:// are not queried"
    for address in ("http://old.example.invalid/PRIVATE", "git://old.example.invalid/PRIVATE",
                    "http::http://old.example.invalid/PRIVATE",
                    "https::http://old.example.invalid/PRIVATE"):
        text, queried = transport(address, skipped)
        assert not queried and "https:// or SSH address" in text and "ls-remote" not in text
        assert transport(address, "offline by request", "--offline") == (None, False)
    # Only the address that Git would use counts.
    for key, address, detail in (
            ("url.https://new.example.invalid/.insteadOf", "http://old.example.invalid/PRIVATE",
             "remote unavailable"),
            ("url.http://old.example.invalid/.insteadOf", "https://new.example.invalid/PRIVATE",
             skipped)):
        source = address.removesuffix("PRIVATE")
        git(repo, "config", key, source)
        text, queried = transport(address, detail)
        assert queried == (detail != skipped) and (text == ask) == queried, (key, text)
        git(repo, "config", "--unset", key)
    for address in ("https://new.example.invalid/PRIVATE", "ssh://new.example.invalid/PRIVATE",
                    "new.example.invalid:PRIVATE", "http:PRIVATE"):
        assert transport(address, "remote unavailable") == (ask, True), address
    git(repo, "remote", "remove", "plain")
    env["PATH"] = normal

    # A clone of the course repository, whose main still tracks it after a push elsewhere.
    course, mine, work = root / "course.git", root / "mine.git", root / "assignment"
    git(root, "clone", "--bare", server, course)
    git(root, "init", "--bare", "-b", "main", mine)
    git(root, "clone", "-o", "course", course, work)
    git(work, "commit", "--allow-empty", "-m", "answer")

    def ahead(*args):
        text = hint("revision", "FAIL", "ahead", *args, cwd=work)
        assert "course" not in text and "mine" not in text, text
        if text.startswith("another remote already has these commits"):
            assert "--remote NAME before you push" in text, text
            return True
        assert text.startswith(usual), text
        return False

    assert not ahead()  # One remote.
    git(work, "remote", "add", "mine", mine)
    assert not ahead()  # Nothing is cached for the other one.
    git(work, "push", "mine", "HEAD~1:refs/heads/main")
    assert not ahead()  # Its cached branch lacks HEAD.
    git(work, "push", "mine", "main")
    assert ahead() and ahead("--branch", "main")
    assert not ahead("--remote", "course")
    assert hint("revision", "PASS", "synchronized", "--remote", "mine", code=0, cwd=work) is None
    git(work, "tag", "submitted", "HEAD~1")
    git(work, "push", "course", "submitted")
    text = hint("revision", "FAIL", "ahead", "--tag", "submitted", cwd=work)
    assert "resubmission rules" in text, text
    git(work, "commit", "--allow-empty", "-m", "more")
    assert not ahead()
    git(work, "push", "mine", "main:refs/heads/deep/draft")
    assert ahead()  # Any branch of that remote.
    # Cached refs without a configured remote are leftovers.
    git(work, "config", "--rename-section", "remote.mine", "saved.mine")
    assert not ahead()
    git(work, "config", "--rename-section", "saved.mine", "remote.mine")
    assert ahead()
    # A remote that is this repository only holds copies of the local branches.
    git(work, "config", "remote.mine.url", work)
    git(work, "fetch", "mine")
    assert not ahead()
    git(work, "remote", "remove", "mine")
    assert not ahead()

    # Git cannot transfer anything between the two object formats.
    foreign = ("server uses another Git object format; "
               "this clone cannot fetch or push there")
    for mine, theirs in (("sha1", "sha256"), ("sha256", "sha1"), ("sha256", "sha256")):
        clone, served = root / f"{mine}-{theirs}", root / f"{mine}-{theirs}.git"
        for path, name in ((clone, mine), (served, theirs)):
            git(root, "init", "-b", "main", f"--object-format={name}", path)
            git(path, "commit", "--allow-empty", "-m", "start")
            git(path, "tag", "handin")
        git(clone, "remote", "add", "origin", served)
        for option in ((), tag):
            if mine == theirs:  # An ordinary missing commit.
                git(served, "commit", "--allow-empty", "-m", "later")
                git(served, "tag", "-f", "handin")
                assert "fetch" in hint("revision", "FAIL", "different", *option, code=2,
                                       cwd=clone)
                continue
            assert hint("object", "UNKNOWN", foreign, *option, code=2, cwd=clone) is None
            text = hint("revision", "FAIL", "different", *option, code=2, cwd=clone)
            assert "clone the server's repository" in text, text
            assert "fetch" not in text and "push" not in text, text

    # A plain git fetch cannot bring a branch that the fetch settings leave out.
    git(root, "clone", "--bare", served, root / "shared.git")
    mate, narrow = root / "mate", root / "narrow"
    git(root, "clone", root / "shared.git", mate)
    for limit in (True, False):
        name = f"limited-{limit}"
        git(root, "clone", *(["--single-branch"] if limit else []),
            f"file://{root / 'shared.git'}", narrow / name)
        git(narrow / name, "switch", "-c", name)
        git(narrow / name, "push", "origin", name)
        git(mate, "fetch", "origin")
        git(mate, "switch", name)
        git(mate, "commit", "--allow-empty", "-m", f"reply {name}")
        git(mate, "push", "origin", name)
        if limit:
            git(narrow / name, "fetch", "origin")
        text = hint("revision", "FAIL", "different", code=2, cwd=narrow / name)
        assert ("a plain git fetch leaves this branch out" in text) == limit, text
        git(narrow / name, "fetch", "origin", *([name] if limit else []))
        hint("revision", "FAIL", "behind", cwd=narrow / name)

    # A project started with git init beside a server that already had a commit.
    school, apart, again = root / "school.git", root / "apart", root / "again"
    git(root, "init", "--bare", "-b", "main", school)
    git(root, "init", "-b", "main", root / "teacher")
    git(root / "teacher", "commit", "--allow-empty", "-m", "start")
    git(root / "teacher", "tag", "handin")
    git(root / "teacher", "push", school, "main", "handin")
    git(root, "init", "-b", "main", apart)
    (apart / "main.c").write_text("int main(void) { return 0; }\n")
    git(apart, "add", ".")
    git(apart, "commit", "-m", "mine")
    git(apart, "remote", "add", "origin", school)
    git(apart, "fetch", "origin")
    no_history = "HEAD shares no history with the target; "
    new_clone = ("clone the server's repository in a new folder, copy your files to the right "
                 "branch there without the old .git, then commit them")
    ordinary = "review and integrate the server's commits before you push"
    refused = sp.run(["git", "merge", "origin/main"], cwd=apart, env=env, capture_output=True)
    assert refused.returncode and b"refusing to merge unrelated histories" in refused.stderr
    for args in ((), main_only):
        assert hint("revision", "FAIL", "divergent", *args, cwd=apart) == no_history + new_clone
    switch = "switch to the branch you submit, or "  # HEAD can be separate on purpose.
    text = hint("revision", "FAIL", "divergent", *tag, cwd=apart)
    assert text == no_history + switch + new_clone, text
    git(apart, "config", "remote.origin.mirror", "true")
    text = hint("revision", "FAIL", "divergent", cwd=apart)
    assert text.startswith("git push mirrors all refs here") and text.endswith(new_clone), text
    git(apart, "config", "--unset", "remote.origin.mirror")
    git(apart, "switch", "-c", "pages")
    text = hint("revision", "FAIL", "divergent", *main_only, cwd=apart)
    assert "check it with --branch, or " + new_clone in text, text
    git(apart, "switch", "--detach")
    for args in (main_only, tag):  # A rebase can rewrite the first commit.
        text = hint("revision", "FAIL", "divergent", *args, cwd=apart)
        assert text == ("HEAD is on no branch and shares no history with the target; finish any "
                        "rebase, " + switch + new_clone), text
    git(apart, "switch", "main")
    # A failed query proves nothing. The two before it have --is-ancestor.
    for action in ("exit 128", "kill -9 $$", "echo warning: fixture >&2; exit 1",
                   "echo 12ab; exit 1"):
        shim.write_text("#!/bin/sh\ncase \"$*\" in *--is-ancestor*) ;; "
                        f"*merge-base*) {action};; esac\nexec '{real}' \"$@\"\n")
        env["PATH"] = f"{shim.parent}{os.pathsep}{normal}"
        assert hint("revision", "FAIL", "divergent", cwd=apart) == ordinary, action
        env["PATH"] = normal
    # Cut history can hide the common ancestor.
    git(root, "clone", "--depth", "1", apart.as_uri(), root / "cut")
    git(root / "cut", "remote", "set-url", "origin", school)
    git(root / "cut", "fetch", "origin", "main")
    (root / "cut/.git/shallow").write_text(git(root / "cut", "rev-parse", "HEAD") + "\n")
    assert hint("revision", "FAIL", "different", code=2, cwd=root / "cut") == cut
    # Follow the advice.
    git(root, "clone", school, again)
    shutil.copy(apart / "main.c", again)
    git(again, "add", ".")
    git(again, "commit", "-m", "mine")
    git(again, "push", "origin", "main")
    assert hint("revision", "PASS", "synchronized", code=0, cwd=again) is None
    # The same files now, with a common first commit.
    git(root / "teacher", "commit", "--allow-empty", "-m", "sibling")
    git(root / "teacher", "remote", "add", "origin", school)
    git(root / "teacher", "fetch", "origin")
    assert hint("revision", "FAIL", "divergent", cwd=root / "teacher") == ordinary

    # A tag can lead to something other than a commit.
    git(repo, "tag", "tree", "HEAD^{tree}")
    git(repo, "push", "origin", "refs/tags/tree")
    text = hint("revision", "FAIL", "different", "--tag", "tree", code=2)
    assert "does not lead to a commit" in text, text
    assert hint("revision", "SKIPPED", "no comparison", "--offline", code=2) is None
    print("ok receipt names the next step for branches, tags and another checkout")
