"""Offline repository index and jump tests with an isolated home."""
import json
import os
from pathlib import Path
import stat
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(*args, code=0):
    proc = sp.run([binary, *args], env=env, cwd=home, capture_output=True, timeout=10)
    assert proc.returncode == code, (args, proc)
    return proc.stdout


def report(*args, code=0):
    result = json.loads(run(*args, "--json", code=code))
    assert result["schema"] == 1
    return result


def git(*args):
    sp.run(["git", *args], env=env, cwd=home, timeout=10, capture_output=True, check=True)


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if not p.is_symlink() and p.is_file()}


with tempfile.TemporaryDirectory(prefix="jarvis-index-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", XDG_STATE_HOME=str(home / "state"))
    db = home / "state" / "jarvis" / "projects.v1"
    assert report("find") == {"schema": 1, "root": None, "projects": []}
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
    assert run("go", "api", code=1) == b""
    assert run("go", "/api", code=1) == b""
    run("scan", str(root / "alias") + "/", code=2)
    assert run("go", "team/api") == os.fsencode(primary) + b"\n"
    assert run("go", str(duplicate)) == os.fsencode(duplicate) + b"\n"
    assert run("go", "Cftsk") == os.fsencode(linked) + b"\n"
    assert report("find", "API")["projects"] == sorted(map(str, [primary, duplicate]))
    assert report("find", "missing", code=1)["projects"] == []
    assert b"\x1b" not in run("find")
    assert run("go", "odd", code=1) == b""
    assert snapshot(root) == before

    for path in (root / "alias", root / "absent", home, Path("/")):
        run("scan", path, code=2)
    assert report("find") == listed
    too_deep = root.joinpath(*(["x"] * 33))
    too_deep.mkdir(parents=True)
    run("scan", root, code=2)
    assert report("find") == listed
    primary.rename(root / "moved")
    primary.symlink_to(root / "moved")
    assert run("go", "team/api", code=1) == b""
    assert report("scan", duplicate)["projects"] == [str(duplicate)]
    db.chmod(0o644)
    run("find", code=2)
    run("scan", duplicate, code=2)
    db.chmod(0o600)
    db.write_bytes(b"invalid")
    run("find", code=2)
    run("scan", "--clear")
    assert not db.exists()
    db.symlink_to(home / "test")
    run("scan", duplicate, code=2)
    run("find", code=2)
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
