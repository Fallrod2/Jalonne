"""Check the next step named after a failed comparison with the remote."""
import json
import os
from pathlib import Path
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
        assert "force" not in words and "move" not in words, words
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
    tag = ("--tag", "handin")

    text = hint("remote_commit", "FAIL", "ref not advertised")
    assert "push that branch" in text and "tag" not in text, text
    text = hint("remote_commit", "FAIL", "ref not advertised", *tag)
    assert "push that tag by name" in text, text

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
    assert hint("revision", "FAIL", "different", code=2, cwd=shallow) == text

    # Git knows why a query failed. Only that failure leads to it.
    ask = "run git ls-remote with this remote to see why, then run receipt again"
    git(repo, "remote", "add", "refused", "ssh://host.invalid/PRIVATE_MARKER")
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

    # A tag can lead to something other than a commit.
    git(repo, "tag", "tree", "HEAD^{tree}")
    git(repo, "push", "origin", "refs/tags/tree")
    text = hint("revision", "FAIL", "different", "--tag", "tree", code=2)
    assert "does not lead to a commit" in text, text
    assert hint("revision", "SKIPPED", "no comparison", "--offline", code=2) is None
    print("ok receipt names the next step for branches and tags")
