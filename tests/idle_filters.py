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
    case "$arg" in check-attr|*attr:filter=*)
        printf '%s\\n' '*.bin filter=lfs' > "$REPO/.git/info/attributes" ;;
    esac
done
"""

# Configure and select another filter while Git answers one of the queries.
filter_shim = """#!/bin/sh
"$REAL_GIT" "$@" || exit $?
for arg in "$@"; do
    case "$arg" in $DURING)
        "$REAL_GIT" config --global filter.new.clean "$PROGRAM"
        printf '%s\\n' '*.bin filter=new' > "$REPO/.git/info/attributes" ;;
    esac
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
# Replace the answer to one of the lists of paths of the proof, or with ATTR the answer
# to the query for the tracked paths without a filter.
list_shim = """#!/bin/sh
case " $* " in
    *" -v "*|*" --format="*) ;;
    *attr:filter=*)
        if [ -n "$ATTR" ]; then
            eval "$ATTR"
            exit 0
        fi ;;
    *" ls-files "*" $LIST "*)
        eval "$ANSWER"
        exit 0 ;;
esac
exec "$REAL_GIT" "$@"
"""
LIMIT = 8 * 1024 * 1024
OVER = "path list over 8 MiB"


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
    git("config", "core.attributesFile", root / "attributes")
    with attributes(root / "attributes", select):
        for value in ("-filter", "!filter"):
            with attributes(info, f"*.bin {value}\n"):
                idle(f"global selection cancelled by {value}")
        with attributes(info, "[attr]plain -filter\n*.bin plain\n"):
            idle("global selection cancelled by a macro")
    git("config", "--unset", "core.attributesFile")

    # Every plain name is in the one query, up to the limit of eight filters.
    more = ["f" * 62 + str(k) for k in range(2, 9)]
    for name in more:
        git("config", f"filter.{name}.clean", program)
    idle("eight filters")
    for name in ("lfs", *more):
        with attributes(info, f"*.bin filter={name}\n"):
            blocked(f"eight filters, {name[-3:]} selected")
    for name in more:
        git("config", "--unset", f"filter.{name}.clean")

    # A staged file, and a name with a newline that is not UTF-8.
    (repo / "staged.pdf").touch()
    git("add", "staged.pdf")
    idle("staged file", 1, staged="WARNING")
    with attributes(info, "*.pdf filter=lfs\n"):
        blocked("staged file")
    git("rm", "-f", "staged.pdf")
    raw = os.fsencode(repo / "sub") + b"/new\nline\xff.raw"
    try:
        os.close(os.open(raw, os.O_CREAT | os.O_WRONLY, 0o644))
    except OSError:
        print("skip names that are not UTF-8: the filesystem refuses them")
    else:
        with attributes(info, "*.raw filter=lfs\n"):
            blocked("untracked name that is not UTF-8")
        git("add", "sub")
        idle("name that is not UTF-8", 1, staged="WARNING")
        with attributes(info, "*.raw filter=lfs\n"):
            blocked("staged name that is not UTF-8")
        git("rm", "-f", "--", os.fsdecode(raw[len(os.fsencode(repo)) + 1:]))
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
    for query in ("*attr:filter=*", "-v"):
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
    git("config", "filter.my.tool.clean", program)
    idle("unselected through the splitting helper", extra=late)
    with attributes(info, select):
        blocked("diagnostic inside a value", **late)
    git("config", "--unset", "filter.my.tool.clean")

    # More names than the limit. The text names it and blames no filter.
    helper.write_text(list_shim)
    names = "yes " + "n" * 1023 + " | tr '\\n' '\\0' | head -c "
    for which in ("--cached", "--others"):
        full = dict(LIST=which, ANSWER=f"{names}{LIMIT}", **late)
        # No path of the long list of tracked files selects a filter.
        full["ATTR"] = full["ANSWER"] if which == "--cached" else ""
        doctor("PASS", "no file here uses them", **full)
        full["ANSWER"] = f"{names}{LIMIT + 1024}"
        full["ATTR"] = ""
        doctor("WARNING", OVER, **full)
        detail = f"{OVER}, run git status if you trust your Git filters"
        report = json.loads(run(repo, binary, "departure", "--json", code=2, **full))["checks"]
        rows = {c["id"]: (c["status"], c["detail"]) for c in report}
        for key in ("staged", "modified", "untracked"):
            assert rows[key] == ("UNKNOWN", detail), rows
        assert receipt(2, **full)["worktree"] == "UNKNOWN"
        report = json.loads(run(root, binary, "sweep", "--json", code=2, **full))["projects"]
        assert report[0]["reason"] == "changes_unknown", report
        run(root, binary, "sweep", code=2, **full)
        assert not ran.exists()
        print("ok", which, "at and over the limit")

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
        blocked("last path of many", cwd=wide)
        git("config", "filter.my.tool.clean", program)
        blocked("last batch", cwd=wide)
        git("config", "--unset", "filter.my.tool.clean")

    # An unused filter costs the same processes for one file and for thousands.
    one = root / "one"
    git("init", "-b", "main", one, cwd=root)
    (one / "file").touch()
    git("add", ".", cwd=one)
    git("commit", "-m", "one", cwd=one)
    git("remote", "add", "origin", remote, cwd=one)
    git("fetch", "origin", cwd=one)
    trace = root / "trace"

    def started(cwd, *command):
        """The arguments of every Git process of one command."""
        trace.unlink(missing_ok=True)
        sp.run([binary, *command], cwd=cwd, env={**env, "GIT_TRACE2_EVENT": str(trace)},
               stdin=sp.DEVNULL, capture_output=True, timeout=30)
        events = map(json.loads, trace.read_text().splitlines())
        return [e["argv"] for e in events if e["event"] == "start"]

    # Departure and receipt prove twice, doctor and sweep once.
    for command, proofs in ((("departure", "--json"), 2), (("doctor",), 1), (("receipt",), 2),
                            (("sweep", "--json"), 1)):
        counts = []
        for project in (one, wide):
            if command[0] == "sweep":
                # Sweep reads the saved projects: keep only this one.
                shutil.rmtree(root / "state", ignore_errors=True)
                run(project, binary, "pause")
            with_filter = started(project, *command)
            queries = [a for a in with_filter if any("attr:filter=" in x for x in a)]
            assert len(queries) == proofs, (command, queries)
            assert not any("check-attr" in a for a in with_filter), command
            counts.append(len(with_filter))
        assert counts[0] == counts[1], (command, counts)
    print("ok processes for 1 and", len(git("ls-files", cwd=wide).splitlines()), "files")

    # A list over 1 MiB, in an index whose other files are outside a sparse checkout.
    crowd = root / "crowd"
    git("init", "-b", "main", crowd, cwd=root)
    blob = git("hash-object", "-w", "--stdin", cwd=crowd).decode().strip()
    entries = "".join(f"100644 {blob}\td{i // 500:03}/{i:035}\n" for i in range(30000))
    sp.run([real_git, "update-index", "--index-info"], cwd=crowd, env=env, check=True,
           input=f"{entries}100644 {blob}\tzz.bin\n".encode(), timeout=30)
    git("commit", "-m", "crowd", cwd=crowd)
    git("config", "core.sparseCheckout", "true", cwd=crowd)
    (crowd / ".git/info/sparse-checkout").write_text("/zz.bin\n")
    git("read-tree", "-mu", "HEAD", cwd=crowd)
    git("checkout", "--", "zz.bin", cwd=crowd)
    listing = git("ls-files", "-z", cwd=crowd)
    assert len(listing) > 1.1 * 1024 * 1024 and listing.endswith(b"\0zz.bin\0")
    git("remote", "add", "origin", remote, cwd=crowd)
    git("fetch", "origin", cwd=crowd)
    last = crowd / "zz.bin"
    os.utime(last, (1, 1))
    checks = receipt(1, crowd)
    assert checks.get("staged") == checks.get("unstaged") == checks["untracked"] == "PASS", checks
    doctor("PASS", "no file here uses them", crowd)
    print("ok idle list over 1 MiB")
    crowd_info = crowd / ".git/info/attributes"
    # The query for the tracked paths without a filter. No path selects one here, so
    # only a whole reply from a Git that succeeded may pass.
    helper.write_text(list_shim)
    whole = '"$REAL_GIT" "$@"'
    stand_in = dict(LIST="none", ANSWER="", **late)
    doctor("PASS", "no file here uses them", crowd, ATTR=whole, **stand_in)
    for name, answer in (
            ("empty", ":"),
            ("cut after its first record", f"{whole} | head -c 41"),
            ("cut before its last record", f"{whole} | head -c {len(listing) - 7}"),
            ("cut inside its last record", f"{whole} | head -c {len(listing) - 1}"),
            ("cut inside a record", f"{whole} | head -c 1100000"),
            ("longer than the list", f"{whole}; printf 'more\\0'"),
            ("of the same length with another byte", f"{whole} | tr z y"),
            ("complete, but with a failure", f"{whole}; exit 1"),
            ("complete, but with a warning", f"{whole}; echo 'warning: unreadable' >&2")):
        blocked(f"{name} reply without filters", cwd=crowd, ATTR=answer, **stand_in)
    for name, cause, answer in (
            ("complete, but killed", "killed", f"{whole}; kill -9 $$"),
            ("cut and killed", "killed", f"{whole} | head -c 1100019; kill -9 $$"),
            ("complete, but timed out", "timed out", f"{whole}; exec sleep 30")):
        stopped = dict(ATTR=answer, JALONNE_GIT_TIMEOUT="2", **stand_in)
        assert receipt(2, crowd, **stopped)["worktree"] == "UNKNOWN", name
        doctor("WARNING", cause, crowd, **stopped)
        print("ok blocked", name, "reply without filters")
    with attributes(crowd_info, select):
        blocked("last path of a list over 1 MiB", cwd=crowd)
    # The missing end could hold the only path that selects the filter.
    for name, answer in (
            ("without its last byte", f"{whole} | head -c {len(listing) - 1}"),
            ("cut inside a path", f"{whole} | head -c 1100000"),
            ("complete, but with a failure", f"{whole}; exit 1"),
            ("complete, but with a warning", f"{whole}; echo 'warning: unreadable' >&2")):
        blocked(f"list {name}", cwd=crowd, LIST="--cached", ANSWER=answer, **late)
    killed = dict(LIST="--cached", ANSWER=f"{whole} | head -c 1100019; kill -9 $$", **late)
    assert receipt(2, crowd, **killed)["worktree"] == "UNKNOWN"
    doctor("WARNING", "Git process was killed", crowd, **killed)
    # An untracked path after a long list of tracked ones still counts.
    (crowd / "zz.pdf").write_text("draft\n")
    with attributes(crowd_info, "*.pdf filter=lfs\n"):
        blocked("untracked file after a list over 1 MiB", cwd=crowd)
    (crowd / "zz.pdf").unlink()

    # A collapsed directory in a sparse index can hide a path that selects it.
    git("sparse-checkout", "set", "--cone", "--sparse-index", "sub")
    blocked("sparse index")
    assert not ran.exists()
