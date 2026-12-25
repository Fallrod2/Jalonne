"""Offline repository index and jump tests with an isolated home."""
import errno
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess as sp
import sys
import tempfile
import unicodedata

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(*args, code=0):
    proc = sp.run([binary, *args], env=env, cwd=home, capture_output=True, timeout=10)
    assert proc.returncode == code, (args, proc)
    return proc.stdout


def explain(*args, code):
    """Return the only stream that explains why there is no result."""
    proc = sp.run([binary, *args], env=env, cwd=home, capture_output=True, timeout=10)
    assert proc.returncode == code, (args, proc)
    explained, silent = ((proc.stderr, proc.stdout) if args[0] == "go" else
                         (proc.stdout, proc.stderr))
    assert not silent and explained.count(b"\n") == 1, (args, proc)
    return explained.decode()


def report(*args, code=0):
    result = json.loads(run(*args, "--json", code=code))
    assert result["schema"] == 1
    return result


UNSAFE = ("Unsafe index permissions or type: projects.v1 must be your own regular file, "
          "mode 0600, not linked. Fix or remove it in $XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default.")


def fails(*args, message, error_code="other", program=None, **extra):
    """Exit 2, one fixed diagnostic without private paths and the usual JSON."""
    proc = sp.run([program or binary, *args, "--json"], env={**env, **extra}, cwd=home,
                  capture_output=True, timeout=10)
    assert proc.returncode == 2, (args, proc)
    assert json.loads(proc.stdout) == {
        "schema": 1, "error": "index unavailable", "error_code": error_code}, (args, proc)
    assert message.encode() in proc.stderr and proc.stderr.count(b"\n") == 1, (args, proc)
    assert os.fsencode(home) not in proc.stderr, proc


def fault_binary():
    source = Path(__file__).resolve().parents[1]
    output = home / "j-fault"
    others = [p for p in sorted((source / "src").glob("*.c")) if p.name != "projects.c"]
    flags = ["-std=c17", '-DJARVIS_VERSION="test"']
    if sys.platform == "darwin":
        flags.append("-D_DARWIN_C_SOURCE")
    sp.run([*shlex.split(os.environ.get("CC") or "cc"), *flags, source / "tests" / "fault_projects.c",
            *others, "-o", output], timeout=120, check=True)
    return output


def git(*args):
    # Background maintenance must not outlive setup and change a later byte snapshot.
    sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=home, timeout=10, capture_output=True, check=True)


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if not p.is_symlink() and p.is_file()}


# A container whose .git file stands beside a .bare repository is not a checkout.
with tempfile.TemporaryDirectory(prefix="jarvis-bare-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", XDG_STATE_HOME=str(home / "state"))
    identity = ("-c", "user.name=Sample", "-c", "user.email=a@example.invalid")
    seed, library = home / "seed", home / "library"
    for repo in (seed, library):
        git("init", "-b", "main", repo)
        git("-C", repo, *identity, "commit", "--allow-empty", "-m", "fixture")
    git("-C", seed, "-c", "protocol.file.allow=always", "submodule", "add", library, "sub")
    git("-C", seed, *identity, "commit", "-m", "submodule")
    root = home / "dev"
    lab = root / "lab"
    git("clone", "--bare", seed, lab / ".bare")
    (lab / ".git").write_text("gitdir: ./.bare\n")
    assert report("scan", root)["projects"] == []
    checkouts = [lab / "feature" / "topic", lab / "main"]
    git("-C", lab, "worktree", "add", checkouts[1], "main")
    git("-C", lab, "worktree", "add", "-b", "feature/topic", checkouts[0])
    git("-C", checkouts[1], "-c", "protocol.file.allow=always", "submodule", "update", "--init")
    assert (checkouts[1] / "sub" / ".git").is_file()
    own = home / "own"
    git("clone", "--separate-git-dir", own / ".bare", seed, own)
    assert (own / ".git").is_file()
    (own / ".gitmodules").unlink()
    env["PATH"] = str(home / "no-tools")
    for start in (root, lab):
        assert report("scan", start)["projects"] == list(map(str, checkouts))
    assert run("go", "main") == os.fsencode(checkouts[1]) + b"\n"
    assert run("go", "lab", code=1) == b""
    # Files checked out beside .bare keep the root, so submodules stay hidden.
    (lab / ".gitmodules").write_bytes(b"")
    assert report("scan", root)["projects"] == [str(lab)]
    # So does a checkout whose repository, with its own index, is in .bare.
    assert report("scan", own)["projects"] == [str(own)]
    # A saved container is no longer a jump target once it looks bare.
    (lab / ".gitmodules").unlink()
    assert run("go", "lab", code=1) == b""
    # Without a recognizable repository in .bare, the .git file marks a checkout.
    (lab / ".bare").rename(lab / ".store")
    assert report("scan", root)["projects"] == [str(lab)]
    (lab / ".bare").mkdir()
    assert report("scan", root)["projects"] == [str(lab)]
    (lab / ".bare").rmdir()
    (lab / ".bare").symlink_to(lab / ".store")
    assert report("scan", root)["projects"] == [str(lab)]
    # A .git directory is an ordinary repository, whatever stands beside it.
    (lab / ".bare").unlink()
    (lab / ".store").rename(lab / ".bare")
    (lab / ".git").unlink()
    (lab / ".git").mkdir()
    assert report("scan", root)["projects"] == [str(lab)]
    print("ok bare repository layout")


# One accented name has two spellings that look the same. Markers are enough here.
with tempfile.TemporaryDirectory(prefix="jarvis-accents-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=str(home / "no-tools"), HOME=str(home), LC_ALL="C",
               XDG_STATE_HOME=str(home / "state"))

    def spell(form, text):
        return unicodedata.normalize(form, text)

    def project(root, name):
        (root / name / ".git").mkdir(parents=True)

    forms = ("NFC", "NFD")
    for form, other in (forms, forms[::-1]):
        root = home / form
        project(root, spell(form, "Projet été"))
        project(root, spell(form, "Çà/api"))
        project(root, "plain")
        # A filesystem may return another form than the one it was given.
        name = next(p for p in root.iterdir() if p.name.startswith("Projet"))
        nested = next(p for p in root.iterdir() if p.name[0] in "CÇ") / "api"
        run("scan", root)
        for typed in (form, other):
            for query, path in (("Projet été", name), ("projet ét", name), ("jété", name),
                                ("Çà/api", nested), ("Çà/API", nested),
                                (os.path.relpath(name, home), name), (str(name), name)):
                query = spell(typed, query)
                assert run("go", query) == os.fsencode(path) + b"\n", (form, query)
                assert report("find", query)["projects"] == [str(path)], (form, query)
            for query in ("Projet èté", "Projet ete\u0301x", "Projet été/api"):
                assert run("go", spell(typed, query), code=1) == b""

    # Both spellings can coexist on Linux. Exact bytes win, a third spelling ties.
    twins = home / "twins"
    names = [spell(form, "été") for form in forms]
    mixed = names[0][0] + names[1][2:]
    project(twins, names[0])
    try:
        project(twins, names[1])
    except FileExistsError:
        print("skip: this filesystem holds one spelling only")
    else:
        run("scan", twins)
        for name in names:
            assert run("go", name) == os.fsencode(twins / name) + b"\n"
            assert report("find", name)["projects"] == [str(twins / name)]
        assert run("go", mixed, code=1) == b""
        assert report("find", mixed)["projects"] == sorted(str(twins / n) for n in names)

    # Every letter of the table, and bytes that only resemble one. The index is
    # written directly because no filesystem accepts all of these names.
    letters = "".join(map(chr, range(0xc0, 0x180)))
    db = home / "state" / "jarvis" / "projects.v1"

    def index(*paths):
        db.write_bytes(b"\0".join([b"JARVIS-PROJECTS-1", b"/w", *(b"/w/" + p for p in paths)]) + b"\0\0")

    def found(query):
        proc = sp.run([binary, "find", query], env=env, cwd=home, capture_output=True, timeout=10)
        assert proc.returncode in (0, 1) and not proc.stderr, proc
        return proc.returncode == 0

    for form, other in (forms, forms[::-1]):
        index(spell(form, letters).encode())
        assert found(spell(other, letters).encode())
    accented = [letter for letter in letters if len(spell("NFD", letter)) == 2]
    for letter in accented:
        index(*(spell("NFD", other).encode() for other in accented if other != letter))
        assert not found(letter.encode()), letter
    index(b"\xe9", b"\xe0\x83\xa9", b"\xc3", b"e\xcc", b"\xcc\x81", b"o\xc3\xa7")
    assert not found("é".encode()) and not found(spell("NFD", "é").encode())
    print("ok both spellings of accented project names")


with tempfile.TemporaryDirectory(prefix="jarvis-index-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", XDG_STATE_HOME=str(home / "state"))
    db = home / "state" / "jarvis" / "projects.v1"
    assert report("find") == {"schema": 1, "root": None, "projects": []}
    for args, code in ((("find",), 0), (("find", "api"), 1), (("go", "api"), 1)):
        assert "No project index yet. Run j scan ROOT" in explain(*args, code=code)
    assert not db.parent.exists()
    for args in (("go",), ("go", "--json"), ("find", ""), ("scan",),
                 ("scan", "--clear", "--json"), ("scan", "foo", "bar")):
        run(*args, code=64)

    root = home / "work spaces"
    primary = root / "team" / "api"
    duplicate = root / "api"
    linked = root / "Café $'task'"
    controls = root / "odd\n\x1b[31m"
    for repo in [primary, duplicate, controls, primary / "nested",
                 root / "vendor" / "dependency", root / ".private"]:
        git("init", "-b", "main", repo)
    git("-C", primary, "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "fixture")
    git("-C", primary, "worktree", "add", "--detach", linked)
    # Some filesystems return Unicode names in a different normalization form.
    linked = next(p for p in root.iterdir() if p.name.startswith("Caf"))
    actual = [primary, duplicate, linked, controls]
    (root / "cycle").symlink_to(root)
    (root / "alias").symlink_to(primary)
    (root / "maybe").mkdir()
    (root / "maybe" / ".git").symlink_to(primary / ".git")
    before = snapshot(root)
    # No Git, shell helpers or external programs are needed for scanning and jumping.
    env["PATH"] = str(home / "no-tools")
    listed = report("scan", root)
    assert listed["root"] == str(root) and listed["projects"] == sorted(map(str, actual))
    assert report("find") == listed
    assert stat.S_IMODE(db.stat().st_mode) == 0o600
    assert stat.S_IMODE(db.parent.stat().st_mode) == 0o700
    # An index reachable under a second name is neither read nor replaced.
    index, second = db.read_bytes(), home / "second-name"
    os.link(db, second)
    for args in (("find",), ("go", "team/api"), ("scan", root)):
        run(*args, code=2)
        assert db.read_bytes() == index and db.samefile(second)
    second.unlink()
    assert run("go", "api", code=1) == b""
    assert "Several projects match." in explain("go", "api", code=1)
    for command in ("find", "go"):
        assert "fewer letters" in explain(command, "missing", code=1)
        advice = explain(command, str(root / "alias"), code=1)
        assert "complete saved path" in advice and "without symbolic links" in advice
        assert "folder name" in advice and str(root) not in advice
    assert report("find", str(root / "alias"), code=1)["projects"] == []
    assert run("go", str(primary)) == os.fsencode(primary) + b"\n"
    assert run("go", "/api", code=1) == b""
    run("scan", str(root / "alias") + "/", code=2)
    assert run("go", "team/api") == os.fsencode(primary) + b"\n"
    assert run("go", str(duplicate)) == os.fsencode(duplicate) + b"\n"
    # Shell completion adds a slash to a directory name.
    for slashes in ("/", "//", "///"):
        assert run("go", f"team/api{slashes}") == os.fsencode(primary) + b"\n"
        assert run("go", f"{duplicate}{slashes}") == os.fsencode(duplicate) + b"\n"
        assert run("go", f"{linked.name}{slashes}") == os.fsencode(linked) + b"\n"
        assert (report("find", f"api{slashes}")["projects"] ==
                sorted(map(str, [primary, duplicate])))
        assert run("go", slashes, code=1) == b""
        assert report("find", slashes, code=1)["projects"] == []
    assert run("go", "Cftsk") == os.fsencode(linked) + b"\n"
    assert report("find", "API")["projects"] == sorted(map(str, [primary, duplicate]))
    assert report("find", "missing", code=1)["projects"] == []
    assert b"\x1b" not in run("find")
    assert run("go", "odd", code=1) == b""
    assert snapshot(root) == before

    for path in (root / "alias", root / "absent", Path("/")):
        fails("scan", path, message="Invalid root")
    fails("scan", home, message="state is inside the root", error_code="state_location")
    for args in (("scan", root), ("find",)):
        fails(*args, message="No usable state location", error_code="state_location",
              HOME="", XDG_STATE_HOME="")
    db.parent.chmod(0o755)
    fails("scan", root, message="Unsafe or unwritable state", error_code="state_unsafe")
    fails("find", message="Unsafe or unwritable state", error_code="state_unsafe")
    db.parent.chmod(0o700)
    assert report("find") == listed

    # Only an entry that vanished after readdir is skipped. Other errors abort.
    path = env["PATH"]
    env["PATH"] = os.environ["PATH"]
    faulty = fault_binary()
    env["PATH"] = path
    churn = home / "churn"
    for repo in (churn / "gone", churn / "kept"):
        (repo / ".git").mkdir(parents=True)
    (churn / "swap").write_bytes(b"")
    saved = db.read_bytes()
    for call, name in (("fstatat", "gone"), ("openat", "gone"), ("fstatat", "swap")):
        proc = sp.run([faulty, "scan", churn, "--json"], cwd=home, capture_output=True,
                      env=dict(env, FAULT_CALL=call, FAULT_NAME=name,
                               FAULT_ERRNO=str(errno.ENOENT)), timeout=10)
        assert proc.returncode == 0 and not proc.stderr, (call, name, proc)
        expected = [churn / "kept"] if name == "gone" else [churn / "gone", churn / "kept"]
        assert json.loads(proc.stdout)["projects"] == list(map(str, expected))
        db.write_bytes(saved)
    for call in ("fstatat", "openat"):
        for code, message in ((errno.EACCES, "Directory unreadable"),
                              (errno.EIO, "system or I/O error"),
                              (errno.EMFILE, "Limit reached: open files"),
                              (errno.ENOTDIR if call == "openat" else errno.ELOOP,
                               "changed during the scan")):
            fails("scan", churn, message=message, program=faulty, FAULT_CALL=call,
                  FAULT_NAME="gone", FAULT_ERRNO=str(code))
            assert db.read_bytes() == saved
    if os.geteuid():
        locked = churn / "locked"
        locked.mkdir()
        for target in (locked, churn):
            for mode in (0, 0o600):
                target.chmod(mode)
                fails("scan", churn, message="Directory unreadable")
                target.chmod(0o700)
        assert db.read_bytes() == saved
    too_deep = root.joinpath(*(["x"] * 33))
    too_deep.mkdir(parents=True)
    fails("scan", root, message="Limit reached: 32 directory levels")
    assert report("find") == listed
    primary.rename(root / "moved")
    primary.symlink_to(root / "moved")
    assert run("go", "team/api", code=1) == b""
    empty = home / "empty"
    empty.mkdir()
    for args, code in ((("scan", str(empty)), 0), (("find",), 0),
                       (("find", "api"), 1), (("go", "api"), 1)):
        assert "The last scan found no projects." in explain(*args, code=code)
    assert report("scan", duplicate)["projects"] == [str(duplicate)]
    db.chmod(0o644)
    for args in (("find",), ("scan", duplicate)):
        fails(*args, message=UNSAFE, error_code="state_unsafe")
    assert b"projects.v1" in sp.run([binary, "scan", "--clear"], env=env, cwd=home,
                                   capture_output=True, timeout=10).stderr
    run("scan", "--clear", code=2)
    db.chmod(0o600)
    for damaged in (b"invalid", b""):
        db.write_bytes(damaged)
        fails("find", message="Invalid projects.v1", error_code="index_damaged")
    run("scan", "--clear")
    assert not db.exists()
    db.symlink_to(home / "test")
    for args in (("scan", duplicate), ("find",)):
        fails(*args, message=UNSAFE, error_code="state_unsafe")
    assert b"projects.v1" in sp.run([binary, "scan", "--clear"], env=env, cwd=home,
                                   capture_output=True, timeout=10).stderr
    run("scan", "--clear", code=2)
    assert db.is_symlink() and not (home / "test").exists()
    # A whole-component suffix outranks prefix and gapped matches. Markers
    # are enough here because scanning never reads them.
    db.unlink()
    ranked = home / "ranked"
    nested = ranked / "school" / "team" / "api"
    longer = ranked / "team" / "api-old"
    partial = ranked / "steam" / "api"
    for repo in (nested, longer, partial):
        (repo / ".git").mkdir(parents=True)
    run("scan", ranked)
    assert run("go", "team/api") == os.fsencode(nested) + b"\n"
    assert report("find", "team/api")["projects"] == list(map(str, [nested, longer, partial]))
    # Another ASCII case is still the whole suffix, not a partial match.
    assert run("go", "Team/API") == os.fsencode(nested) + b"\n"
    assert report("find", "Team/API")["projects"] == list(map(str, [nested, longer, partial]))
    # The saved path counts, including the scan root, as for j resume.
    assert run("go", "ranked/team/api-old") == os.fsencode(longer) + b"\n"
    # Two whole suffixes tie, even if one is the entire root-relative path.
    for tied in (ranked / "labs" / "team" / "api", ranked / "team" / "api"):
        (tied / ".git").mkdir(parents=True)
        run("scan", ranked)
        for query in ("team/api", "Team/API"):
            assert run("go", query, code=1) == b""
            assert report("find", query)["projects"][:2] == sorted(map(str, [nested, tied]))
        assert run("go", str(tied)) == os.fsencode(tied) + b"\n"
        (tied / ".git").rmdir()
    # Ancestors that are searchable but not listable must not hide state or
    # projects. Root ignores these permission bits.
    if os.geteuid():
        locked = home / "locked"
        user = locked / "me"
        project = user / "dev" / "proj"
        env.update(PATH=os.environ["PATH"], HOME=str(user), XDG_STATE_HOME=str(user / "state"))
        git("init", "-b", "main", str(project))
        locked.chmod(0o111)
        try:
            assert report("scan", user / "dev")["projects"] == [str(project)]
            assert report("find")["projects"] == [str(project)]
            assert run("go", "proj") == os.fsencode(project) + b"\n"
            (user / "dev").rename(user / "real")
            (user / "dev").symlink_to(user / "real")
            assert run("go", "proj", code=1) == b""
            run("scan", "--clear")
        finally:
            locked.chmod(0o700)
    print("ok project discovery, fuzzy search, stale paths and index privacy")
