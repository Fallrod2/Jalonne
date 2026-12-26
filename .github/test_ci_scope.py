"""Check the CI decision against merge commits in a disposable repository."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


SCRIPT = Path(__file__).with_name("ci_scope.py").resolve()
env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
           GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
           GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")


def git(*args, data=b""):
    return subprocess.check_output(["git", *args], input=data, cwd=root, env=env).decode().strip()


def put(path, mode="100644", data=b"changed"):
    oid = git("hash-object", "-w", "--stdin", data=data)
    git("update-index", "--add", "--cacheinfo", mode, oid, path)


def verify(want, event="pull_request", wrong_head=False):
    tree = git("write-tree")
    head = git("commit-tree", tree, "-p", base, "-m", "change")
    merge = git("commit-tree", tree, "-p", base, "-p", head, "-m", "merge")
    git("update-ref", "HEAD", merge)
    context = dict(env, GITHUB_EVENT_NAME=event, GITHUB_SHA=merge, BASE_SHA=base,
                   HEAD_SHA=base if wrong_head else head)
    got = subprocess.check_output([sys.executable, "-B", SCRIPT], cwd=root, env=context)
    if got != (b"docs_only=true\n" if want else b"docs_only=false\n"):
        raise AssertionError((event, want, got))


with tempfile.TemporaryDirectory() as root:
    env["HOME"] = root
    git("init", "-q", "-b", "main")
    guide = "docs/specifications/receipt.md"
    put(guide, data=b"original")
    put("docs/commands.md", data=b"original")
    for path in ("src/main.c", "docs/quickstart.md", ".github/workflows/ci.yml"):
        put(path, data=b"original")
    base = git("commit-tree", git("write-tree"), "-m", "base")
    verify(False)  # Empty diff
    put(guide)
    verify(True)
    put("docs/commands.md")
    verify(True)
    verify(False, "push")
    verify(False, "workflow_dispatch")
    verify(False, wrong_head=True)
    for path in ("src/main.c", "docs/quickstart.md", "docs/doctor.md",
                 ".github/workflows/ci.yml", "docs/new\nfile.md"):
        put(path)
        verify(False)  # Mixed changes, including a new file with an allowed name
        git("reset", "-q", base, "--", path)
    for mode in ("100755", "120000"):
        put(guide, mode)
        verify(False)
    git("update-index", "--force-remove", guide)
    verify(False)
    put("docs/doctor.md", data=b"original")  # Rename between two listed files
    verify(False)
print("ok CI scope for guide edits, mixed changes, metadata and non-PR events")
