"""Clones that borrow objects stay clean only while every object store is available."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def git(cwd, *args):
    sp.run(["git", "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
           check=True, capture_output=True, timeout=15)


def files():
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not p.is_symlink()}


def report(cwd, code, *args, **extra):
    proc = sp.run([binary, *args], cwd=cwd, env=env | extra, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout)
    # A saved path is part of the sweep JSON. No output may name a store.
    assert b"private-store" not in proc.stdout and not proc.stderr
    return proc.stdout


def checks(cwd, code, command, *args, **extra):
    raw = report(cwd, code, command, *args, "--json", **extra)
    return {c["id"]: c["status"] for c in json.loads(raw)["checks"]}


def available(cwd, **extra):
    assert "objects" not in checks(cwd, 0, "departure", **extra)
    # Doctor also warns about the variable itself.
    found = checks(cwd, 1 if extra else 0, "doctor", **extra)
    assert "objects" not in found and ("environment" in found) == bool(extra), found


def unavailable(cwd, **extra):
    for command in ("departure", "doctor"):
        found = checks(cwd, 2, command, **extra)
        assert found["objects"] == "UNKNOWN" and "FAIL" not in found.values(), found


def borrow(*lines):
    listing.write_text("".join(line + "\n" for line in lines))


with tempfile.TemporaryDirectory(prefix="jarvis-alternates-") as directory:
    root = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    server, base = root / "server.git", root / "private-store"
    url = server.as_uri()
    git(root, "init", "--bare", "-b", "main", server)
    git(server, "config", "uploadpack.allowFilter", "true")
    git(root, "init", "-b", "main", base)
    for text in ("first\n", "second\n"):
        (base / "old").write_text(text)
        git(base, "add", ".")
        git(base, "commit", "-m", "old")
    git(base, "push", url, "main")

    clone = root / "clone"
    git(root, "clone", "--reference", base, url, clone)
    (clone / "new").write_text("new\n")
    git(clone, "add", ".")
    git(clone, "commit", "-m", "new")
    git(clone, "push")
    report(clone, 0, "pause")
    available(clone)
    row = json.loads(report(root, 0, "sweep", "--json"))["projects"][0]
    assert row["status"] == "CLEAN" and row["cached_upstream"] == {"ahead": 0, "behind": 0}

    # Equal tips stay local, so only the older history goes away with the store.
    moved = root / "moved"
    base.rename(moved)
    lost = sp.run(["git", "show", "HEAD:old"], cwd=clone, env=env, capture_output=True, timeout=15)
    assert lost.returncode
    before = files()
    unavailable(clone)
    named = checks(root, 2, "departure", "--project", "clone")
    assert named["objects"] == "UNKNOWN" and named["current_branch"] == "PASS"
    assert b"UNKNOWN  objects" in report(clone, 2, "departure")
    assert b"UNKNOWN  objects" in report(clone, 2, "doctor")
    row = json.loads(report(root, 2, "sweep", "--json"))["projects"][0]
    assert row["status"] == "UNKNOWN" and row["cached_upstream"] is None
    assert b"alternate store unavailable" in report(root, 2, "sweep")
    assert files() == before

    # A linked worktree borrows through its main checkout.
    linked = root / "linked"
    git(clone, "worktree", "add", "--no-checkout", "--detach", linked)
    assert checks(linked, 2, "departure")["objects"] == "UNKNOWN"
    git(clone, "worktree", "remove", "--force", linked)

    # Follow the entries Git accepts: relative, quoted, commented, nested or cyclic.
    listing = clone / ".git/objects/info/alternates"
    store = moved / ".git/objects"
    nested = root / "nested \"é"
    (nested / "info").mkdir(parents=True)
    (nested / "info/alternates").write_text(f"{store}\n{clone}/.git/objects\n")
    quoted = '"' + str(nested).replace('"', '\\"').replace("é", "\\303\\251") + '"'
    borrow("# /private-store/comment", "", os.path.relpath(store, listing.parents[1]))
    available(clone)
    borrow(quoted)
    available(clone)
    borrow(str(nested), str(nested) + "/", str(store))
    available(clone)
    borrow(str(store), str(root / "server.git/HEAD"))
    unavailable(clone)
    (nested / "info/alternates").write_text(f"{base}/.git/objects\n")
    borrow(quoted)
    unavailable(clone)
    (nested / "info/alternates").unlink()

    # Git reads no more than six levels. Stop before an unreasonable list.
    levels = [root / f"level-{i}" for i in range(7)]
    for level, following in zip(levels, levels[1:] + [store]):
        (level / "info").mkdir(parents=True)
        (level / "info/alternates").write_text(f"{following}\n")
    borrow(str(levels[2]))
    available(clone)
    borrow(str(levels[0]))
    unavailable(clone)
    borrow(*[str(store)] * 256)
    available(clone)
    borrow(*[str(store)] * 257)
    unavailable(clone)

    # Git skips every pack when it cannot list their directory.
    borrow(str(store))
    git(moved, "repack", "-adq")
    packs, elsewhere = store / "pack", root / "elsewhere"
    available(clone)
    packs.rename(elsewhere)
    packs.symlink_to(elsewhere)
    available(clone)
    elsewhere.rename(root / "unmounted")
    unavailable(clone)
    packs.unlink()
    (root / "unmounted").rename(packs)
    if os.geteuid():
        packs.chmod(0)
        unavailable(clone)
        packs.chmod(0o700)
    available(clone)

    # The environment adds stores, relative to the top of the worktree.
    listing.unlink()
    folder = clone / "folder"
    folder.mkdir()
    available(folder, GIT_ALTERNATE_OBJECT_DIRECTORIES="../moved/.git/objects")
    unavailable(folder, GIT_ALTERNATE_OBJECT_DIRECTORIES=f"{store}:{base}/.git/objects")

    # Objects left out on purpose do not make a healthy clone look damaged.
    partial, shallow, both = root / "partial", root / "shallow", root / "both"
    git(root, "clone", "--filter=blob:none", url, partial)
    git(root, "clone", "--filter=blob:none", "--reference", moved, url, both)
    git(root, "clone", "--depth=1", url, shallow)
    absent = sp.run(["git", "--no-lazy-fetch", "rev-list", "--objects", "--missing=print", "--all"],
                    cwd=partial, env=env, capture_output=True, check=True, timeout=15)
    assert b"?" in absent.stdout
    available(partial)
    available(both)
    found = checks(shallow, 1, "doctor")
    assert found["clone"] == "WARNING" and "objects" not in found
    found = checks(shallow, 2, "departure")
    assert found["history"] == "UNKNOWN" and "objects" not in found
    print("ok alternates reachable, missing, nested and bounded, with partial and shallow clones")
