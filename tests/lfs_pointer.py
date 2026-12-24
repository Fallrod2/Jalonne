"""Report required files that are only Git LFS pointers. No LFS program is needed."""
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
VERSION = b"version https://git-lfs.github.com/spec/v1\n"
OID = b"oid sha256:" + b"0" * 63 + b"7\n"
POINTER = VERSION + OID + b"size 5242880\n"
HINT = "only a Git LFS pointer is in this commit; its content was not verified"
UNREAD = "some required files not checked for Git LFS pointers"


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).decode().strip()


def rows(*paths, spec=None, code=0, required="PASS", cwd=None):
    """Return the lfs_content rows after checking every required_file status."""
    args = [part for path in paths for part in ("--require", path)]
    if spec:
        rules = root / "handin.rules"
        rules.write_text("jarvis-spec 1\n" + spec)
        args += ["--spec", rules]
    report = json.loads(run(cwd or repo, BIN, "receipt", "--json", *args, code=code))
    checks = report["checks"]
    assert {c["status"] for c in checks if c["id"] == "required_file"} <= {required}, checks
    found = [c for c in checks if c["id"] == "lfs_content"]
    assert all(c["status"] == "SKIPPED" for c in found), found
    assert all(c.get("hint") == (None if c["detail"] == UNREAD else HINT) for c in found), found
    return [c["detail"] for c in found]


with tempfile.TemporaryDirectory(prefix="jalonne-lfs-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo, server = root / "work", root / "server.git"
    git(root, "init", "--bare", "-b", "main", server)
    git(root, "init", "-b", "main", repo)
    git(repo, "remote", "add", "origin", server)
    extension = b"ext-0-demo sha256:" + b"a" * 64 + b"\n"
    pointers = {
        "report.pdf": POINTER, "same.pdf": POINTER, "dir/deep file.bin": VERSION + OID + b"size 1",
        "extension.bin": VERSION + extension + OID + b"size 12\n",
        "legacy.bin": b"version https://hawser.github.com/spec/v1\n" + OID + b"size 12\n",
    }
    ordinary = {
        "Makefile": b"all:\n", "empty": b"", "version": VERSION, "no-size": VERSION + OID,
        "bad-size": VERSION + OID + b"size many\n", "tail": POINTER + b"more\n",
        "short-oid": VERSION + b"oid sha256:07\nsize 1\n", "before": b"\n" + POINTER,
        "nul": POINTER + b"\0", "other-hash": VERSION + b"oid md5:" + b"0" * 64 + b"\nsize 1\n",
        "large": VERSION + b"ext-0-" + b"x" * 1024 + b"\n" + OID + b"size 1\n",
    }
    for name, data in {**pointers, **ordinary}.items():
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_bytes(data)
    (repo / "run").write_bytes(POINTER)
    (repo / "run").chmod(0o755)
    git(repo, "add", ".")
    git(repo, "commit", "-m", "fixture")
    git(repo, "push", "-u", "origin", "main")

    assert rows("report.pdf") == ["report.pdf"]
    plain = run(repo, BIN, "receipt", "--require", "report.pdf").decode()
    assert f"SKIPPED  lfs_content      report.pdf\n  hint: {HINT}\n" in plain, plain
    assert rows(*ordinary) == []
    assert rows(required="SKIPPED") == []
    # Two files with the same content, a repeated path and more than one batch.
    names = [*pointers, *ordinary, "run"]
    assert len(names) > 16
    assert sorted(rows(*names, "report.pdf")) == sorted([*pointers, "run"])
    spec = "require report.pdf\nrequire same.pdf\nexecutable run\nforbid *.o\n"
    assert rows("report.pdf", spec=spec) == ["report.pdf", "same.pdf"]
    # Neither a directory nor a missing file is a pointer.
    assert rows("dir", "absent", code=1, required="FAIL") == []
    # The advertised commit counts, not the working copy.
    (repo / "report.pdf").write_bytes(b"real content\n")
    (repo / "Makefile").write_bytes(POINTER)
    assert rows("report.pdf", "Makefile", code=1) == ["report.pdf"]
    git(repo, "checkout", "--", ".")
    print("ok receipt reports only valid LFS pointers")

    # Large files are listed, never read. Replies that do not add up are not guessed.
    calls, shim = root / "calls", root / "bin/git"
    shim.parent.mkdir()
    shim.write_text(f"""#!/bin/sh
for arg do
    if [ "$arg" = show ]; then
        printf '%s\\n' "$*" >> '{calls}'
        [ "$REPLY" = fail ] && exit 128
        [ "$REPLY" = short ] && {{ printf version; exit 0; }}
    fi
done
exec '{real_git}' "$@"
""")
    shim.chmod(0o700)
    env["PATH"] = f"{shim.parent}{os.pathsep}{env['PATH']}"
    assert rows("large", "empty") == [] and not calls.exists()
    assert rows(*names) and len(calls.read_text().splitlines()) == 2
    for reply in ("fail", "short"):
        env["REPLY"] = reply
        assert rows("report.pdf") == [UNREAD], reply
    del env["REPLY"]

    # A blob missing from a partial clone is not fetched.
    git(server, "config", "uploadpack.allowFilter", "true")
    partial = root / "partial"
    git(root, "clone", "--no-checkout", "--filter=blob:none", f"file://{server}", partial)
    git(partial, "sparse-checkout", "set", "--no-cone", "/Makefile")
    git(partial, "checkout", "main")
    before = sorted((partial / ".git/objects").rglob("*"))
    assert rows("report.pdf", cwd=partial) == [UNREAD]
    assert sorted((partial / ".git/objects").rglob("*")) == before
    print("ok receipt says when it could not look for LFS pointers")
