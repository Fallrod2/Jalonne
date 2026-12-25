"""A configured filter blocks the scan unless no path selects it, and never runs."""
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

# Change the worktree just after Git has answered the last attribute query.
shim = """#!/bin/sh
"$REAL_GIT" "$@" || exit $?
for arg in "$@"; do
    if [ "$arg" = check-attr ]; then
        printf '%s\\n' '*.bin filter=lfs' > "$REPO/.git/info/attributes"
    fi
done
"""

# Configure and select another filter while Git answers one of the queries.
filter_shim = """#!/bin/sh
"$REAL_GIT" "$@" || exit $?
for arg in "$@"; do
    if [ "$arg" = "$DURING" ]; then
        "$REAL_GIT" config --global filter.new.clean "$PROGRAM"
        printf '%s\\n' '*.bin filter=new' > "$REPO/.git/info/attributes"
    fi
done
"""
# Git flushes its output at any byte, so a diagnostic can land inside a value.
split_shim = f"""#!{sys.executable}
import os, subprocess, sys
proc = subprocess.run([os.environ["REAL_GIT"], *sys.argv[1:]], stdout=subprocess.PIPE)
reply = proc.stdout
if "check-attr" in sys.argv:
    reply = reply.replace(b"\\0lfs\\0", b"\\0lwarning: diagnostic\\nfs\\0")
sys.stdout.buffer.write(reply)
sys.exit(proc.returncode)
"""
# As in a worktree with more names than one reply can hold.
long_shim = """#!/bin/sh
for arg in "$@"; do
    if [ "$arg" = --others ]; then
        head -c 1100000 /dev/zero | tr '\\000' x
        exit 0
    fi
done
exec "$REAL_GIT" "$@"
"""


def run(cwd, *args, code=0, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


def git(*args, cwd=None):
    return run(cwd or repo, real_git, "-c", "maintenance.auto=false", *args)


def files():
    return {p: os.readlink(p) if p.is_symlink() else p.read_bytes()
            for p in root.rglob("*") if p.is_symlink() or p.is_file()}


def receipt(code, cwd=None, **extra):
    before = files()
    report = json.loads(run(cwd or repo, binary, "receipt", "--json", code=code, **extra))
    if "PATH" not in extra:
        assert files() == before
    assert not ran.exists(), "a filter program ran"
    return {c["id"]: c["status"] for c in report["checks"]}


def doctor(status, detail, cwd=None, **extra):
    """Doctor must agree with the scan of receipt, whatever its other rows say. With
    PATH, files are not compared, for a helper that writes or a file nobody can read."""
    compare = "PATH" not in extra
    before = files() if compare else None
    proc = sp.run([binary, "doctor", "--json"], cwd=cwd or repo, env={**env, **extra},
                  stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert not compare or files() == before
    assert not ran.exists(), "a filter program ran"
    row = {c["id"]: c for c in json.loads(proc.stdout)["checks"]}["filters"]
    assert row["status"] == status and detail in row["detail"], row


def idle(name, code=0, cwd=None, extra=(), **expected):
    checks = receipt(code, cwd, **dict(extra))
    assert "worktree" not in checks, (name, checks)
    for key in ("staged", "unstaged", "untracked"):
        assert checks[key] == expected.get(key, "PASS"), (name, checks)
    doctor("PASS", "no file here uses them", cwd, **dict(extra))
    print("ok idle", name)


def blocked(name, cwd=None, **extra):
    checks = receipt(2, cwd, **extra)
    assert checks["worktree"] == "UNKNOWN" and "staged" not in checks, (name, checks)
    if "DURING" not in extra and "after the proof" not in name:
        doctor("WARNING", "If you trust them", cwd, **extra)
    print("ok blocked", name)


def attributes(path, text):
    """Write one attributes file for the duration of a with block."""
    class Attributes:
        def __enter__(self):
            path.write_text(text)

        def __exit__(self, *_):
            path.unlink()
    return Attributes()


with tempfile.TemporaryDirectory(prefix="jalonne-filters-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    repo, remote, ran, wide = root / "work", root / "remote.git", root / "RAN", root / "wide"
    config = root / "gitconfig"
    program = f"touch '{ran}'; cat"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=str(config), GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    git("init", "-b", "main", repo, cwd=root)
    nested = repo / "a dir/deep"
    nested.mkdir(parents=True)
    (repo / "sub").mkdir()
    data = nested / "data.bin"
    data.write_text("data\n")
    (repo / "sub/f").write_text("text\n")
    (repo / 'odd"\n-name').write_text("text\n")
    (repo / ".gitignore").write_text("*.ignored\n")
    git("add", ".")
    git("commit", "-m", "base")
    git("clone", "--bare", repo, remote, cwd=root)
    git("remote", "add", "origin", remote)
    git("fetch", "origin")
    git("branch", "--set-upstream-to=origin/main")
    info = repo / ".git/info/attributes"

    # The keys written globally by git lfs install.
    git("config", "--global", "filter.lfs.clean", program)
    git("config", "--global", "filter.lfs.smudge", program)
    git("config", "--global", "filter.lfs.process", program)
    git("config", "--global", "filter.lfs.required", "true")
    # Without a matching stat, status has to read the content of every file.
    os.utime(data, (1, 1))
    idle("no attributes")
    idle("nested directory", cwd=repo / "sub")
    for variable in ("LITERAL", "GLOB", "NOGLOB", "ICASE"):
        idle(variable, extra={f"GIT_{variable}_PATHSPECS": "1"})
    for value in ("-filter", "!filter", "filter", "filter=other", "filter=LFS"):
        with attributes(info, f"* {value}\n"):
            idle(value)
    with attributes(info, "*.absent filter=lfs\n"):
        idle("pattern without a path")
    with attributes(repo / ".gitattributes", "*.bin filter=lfs\n"):
        with attributes(nested / ".gitattributes", "*.bin -filter\n"):
            idle("nested override", 1, untracked="WARNING")

    select = "*.bin filter=lfs\n"
    with attributes(info, select):
        blocked("info/attributes")
        blocked("info/attributes from a nested directory", cwd=repo / "sub")
    with attributes(repo / ".gitattributes", select):
        blocked("root .gitattributes")
    with attributes(nested / ".gitattributes", select):
        blocked("nested .gitattributes")
        blocked("nested .gitattributes from a sibling", cwd=repo / "sub")
    with attributes(repo / ".gitattributes", "[attr]large filter=lfs\n*.bin large\n"):
        blocked("macro")
    with attributes(root / "attributes", select):
        git("config", "core.attributesFile", root / "attributes")
        blocked("core.attributesFile")
        git("config", "--unset", "core.attributesFile")
    (root / ".config/git").mkdir(parents=True)
    with attributes(root / ".config/git/attributes", select):
        blocked("default global attributes")
    with attributes(info, "odd* filter=lfs\n"):
        blocked("unusual filename")
    with attributes(info, "*.ignored filter=lfs\n"):
        (repo / "x.ignored").touch()
        idle("ignored file")
        (repo / "x.ignored").unlink()

    # An untracked file below directories that do not carry the attribute.
    fresh = repo / "new/deep"
    fresh.mkdir(parents=True)
    (fresh / "file.pdf").touch()
    idle("untracked file", 1, untracked="WARNING")
    with attributes(info, "*.pdf filter=lfs\n"):
        blocked("untracked file")
    (fresh / "file.pdf").unlink()

    # Git falls back to the index when the worktree copy is absent.
    with attributes(repo / ".gitattributes", select):
        git("add", ".gitattributes")
    blocked("attributes only in the index")
    git("rm", "--cached", ".gitattributes")

    # Git exits 0 after skipping attributes it cannot read. Root reads them all.
    if os.geteuid():
        with attributes(info, "*.absent filter=lfs\n"):
            info.chmod(0)
            before = json.loads(run(repo, binary, "receipt", "--json", code=2))["checks"]
            doctor("WARNING", "If you trust them", PATH=env["PATH"])
            info.chmod(0o600)
        assert any(c["id"] == "worktree" and c["status"] == "UNKNOWN" for c in before)
        print("ok blocked unreadable attributes")

    # Counts stay available, and agree in the other commands sharing the scan.
    # An equal size makes Git read the content instead of trusting the metadata.
    data.write_text("DATA\n")
    os.utime(data, (1, 1))
    idle("edit", 1, unstaged="WARNING")
    run(repo, binary, "pause")
    saved = json.loads(run(root, binary, "resume", "--json"))["current"]
    assert (saved["staged"], saved["modified"], saved["untracked"]) == (0, 1, 0)
    with attributes(info, select):
        blocked("edit")
        saved = json.loads(run(root, binary, "resume", "--json", code=2))["current"]
        assert (saved["staged"], saved["modified"], saved["untracked"]) == (-1, -1, -1)
        run(root, binary, "sweep", "--json", code=2)
        run(repo, binary, "departure", "--json", code=2)
    assert not ran.exists()

    # Status also reads files that a sparse checkout left out but that exist again.
    git("update-index", "--skip-worktree", data)
    git("config", "core.sparseCheckout", "true")
    idle("edit outside the sparse checkout", 1, unstaged="WARNING")
    with attributes(info, select):
        blocked("edit outside the sparse checkout")
    git("config", "--unset", "core.sparseCheckout")
    git("update-index", "--no-skip-worktree", data)

    # Attributes that appear between the proof and status must not start a filter.
    helper = root / "bin/git"
    helper.parent.mkdir()
    helper.write_text(shim)
    helper.chmod(0o700)
    late = dict(PATH=f"{helper.parent}{os.pathsep}{env['PATH']}", REAL_GIT=real_git, REPO=str(repo))
    blocked("attributes added after the proof", **late)
    info.unlink()
    git("config", "--global", "filter.lfs.required", "false")
    blocked("optional filter selected after the proof", **late)
    info.unlink()
    helper.write_text(filter_shim)
    # The index flags are listed after the proof, just before status.
    for query in ("check-attr", "-v"):
        blocked(f"filter configured during {query}", PROGRAM=program, DURING=query, **late)
        assert info.exists(), query
        info.unlink()
        git("config", "--global", "--unset", "filter.new.clean")
    git("checkout", "--", ".")

    # The proof must see a new file that core.ignoreCase or a cache written under
    # it hides from Git, and match attributes with the same case rule as status.
    if not (repo / "SUB").exists():
        git("config", "core.ignoreCase", "true")
        git("config", "core.untrackedCache", "true")
        (repo / "sub/F").write_text("draft\n")
        assert not git("status", "--porcelain")
        idle("new file hidden by core.ignoreCase", 1, untracked="WARNING")
        with attributes(info, "F filter=lfs\n"):
            blocked("new file hidden by core.ignoreCase")
            blocked("new file hidden by core.ignoreCase from a sibling", cwd=nested)
            run(repo, binary, "departure", "--json", code=2)
        with attributes(info, "ODD* filter=lfs\n"):
            assert b": lfs" in git("check-attr", "filter", "--", 'odd"\n-name')
            idle("pattern that selects a path only under core.ignoreCase", 1,
                 untracked="WARNING")
        assert not ran.exists()
        (repo / "sub/F").unlink()
        git("config", "--unset", "core.ignoreCase")
        git("config", "--unset", "core.untrackedCache")

    # Matching metadata: status would not read the file and could not catch this.
    os.utime(data, (1, 1))
    git("update-index", "--refresh")
    helper.write_text(split_shim)
    idle("unselected through the splitting helper", extra=late)
    with attributes(info, select):
        blocked("diagnostic inside a value", **late)

    helper.write_text(long_shim)
    blocked("list of names over the output limit", **late)

    # One idle filter does not excuse another. Names Git -c cannot express stay unknown.
    git("config", "filter.my.tool.clean", program)
    idle("two filters")
    with attributes(info, "*.bin filter=my.tool\n"):
        blocked("second filter")
    for name in ("a=b", "n" * 64):
        git("config", f"filter.{name}.clean", program)
        blocked("filter name")
        git("config", "--unset", f"filter.{name}.clean")
    for i in range(7):
        git("config", f"filter.extra{i}.process", program)
    blocked("too many filters")
    for i in range(7):
        git("config", "--unset", f"filter.extra{i}.process")

    # A path in the last of several attribute queries still counts.
    git("init", "-b", "main", wide, cwd=root)
    for i in range(4200):
        (wide / f"{i:04}").touch()
    (wide / "zz.bin").touch()
    git("add", ".", cwd=wide)
    git("commit", "-m", "wide", cwd=wide)
    git("remote", "add", "origin", remote, cwd=wide)
    git("fetch", "origin", cwd=wide)
    checks = receipt(1, wide)
    assert checks["staged"] == checks["unstaged"] == checks["untracked"] == "PASS"
    with attributes(wide / ".git/info/attributes", select):
        blocked("last batch", cwd=wide)

    # A collapsed directory in a sparse index can hide a path that selects it.
    git("sparse-checkout", "set", "--cone", "--sparse-index", "sub")
    blocked("sparse index")
    assert not ran.exists()
