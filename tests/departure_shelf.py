"""Departure tells about changes shelved by a JetBrains IDE, without reading them."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from fixture_files import empty_template, same_advice

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")

SHELVED = "a JetBrains IDE has shelved changes that Git does not see"
UNSEARCHED = "cannot search all of .idea/shelf for changes shelved by a JetBrains IDE"


def run(*args, cwd=None, code=0):
    proc = sp.run(args, env=env, cwd=cwd or repo, stdin=sp.DEVNULL, capture_output=True,
                  timeout=30)
    assert proc.returncode == code and not proc.stderr or args[0] == "git" and not proc.returncode, (
        args, proc)
    return proc.stdout


def git(*args, cwd=None):
    return run("git", "-c", "maintenance.auto=false", *args, cwd=cwd)


def reports(*args, cwd=None):
    """Return the plain and the JSON report of a clean departure."""
    plain = run(binary, "departure", *args, cwd=cwd)
    text = run(binary, "departure", *args, "--json", cwd=cwd)
    assert b"private-marker" not in plain + text, (plain, text)
    same_advice(plain.decode(), json.loads(text)["checks"])
    assert json.loads(text)["exit_code"] == 0, text
    return plain, text


def expect(detail, *args, cwd=None):
    """Require one SKIPPED row with this detail, or the output without a shelf."""
    plain, text = reports(*args, cwd=cwd)
    if detail is None:
        assert (plain, text) == baseline, (plain, text)
        return
    rows = [c for c in json.loads(text)["checks"] if c["id"] == "ide_shelf"]
    assert len(rows) == 1 and rows[0]["status"] == "SKIPPED" and rows[0]["detail"] == detail, text
    assert "Shelf tab" in rows[0]["hint"], rows
    # Every other row stays as it was.
    others = [c for c in json.loads(text)["checks"] if c["id"] != "ide_shelf"]
    assert others == json.loads(baseline[1])["checks"], text


def put(name, parent=None):
    path = (parent or shelf) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("private-marker\n")
    return path


def clear():
    shutil.rmtree(repo / ".idea")


with tempfile.TemporaryDirectory(prefix="jalonne-departure-shelf-") as directory:
    root = Path(directory).resolve()
    repo, remote = root / "repo", root / "remote.git"
    repo.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), LC_ALL="C",
               XDG_STATE_HOME=str(root / "state"), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_CEILING_DIRECTORIES=str(root.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    env["GIT_TEMPLATE_DIR"] = empty_template(root)
    git("init", "-q", "-b", "main")
    (repo / "sub").mkdir()
    (repo / "sub/file").write_text("base\n")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    git("init", "-q", "--bare", str(remote))
    git("remote", "add", "origin", str(remote))
    git("push", "-q", "-u", "origin", "main")
    (repo / ".git/info/exclude").write_text("/.idea\n")
    run(binary, "pause")
    baseline = reports()
    named = reports("--project", "repo", cwd=root)
    assert b"ide_shelf" not in baseline[0] + named[0]
    shelf = repo / ".idea/shelf"

    # No shelf, an empty one and one without patches add nothing.
    (repo / ".idea").mkdir()
    expect(None)
    shelf.mkdir()
    expect(None)
    put("private-marker.xml")
    put("private-marker/shelved.patch.orig")
    put("private-marker/notes.PATCHED")
    (shelf / "private-marker/folder.patch").mkdir()
    os.mkfifo(shelf / "private-marker/pipe.patch")
    put("shelved.patch", repo / ".idea")
    expect(None)
    clear()
    (repo / ".idea").write_text("private-marker\n")
    expect(None)
    (repo / ".idea").unlink()

    # An ignored patch, from the top, from a subfolder and by name.
    patch = put("private-marker/shelved.patch")
    expect(SHELVED)
    expect(SHELVED, cwd=repo / "sub")
    plain, text = reports("--project", "repo", cwd=root)
    assert SHELVED.encode() in plain and SHELVED.encode() in text
    # The patch itself is never opened.
    patch.chmod(0)
    expect(SHELVED)
    # The search adds no Git process.
    events = []
    for present in (True, False):
        if not present:
            patch.unlink()
        trace = root / f"events-{present}"
        sp.run([binary, "departure"], env={**env, "GIT_TRACE2_EVENT": str(trace)}, cwd=repo,
               check=True, capture_output=True, timeout=30)
        events.append(sum(json.loads(line)["event"] == "start"
                          for line in trace.read_text().splitlines()))
    assert events[0] == events[1], events
    put("private-marker.patch")
    expect(SHELVED)
    clear()

    # No link is followed, at any level.
    outside = root / "outside"
    put("shelf/private-marker.patch", outside)
    (repo / ".idea").symlink_to(outside)
    expect(None)
    (repo / ".idea").unlink()
    (repo / ".idea").mkdir()
    shelf.symlink_to(outside / "shelf")
    expect(None)
    shelf.unlink()
    shelf.mkdir()
    (shelf / "private-marker").symlink_to(outside / "shelf")
    (shelf / "private-marker.patch").symlink_to(outside / "shelf/private-marker.patch")
    expect(None)
    clear()

    # Both limits make the search incomplete, never empty.
    deep = shelf.joinpath(*"abcdefg")
    put("private-marker.patch", deep)
    expect(SHELVED)
    (deep / "private-marker.patch").unlink()
    expect(None)
    (deep / "h").mkdir()
    expect(UNSEARCHED)
    clear()
    shelf.mkdir(parents=True)
    for number in range(2000):
        os.close(os.open(shelf / str(number), os.O_CREAT | os.O_WRONLY, 0o600))
    expect(None)
    (shelf / "2000").touch()
    expect(UNSEARCHED)
    clear()

    # Root reads every folder.
    if os.geteuid():
        put("private-marker/shelved.patch")
        for folder in (repo / ".idea", shelf, shelf / "private-marker"):
            for mode in (0, 0o400):  # Listing alone does not tell what an entry is.
                folder.chmod(mode)
                try:
                    expect(UNSEARCHED)
                finally:
                    folder.chmod(0o700)
        # A patch that can be seen outweighs a folder that cannot be read.
        put("private-marker.patch")
        (shelf / "private-marker").chmod(0)
        try:
            expect(SHELVED)
        finally:
            (shelf / "private-marker").chmod(0o700)
        clear()

    # The layout from the IDE: a tracked .idea/.gitignore that ignores the shelf.
    (repo / ".git/info/exclude").write_text("")
    (repo / ".idea").mkdir()
    (repo / ".idea/.gitignore").write_text("/shelf/\n/workspace.xml\n")
    git("add", ".idea")
    git("commit", "-q", "-m", "idea")
    git("push", "-q")
    baseline = reports()
    with (repo / "sub/file").open("a") as stream:
        stream.write("edit\n")
    shelf.mkdir()
    (shelf / "shelved.patch").write_bytes(git("diff"))
    git("restore", "sub/file")
    assert git("status", "--porcelain") == b""
    expect(SHELVED)
print("departure shelf checks passed")
