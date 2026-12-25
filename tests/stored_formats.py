"""Read and write the saved formats of released versions, without trusting j for either."""
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

# Files as 0.2.0 and later write them. Never regenerate these bytes to make a
# failure pass: users have such files. The paths are synthetic and absent.
NOTE = "0123456789abcde\n" * 64
HEAD1, HEAD2 = "0123456789abcdef0123456789abcdef01234567", "fedcba98" * 8
ENTRIES = (
    b"/nonexistent/caf\xc3\xa9\0main\0" + HEAD1.encode() + b"\0" + NOTE.encode() + b"\0"
    b"\0\0\0\0\x65\x53\xf1\x00" b"\0\0\0\x02" b"\0\0\0\x03" b"\0\0\x01\x05",
    b"/nonexistent/detached\0\0" + HEAD2.encode() + b"\0next step\0"
    b"\0\0\0\x01\x00\x00\x00\x02" b"\0\0\0\0" b"\0\0\0\0" b"\0\0\0\0",
    b"/nonexistent/unborn\0feature/x\0\0\0"
    b"\0\0\0\0\0\0\0\0" b"\0\0\0\x01" b"\0\0\0\x01" b"\0\0\0\x08",
)
SESSIONS = b"JARVIS1\0\x03" + b"".join(ENTRIES) + b"\x0b\x09\x1c\x67"
PROJECTS = (b"JARVIS-PROJECTS-1\0/nonexistent\0/nonexistent/team/api\0"
            b"/nonexistent/caf\xc3\xa9\0/nonexistent\0\0")
FIELDS = ("root", "branch", "head", "note", "saved", "staged", "modified", "untracked")
EXPECTED = [dict(zip(FIELDS, values)) for values in (
    ("/nonexistent/café", "main", HEAD1, NOTE, 1700000000, 1, 2, 260),
    ("/nonexistent/detached", "", HEAD2, "next step", 4294967298, -1, -1, -1),
    ("/nonexistent/unborn", "feature/x", "", "", 0, 0, 0, 7),
)]


def checksum(data):
    """FNV-1a, 32 bits."""
    value = 0x811C9DC5
    for byte in data:
        value = (value ^ byte) * 0x01000193 % 2**32
    return struct.pack(">I", value)


def decode_sessions(data):
    assert data[:8] == b"JARVIS1\0" and data[-4:] == checksum(data[:-4]), data
    count, rest, sessions = data[8], data[9:-4], []
    for _ in range(count):
        *texts, rest = rest.split(b"\0", 4)
        saved, *counts = struct.unpack(">Q3I", rest[:20])
        rest = rest[20:]
        sessions.append(dict(zip(FIELDS, (*(text.decode() for text in texts), saved,
                                          *(value - 1 for value in counts)))))
    assert not rest, rest
    return sessions


def decode_projects(data):
    magic, root, *paths, last, empty = data.split(b"\0")
    assert magic == b"JARVIS-PROJECTS-1" and last == empty == b"", data
    return root, paths


with tempfile.TemporaryDirectory(prefix="jalonne-formats-") as directory:
    root = Path(directory).resolve()
    state = root / "state/jarvis"
    state.mkdir(parents=True, mode=0o700)
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

    def run(cwd, *args, code=0):
        proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert proc.returncode == code, (args, code, proc.returncode, proc.stdout, proc.stderr)
        return proc.stdout

    def report(*args, code=0):
        result = json.loads(run(root, binary, *args, "--json", code=code))
        assert result.pop("schema") == 1
        return result

    def git(cwd, *args):
        return run(cwd, "git", "-c", "maintenance.auto=false", *args)

    def store(name, data):
        path = state / name
        path.write_bytes(data)
        path.chmod(0o600)
        return path

    # Read fixed bytes. The files must survive reading unchanged.
    sessions, projects = store("sessions.v1", SESSIONS), store("projects.v1", PROJECTS)
    assert decode_sessions(SESSIONS) == EXPECTED
    listed = [{key: value for key, value in entry.items() if key != "note"}
              for entry in EXPECTED]
    assert report("recent") == {"sessions": listed, "state_exists": True}
    for number, entry in enumerate(EXPECTED, 1):
        assert report("resume", str(number), code=1) == {
            "session": entry, "current": None, "changed": None, "saved_commit": None,
            "operation": None,
            "submodule_files": None, "submodule_no_commit": None, "changes_reason": None}
    assert report("find") == {"root": "/nonexistent", "projects": [
        "/nonexistent", "/nonexistent/café", "/nonexistent/team/api"]}
    assert report("find", "café")["projects"] == ["/nonexistent/café"]
    assert report("find", "team/api")["projects"] == ["/nonexistent/team/api"]
    assert sessions.read_bytes() == SESSIONS and projects.read_bytes() == PROJECTS

    # Rewriting the history keeps the other entries byte for byte.
    run(root, binary, "forget", "2")
    kept = b"JARVIS1\0\x02" + ENTRIES[0] + ENTRIES[2]
    assert sessions.read_bytes() == kept + checksum(kept)

    # Write new entries above the old ones, then decode them without j.
    work = root / "work"
    dirty, detached, unborn = work / "projet é", work / "detached", work / "unborn"
    for repo in (dirty, detached, unborn):
        git(root, "init", "-q", "-b", "main", repo)
    for name in "abcdef":
        (dirty / name).write_text("one\n")
    git(dirty, "add", ".")
    git(dirty, "commit", "-q", "-m", "base")
    for name in "abc":
        (dirty / name).write_text("two\n")
    git(dirty, "add", ".")
    for name in "de":
        (dirty / name).write_text("two\n")
    (dirty / "new").touch()
    git(detached, "commit", "-q", "--allow-empty", "-m", "base")
    git(detached, "checkout", "-q", "--detach")
    # A selected clean filter would run code, so the counts stay unknown.
    (detached / ".git/info/attributes").write_text("* filter=fixture\n")
    (detached / "selected").touch()
    git(detached, "config", "filter.fixture.clean", "false")
    before = int(time.time())
    for repo, note in ((unborn, ()), (detached, ("é" * 512,)), (dirty, ("next step",))):
        run(repo, binary, "pause", *note)
    after = int(time.time())
    data = sessions.read_bytes()
    written = decode_sessions(data)
    for entry in written[:3]:
        assert before <= entry.pop("saved") <= after
    commits = [git(repo, "rev-parse", "HEAD").decode().strip() for repo in (dirty, detached)]
    assert written == [
        dict(root=str(dirty), branch="main", head=commits[0], note="next step",
             staged=3, modified=2, untracked=1),
        dict(root=str(detached), branch="", head=commits[1], note="é" * 512,
             staged=-1, modified=-1, untracked=-1),
        dict(root=str(unborn), branch="main", head="", note="",
             staged=0, modified=0, untracked=0),
        EXPECTED[0], EXPECTED[2]]
    assert data[:-4].endswith(ENTRIES[0] + ENTRIES[2])

    run(root, binary, "scan", work)
    top, paths = decode_projects(projects.read_bytes())
    assert top == os.fsencode(work)
    assert sorted(paths) == sorted(map(os.fsencode, (dirty, detached, unborn)))
    # A correct checksum does not make the content valid. The limit itself is accepted.
    entries = [b"/nonexistent/%d\0\0\0\0" % n + bytes(20) for n in range(33)]
    full = b"JARVIS1\0\x20" + b"".join(entries[:32])
    sessions.write_bytes(full + checksum(full))
    assert len(report("recent")["sessions"]) == 32
    for body in (b"\x21" + b"".join(entries), b"\x02" + entries[0] * 2,
                 b"\x01" + entries[0] + b"\0"):
        body = b"JARVIS1\0" + body
        damaged = body + checksum(body)
        sessions.write_bytes(damaged)
        assert report("recent", code=2)["error_code"] == "history_damaged"
        run(unborn, binary, "pause", "replacement", code=2)
        assert sessions.read_bytes() == damaged
    print("ok saved sessions and project index keep the released formats")
