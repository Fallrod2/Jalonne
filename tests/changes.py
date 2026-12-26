"""Offline path comparisons between a saved session and the current commit."""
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


def run(*args, cwd=None, code=0):
    proc = sp.run(args, cwd=cwd or home, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[1], proc.returncode, code)
    assert b"private note" not in proc.stdout + proc.stderr
    if code and "--json" not in args:
        assert not proc.stdout
    return proc.stdout


def git(*args):
    return run("git", *args, cwd=repo).strip().decode()


def changes(*args, code=0, error_code=None):
    raw = run(binary, "resume", "--changes", *args, "--json", code=code)
    assert os.fsencode(home) not in raw
    result = json.loads(raw)
    assert result["schema"] == 1
    if code:
        assert set(result) == {"schema", "error", "error_code"}
        assert result["error_code"] == error_code, result
    else:
        assert set(result) == {"schema", "scope", "from", "to", "changes"}
        assert result["scope"] == "committed_paths"
    return result


with tempfile.TemporaryDirectory(prefix="jalonne-changes-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C", GIT_ALLOW_PROTOCOL="",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               XDG_STATE_HOME=str(home / "state"), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    db = home / "state/jarvis/sessions.v1"
    for args in (("resume", "--changes", "--changes"), ("resume", "--changes", "--path"),
                 ("resume", "--path", "--changes"), ("pause", "--changes"),
                 ("forget", "--changes"), ("recent", "--changes")):
        run(binary, *args, code=64)
    changes(code=1, error_code="no_unique_project")

    # The header names the folder only and keeps controls out of the terminal.
    repo = home / "odd\x1b[2Jname"
    repo.mkdir()
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "base")
    run(binary, "pause", cwd=repo)
    header = run(binary, "resume", "--changes").split(b"\n")[0]
    assert b"/   odd\\u001b[2Jname   /" in header
    assert b"\x1b" not in header and os.fsencode(home) not in header
    db.unlink()

    for fmt in ("sha1", "sha256"):
        repo = home / fmt / "project"
        repo.mkdir(parents=True)
        git("init", "-q", "--object-format=" + fmt, "-b", "main")
        git("config", "maintenance.auto", "false")
        run(binary, "pause", "private note", cwd=repo)
        changes(code=2, error_code="no_commit")
        for name in ("before", "edit", "kind"):
            (repo / name).touch()
        git("add", ".")
        git("commit", "-qm", "base")
        old = git("rev-parse", "HEAD")
        changes(code=2, error_code="no_commit")  # Paused before the first commit.
        run(binary, "pause", "private note", cwd=repo)
        saved = db.read_bytes()
        assert not changes()["changes"]
        # An orphan branch in the saved worktree has no commit yet.
        git("switch", "-q", "--orphan", "fresh")
        orphan = changes(code=2, error_code="no_commit")
        assert "no commit" in orphan["error"].lower(), orphan
        proc = sp.run([binary, "resume", "--changes"], cwd=home, env=env,
                      capture_output=True, timeout=15)
        assert proc.returncode == 2 and b"no commit" in proc.stderr.lower(), proc
        assert not proc.stdout
        git("switch", "-q", "main")
        # A foreign repository can share the saved commit and still have a
        # different HEAD. Git -C alone does not isolate a hook environment.
        other = home / ("other-" + fmt)
        shutil.copytree(repo, other)
        (other / "foreign").touch()
        run("git", "add", "foreign", cwd=other)
        run("git", "commit", "-qm", "other", cwd=other)
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                    "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            env[key] = str(other / ".git")
            assert "overrides" in changes(code=2, error_code="git_override")["error"]
            del env[key]
        git("mv", "before", "new name")
        (repo / "edit").write_text("different")
        (repo / "kind").unlink()
        (repo / "kind").symlink_to("edit")
        odd = 'tab\tline\n"\x1b'
        (repo / odd).touch()
        # Insert a raw byte via the index, including on filesystems that only
        # accept UTF-8 filenames.
        blob = git("rev-parse", "HEAD:before")
        git("add", ".")
        marks = "\u061c\u200e\u200f\u202e\u2066"
        named = ["\u00e9t\u00e9.c", "\u5831\u544a.md", f"bidi-{marks}.c", "back\\slash"]
        for raw in [b"raw-\xff", *map(str.encode, named)]:
            git("update-index", "--add", "--cacheinfo", "100644", blob, raw)
        git("commit", "-qm", "next")
        new = git("rev-parse", "HEAD")
        git("switch", "--detach", "-q")
        (repo / "staged").touch()
        git("add", "staged")
        (repo / "untracked").touch()
        (repo / "new name").unlink()
        git("config", "diff.external", "false")
        git("config", "diff.renames", "true")
        (repo / ".gitattributes").write_text("* diff=sample\n")
        git("config", "diff.sample.textconv", "false")
        index = (repo / ".git/index").read_bytes()
        result = changes("--project", fmt + "/project")
        assert result == changes("1") == changes()
        assert result["from"] == old and result["to"] == new
        assert len(result["changes"]) == 10
        assert {c["path"]: c["status"] for c in result["changes"]} == {
            "before": "D", "edit": "M", "kind": "T", "new name": "A", odd: "A", "raw-\xff": "A",
            # JSON maps each byte of a path to one code point.
            **{name.encode().decode("latin-1"): "A" for name in named}}
        plain = run(binary, "resume", "--changes")
        assert b"10 changed paths" in plain and b"\x1b" not in plain
        assert plain.startswith(b"COMMITTED PATHS   /   project   /   pause ")
        assert b"tab\\x09line\\x0a" in plain and b"\\x1b" in plain
        assert b"raw-\\xff" in plain
        # Printable names stay readable. Everything else is still escaped.
        lines = plain.decode().splitlines()
        assert len(lines) == 13 and not any(mark in plain.decode() for mark in marks)
        escaped = "".join(f"\\x{byte:02x}" for byte in marks.encode())
        for shown in ("\u00e9t\u00e9.c", "\u5831\u544a.md", f"bidi-{escaped}.c", r"back\\slash"):
            assert f"  A  {shown}" in lines, (shown, lines)
        assert b"untracked" not in plain and os.fsencode(home) not in plain
        assert db.read_bytes() == saved and (repo / ".git/index").read_bytes() == index
        if fmt == "sha256":
            changes("--project", "project", code=1, error_code="no_unique_project")
            assert result == changes("--project", "sha256/project")
        obj = repo / ".git/objects" / old[:2] / old[2:]
        obj.unlink()
        changes(code=2, error_code="saved_commit_missing")
        run(binary, "resume", "--changes", code=2)
        cur_obj = repo / ".git/objects" / new[:2] / new[2:]
        cur_obj.unlink()
        changes(code=2, error_code="worktree_unavailable")
        repo.rename(repo.parent / "moved")
        changes(code=2, error_code="worktree_unavailable")
        repo.mkdir()
        run("git", "init", "-q", "-b", "main", cwd=repo.parent)
        run("git", "commit", "--allow-empty", "-qm", "parent", cwd=repo.parent)
        changes(code=2, error_code="worktree_unavailable")
        assert db.read_bytes() == saved
        print("ok offline resume changes, unusual paths, missing commit and worktree", fmt)
