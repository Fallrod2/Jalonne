"""Reasons for a missing required file. Synthetic repositories and local remotes only."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
MARKER = "FAKE_PRIVATE_MARKER"
CASE = "this revision has the path with different letter case"
IGNORED = "in the working tree, but ignored by Git and not in this revision"
UNCOMMITTED = "in the working tree, but not in this revision"
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(*args, cwd=None, extra=None):
    return sp.run(args, cwd=cwd or repo, env={**env, **(extra or {})}, capture_output=True,
                  timeout=30)


def git(*args, cwd=None):
    proc = run("git", "-c", "maintenance.auto=false", *args, cwd=cwd)
    assert proc.returncode == 0, (args, proc.stderr)
    return proc.stdout.decode().strip()


def rows(*args, code, **options):
    """Return (id, status, path, hint) for each rule and check the plain report."""
    proc = run(BIN, *args, "--json", **options)
    assert proc.returncode == code and not proc.stderr, (args, proc.returncode, proc.stdout)
    report = json.loads(proc.stdout)
    assert report["schema"] == 1 and report["exit_code"] == code
    found = [(c["id"], c["status"], c["detail"], c.get("hint")) for c in report["checks"]
             if c["id"] in ("required_file", "executable_file", "forbidden_path")]
    assert sum("hint" in c for c in report["checks"]) == sum(bool(c[3]) for c in found)
    plain = run(BIN, *args, **options)
    assert plain.returncode == code
    hints = [line[8:] for line in plain.stdout.decode().splitlines() if line.startswith("  hint: ")]
    assert hints == [c[3] for c in found if c[3]]
    assert MARKER.encode() not in proc.stdout + plain.stdout + plain.stderr
    return found


def without_hints(found):
    return [c[:3] for c in found]


with tempfile.TemporaryDirectory(prefix="jalonne-missing-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(tmp), XDG_STATE_HOME=str(tmp / "state"),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo = tmp / "work"
    git("init", "-q", "-b", "main", repo, cwd=tmp)

    def put(name, text=MARKER):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)

    # Case variants live in other directories, so any file system can hold them.
    for name in ("makefile", "Src/main.c", "plain.sh", "module/file"):
        put(name)
    (repo / "Readme").symlink_to("makefile")
    (repo / "turned").symlink_to("makefile")
    put(".gitignore", "*.pdf\nout/\n")
    git("add", ".")
    module = git("hash-object", "-w", "makefile")
    git("rm", "-q", "--cached", "module/file")
    # README is a regular file beside the symlink Readme, on disk only as a blob.
    git("update-index", "--add", "--cacheinfo", f"100644,{module},README")
    git("update-index", "--add", "--cacheinfo", f"100644,{module},Case/a")
    git("update-index", "--add", "--cacheinfo", f"120000,{module},case/a")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},module")
    git("commit", "-qm", "fixture")
    git("clone", "-q", "--bare", repo, tmp / "remote.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "remote.git")

    for name in ("report.pdf", "out/log", "NOTES", "docs/deep/plan.txt", "staged.c", "folder/x"):
        put(name)
    (repo / "NOTES").chmod(0)  # Presence is enough. The contents are never needed.
    git("add", "staged.c")
    (repo / "turned").unlink()  # A symlink in the revision, a file here.
    put("turned")
    (repo / "pointer").symlink_to("NOTES")
    (repo / "alias").symlink_to("docs")
    git("init", "-q", repo / "nested")
    put("nested/inner")
    git("init", "-q", repo / "module")  # Otherwise Git cannot see the file at all.
    # Without a commit there, receipt could not compare the submodule.
    git("commit", "-q", "--allow-empty", "-m", "module", cwd=repo / "module")

    expected = {
        "Makefile": CASE, "src/main.c": CASE, "SRC/MAIN.C": CASE,
        "report.pdf": IGNORED, "out/log": IGNORED,
        "NOTES": UNCOMMITTED, "docs/deep/plan.txt": UNCOMMITTED, "staged.c": UNCOMMITTED,
        "absent.c": None, "docs/absent": None,
        # Not regular files, or files that a commit here could not add.
        "folder": None, "pointer": None, "alias/deep/plan.txt": None, "nested/inner": None,
        "module/file": None,
        # The exact name is there as another kind of entry.
        "Readme": None, "case/a": None, "Src": None, "turned": None,
    }
    spec = tmp / "hand.rules"
    spec.write_text("jarvis-spec 1\n" + "".join(f"require {name}\n" for name in expected) +
                    "executable plain.sh\nexecutable PLAIN.sh\nexecutable run.sh\n"
                    "forbid Case\nforbid *.o\n")
    put("run.sh")
    rules = [("required_file", "FAIL", name, hint) for name, hint in expected.items()] + [
        ("executable_file", "FAIL", "plain.sh", None),
        ("executable_file", "FAIL", "PLAIN.sh", CASE),
        ("executable_file", "FAIL", "run.sh", UNCOMMITTED),
        ("forbidden_path", "FAIL", "Case", None), ("forbidden_path", "PASS", "*.o", None)]
    index = (repo / ".git/index").read_bytes()
    local = ("spec", "check", spec)
    assert rows(*local, code=1) == rules
    assert rows(*local, code=1, cwd=repo / "docs/deep") == rules
    required = [part for name in expected for part in ("--require", name)]
    receipt = ("receipt", *required)
    assert rows(*receipt, code=1) == rules[:len(expected)]
    assert rows(*receipt, code=1, cwd=repo / "docs/deep") == rules[:len(expected)]
    assert rows("receipt", "--spec", spec, code=1) == rules
    assert (repo / ".git/index").read_bytes() == index
    print("ok letter case, ignored and uncommitted reasons")

    # A lookup that fails removes reasons only. It never changes a result.
    wrapper = tmp / "wrapper"
    wrapper.mkdir()
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        "case \" $* \" in *\" $BROKEN \"*)\n"
        f"    if [ -n \"$MOVE\" ]; then '{shutil.which('git')}' update-ref HEAD \"$MOVE\"\n"
        "    elif [ -n \"$REPLY\" ]; then printf \"$REPLY\"; exit 0; else exit 9; fi ;;\n"
        "esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (wrapper / "git").chmod(0o700)
    path = f"{wrapper}{os.pathsep}{env['PATH']}"
    only_case = [(*c[:3], c[3] if c[3] == CASE else None) for c in rules]
    broken = dict(PATH=path, REPLY="")
    for command in ("ls-files -z -t", "rev-parse --show-toplevel --absolute-git-dir"):
        extra = dict(broken, BROKEN=command)
        assert rows(*local, code=1, extra=extra) == only_case
        assert rows(*receipt, code=1, extra=extra) == only_case[:len(expected)]
    # When the ignore lookup fails, stop: an ignored file is not called uncommitted.
    extra = dict(broken, BROKEN="--ignored")
    found = rows(*local, code=1, extra=extra)
    assert without_hints(found) == without_hints(rules)
    assert not any(c[3] in (IGNORED, UNCOMMITTED) for c in found if c[2] != "NOTES")
    extra["REPLY"] = "another\\0"
    assert IGNORED not in [c[3] for c in rows(*local, code=1, extra=extra)]
    # --require proves absence by path. Without a whole listing, only case is lost.
    no_case = [(*c[:3], None if c[3] == CASE else c[3]) for c in rules[:len(expected)]]
    for reply in ("", "garbage\\0", f"100644 blob {'a' * 40}\\tMAKEFILE"):
        extra = dict(PATH=path, BROKEN="-r -t", REPLY=reply)
        found = rows(*receipt, code=1, extra=extra)
        assert found == no_case, [pair for pair in zip(found, no_case) if pair[0] != pair[1]]
        assert all(c[1] == "UNKNOWN" and not c[3] for c in rows(*local, code=2, extra=extra))
    # Inherited repository paths could describe another working tree.
    extra = dict(GIT_DIR=str(repo / ".git"), GIT_WORK_TREE=str(repo))
    assert rows(*local, code=1, extra=extra) == only_case
    assert rows(*local, code=1, cwd=tmp / "remote.git") == only_case
    # The hint of the last rule does not reach the row that follows it.
    spec.write_text("jarvis-spec 1\nrequire NOTES\n")
    other = git("commit-tree", "-m", "other", "HEAD^{tree}")
    extra = dict(PATH=path, BROKEN="--ignored", REPLY="", MOVE=other)
    proc = run(BIN, *local, "--json", extra=extra)
    rule, *others = json.loads(proc.stdout)["checks"][1:]
    assert proc.returncode == 2 and rule["hint"] == UNCOMMITTED
    assert others[0]["id"] == "snapshot" and not any("hint" in c for c in others)
    print("ok failed lookups and inherited paths leave results unchanged")

    # Looking up a name would expand a sparse index, and Git then writes tree
    # objects. Only the reason that the listing itself proves remains.
    repo = tmp / "sparse"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    put("in/file")
    put("out/file")
    git("add", ".")
    git("commit", "-qm", "base")
    git("sparse-checkout", "set", "--cone", "--sparse-index", "in")
    put("in/new")
    git("add", "in/new")
    put("out/new")
    spec.write_text("jarvis-spec 1\nrequire in/new\nrequire out/new\nrequire IN/file\n")
    objects = sorted((repo / ".git/objects").rglob("*"))
    assert [c[2:] for c in rows(*local, code=1)] == [
        ("in/new", None), ("out/new", None), ("IN/file", CASE)]
    assert sorted((repo / ".git/objects").rglob("*")) == objects
    print("ok no lookup in a sparse index")
