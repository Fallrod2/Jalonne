"""Keep escaped Unicode scalars intact in workspace JSON."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


with tempfile.TemporaryDirectory(prefix="jalonne-json-unicode-") as directory:
    root = Path(directory).resolve()
    repo = root / "worktree"
    state = root / "state"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(state),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")
    run(root, "git", "init", "-b", "main", repo)

    notes = (
        "before" + chr(0x1FFFE) + "after",
        "before" + chr(0xFFFF) + "after",
        "printable é 🙂",
    )
    for note in notes:
        paused_raw = run(repo, binary, "pause", note, "--json")
        paused = json.loads(paused_raw)
        assert paused["schema"] == 1 and paused["session"]["note"] == note
        resumed = json.loads(run(root, binary, "resume", "--json"))
        assert resumed["schema"] == 1 and resumed["session"]["note"] == note

    # Non-BMP non-printable scalars use an unambiguous plain-text escape.
    run(repo, binary, "pause", notes[0])
    plain = run(root, binary, "resume")
    assert b"\\U0001fffe" in plain and chr(0x1FFFE).encode() not in plain

    # Listing sessions never exposes saved notes, escaped or otherwise.
    recent = run(root, binary, "recent", "--json")
    assert "note" not in json.loads(recent)["sessions"][0]
    assert b"before" not in recent and chr(0x1FFFE).encode() not in recent
    print("ok workspace JSON preserves BMP, non-BMP and printable Unicode")

    # Only invalid UTF-8 gains a byte-exact member. Valid output has no new key.
    def session(*args, cwd=root):
        return json.loads(run(cwd, binary, *args, "--json"))["session"]

    for raw in ("é", "\u0800", "\ud7ff", "\ue000", "\U00010000", "\U0010ffff"):
        saved = session("pause", raw, cwd=repo)
        assert saved["note"] == raw and not any(key.endswith("_hex") for key in saved)
    for raw in (b"caf\xe9", b"\x80", b"\xc0\xaf", b"\xe0\x80\x80", b"\xed\xa0\x80",
                b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\xf7\xbf\xbf\xbf",
                b"\xf8\x88\x80\x80\x80", b"\xfc\x84\x80\x80\x80\x80", b"\xe2\x82",
                b"a\xff\n\xc3\xa9"):
        for saved in (session("pause", raw, cwd=repo), session("resume")):
            assert bytes.fromhex(saved["note_hex"]) == raw
            assert "root_hex" not in saved and "branch_hex" not in saved
            text = "a\xff\né" if raw.startswith(b"a") else raw.decode("latin-1")
            assert saved["note"] == text, saved
        listed = json.loads(run(root, binary, "recent", "--json"))["sessions"][0]
        assert not any(key.startswith("note") for key in listed)

    def identity(text, exact):
        return bytes.fromhex(exact) if exact else text.encode()

    # Both decode to the same JSON string. Some filesystems refuse the first.
    tree = root / "paths"
    names = [os.fsencode(tree) + b"/n\xe9", os.fsencode(tree) + "/n\u00e9".encode()]
    try:
        os.mkdir(tree)
        for name in names:
            os.mkdir(name)
    except OSError:
        print("skip non-UTF-8 paths: the filesystem rejects them")
        sys.exit(0)
    author = ("-c", "user.name=Sample", "-c", "user.email=a@example.invalid")
    for name in names:
        run(root, "git", "init", "-q", "-b", "main", name)
        run(name, "git", *author, "commit", "-q", "--allow-empty", "-m", "baseline")
        run(name, binary, "pause")
    listed = json.loads(run(root, binary, "recent", "--json"))["sessions"][:2]
    assert listed[0]["root"] == listed[1]["root"] and "root_hex" not in listed[0]
    assert [identity(s["root"], s.get("root_hex")) for s in listed] == names[::-1]
    dashboard = json.loads(run(names[0], binary, "--json"))
    assert bytes.fromhex(dashboard["current"]["root_hex"]) == names[0]
    resumed = json.loads(run(root, binary, "resume", "2", "--json"))
    for key in ("session", "current"):
        assert bytes.fromhex(resumed[key]["root_hex"]) == names[0]

    run(names[1], "git", "switch", "-q", "-c", b"topic-\xe9")
    saved = session("pause", cwd=names[1])
    assert bytes.fromhex(saved["branch_hex"]) == b"topic-\xe9" and "root_hex" not in saved

    for command in (("scan", tree), ("find",)):
        found = json.loads(run(root, binary, *command, "--json"))
        assert "root_hex" not in found
        assert len(found["projects"]) == len(found["projects_hex"]) == 2
        pairs = zip(found["projects"], found["projects_hex"])
        assert sorted(identity(*pair) for pair in pairs) == sorted(names)
    proc = sp.run([binary, "go", names[0]], cwd=root, env=env, capture_output=True, timeout=15)
    assert proc.returncode == 1 and not proc.stdout
    assert b"Unsupported project name" in proc.stderr and b"rescan" not in proc.stderr

    far = root / "far"
    run(root, "git", "init", "-q", os.fsencode(far) + b"/n\xf4\x90\x80\x80")
    for command in (("scan", far), ("find",)):
        found = json.loads(run(root, binary, *command, "--json"))
        assert found["projects"] == [f"{far}/n\xf4\x90\x80\x80"], found

    odd_tree = root / os.fsdecode(b"root-\xff")
    run(root, "git", "init", "-q", odd_tree / "né")
    found = json.loads(run(root, binary, "scan", odd_tree, "--json"))
    assert bytes.fromhex(found["root_hex"]) == os.fsencode(odd_tree)
    assert identity(found["projects"][0], found["projects_hex"][0]) == os.fsencode(odd_tree / "né")
    plain_tree = root / "valid"
    run(root, "git", "init", "-q", plain_tree / "né")
    found = json.loads(run(root, binary, "scan", plain_tree, "--json"))
    assert set(found) == {"schema", "root", "projects"}
    print("ok non-UTF-8 paths, branches and notes stay distinguishable in JSON")
