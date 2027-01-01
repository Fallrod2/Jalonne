"""Exercise opt-in note input and unambiguous saved-project lookup."""
import json
import os
from pathlib import Path
import pty
import subprocess as sp
import sys
import tempfile
import unicodedata

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, cwd=None, data=b"", code=0):
    proc = sp.run([binary, *args], cwd=cwd or home, env=env, input=data,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, proc.returncode)
    if code and "--json" not in args:
        assert not proc.stdout
    return proc.stdout


def report(*args, **kwargs):
    obj = json.loads(run(*args, "--json", **kwargs))
    assert obj["schema"] == 1
    return obj


def dropped_project(fill):
    """A pause at the limit names the project it drops. fill holds 30 other repositories."""
    env["XDG_STATE_HOME"] = str(home / "drop-state")
    first, gone, new = (home / "drop" / name / "lib" for name in ("first", "gone", "new"))
    odd = home / "drop/odd\x1b[31m"
    for root in (first, gone, new, odd):
        sp.run(["git", "init", "-q", "-b", "main", "--template=", root], env=env, check=True,
               timeout=15)

    def pause(root):
        text = run("pause", "PRIVATE_NOTE", cwd=root).decode()
        assert "PRIVATE_NOTE" not in text and "\x1b" not in text, text
        return text

    def warning(name):
        return ("Warning  Project limit reached. Dropped the oldest entry and any note it had:\n"
                f"         {name}\n"
                "         j sweep no longer checks it. Run j departure in that folder.\n"
                "         To make room, run j forget on a project you have finished.\n")

    assert len(fill) == 30
    for root in (first, gone, odd, *fill[:29]):
        assert "Warning" not in pause(root)
    gone.rename(gone.parent / "archived")
    # The oldest entry goes, although the folder of the next one is missing.
    assert pause(fill[29]).endswith(warning("first/lib"))
    roots = [s["root"] for s in report("recent")["sessions"]]
    assert len(roots) == 32 and roots[-1] == str(gone) and str(first) not in roots, roots
    # No saved entry shares this folder name, but the project being paused does.
    assert pause(new).endswith(warning("gone/lib"))
    # Forget makes room, so the next pause drops nothing.
    run("forget", "--project", fill[0])
    assert "Warning" not in pause(first)
    # Names are escaped for the terminal. JSON still has only the boolean.
    before = (home / "drop-state/jarvis/sessions.v1").read_bytes()
    assert pause(fill[0]).endswith(warning("odd\\u001b[31m"))
    (home / "drop-state/jarvis/sessions.v1").write_bytes(before)
    obj = report("pause", cwd=fill[0])
    assert obj["project_dropped"] is True and "odd" not in json.dumps(obj), obj
    env["XDG_STATE_HOME"] = str(home / "state")


def move_note_at_limit(fill):
    """Follow the full-history move procedure without dropping another note."""
    env["XDG_STATE_HOME"] = str(home / "move-state")
    assert len(fill) == 31
    other_notes = {str(root): f"note {i}" for i, root in enumerate(fill)}
    for root, note in other_notes.items():
        run("pause", note, cwd=root)
    def note_bytes(session):
        if "note_hex" in session:
            return bytes.fromhex(session["note_hex"])
        return session["note"].encode()

    # A CRLF input delimiter preserves an original trailing LF, CRLF or CR.
    for i, ending in enumerate((b"\n", b"\r\n", b"\r", b"\xff\r")):
        old, new = home / f"move-old-{i}", home / f"move-new-{i}"
        sp.run(["git", "init", "-q", "-b", "main", "--template=", old], env=env, check=True,
               timeout=15)
        moved_note = b"moved note\nsecond\tline" + ending
        run("pause", "--stdin", data=moved_note + b"\r\n", cwd=old)
        old.rename(new)
        assert len(report("recent")["sessions"]) == 32
        missing = report("resume", "--project", old, code=1)
        assert missing["current"] is None and note_bytes(missing["session"]) == moved_note
        with tempfile.NamedTemporaryFile(dir=home) as copy:
            copy.write(note_bytes(missing["session"]) + b"\r\n")
            copy.flush()
            private_file = Path(copy.name)
            assert private_file.stat().st_mode & 0o077 == 0
            assert private_file.read_bytes() == moved_note + b"\r\n"
            run("forget", "--project", old)
            assert len(report("recent")["sessions"]) == 31
            result = report("pause", "--stdin", data=private_file.read_bytes(), cwd=new)
            assert result["project_dropped"] is False
            assert note_bytes(report("resume", "--project", new)["session"]) == moved_note
        result = report("recent")["sessions"]
        expected = {**{root: note.encode() for root, note in other_notes.items()}, str(new): moved_note}
        assert len(result) == 32 and {row["root"] for row in result} == set(expected)
        for root, note in expected.items():
            assert note_bytes(report("resume", "--project", root)["session"]) == note
        run("forget", "--project", new)
    env["XDG_STATE_HOME"] = str(home / "state")


with tempfile.TemporaryDirectory(prefix="jarvis-named-") as directory:
    home = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C", GIT_ALLOW_PROTOCOL="file",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               XDG_STATE_HOME=str(home / "state"), GIT_AUTHOR_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_NAME="Fixture",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    db = home / "state/jarvis/sessions.v1"
    one, two, third, dashed = (home / p for p in
                               ("lab one/api", "lab two/api", "myapi", "-équipe=a"))
    for root in (one, two, third, dashed):
        sp.run(["git", "init", "-q", "-b", "main", root], env=env, check=True, timeout=15)
    for args in (("resume", "--project"), ("resume", "--project", ""),
                 ("resume", "--project="),
                 ("resume", "--project", "--json"), ("resume", "--project", "api", "1"),
                 ("resume", "1", "--project", "api"), ("resume", "--project", "api", "--project", "api"),
                 ("resume", "--project=api", "--project=api"),
                 ("resume", "--project=api", "--project", "api"),
                 ("resume", "--project", "api", "--project=api"),
                 ("pause", "note", "--stdin"), ("pause", "--stdin", "note"),
                 ("pause", "--stdin", "--stdin"), ("pause", "--keep-note", "--stdin"),
                 ("pause", "--keep-note", "text"), ("pause", "--keep-note", "--keep-note"),
                 ("pause", "--stdin", "--", "literal")):
        run(*args, cwd=one, code=64)
    assert not db.exists()
    assert report("pause", "--keep-note", cwd=one)["session"]["note"] == ""
    note = "Revoir le cas vide"
    result = run("pause", "--stdin", data=note.encode() + b"\r\n", cwd=one)
    assert note.encode() not in result
    assert report("resume", "--project", "api")["session"]["note"] == note
    for selector in ("api/", "api///", str(one) + "/"):
        assert report("resume", "--project", selector)["session"]["note"] == note
        assert run("resume", "--path", "--project", selector) == os.fsencode(one) + b"\n"
    saved = db.read_bytes()
    too_long = "x" * 1025
    for args, message in (
        (("pause", "-todo"), b'See j pause --help.'),
        (("recent", "3"), b'See j recent --help.'),
        (("resume", "oops"), b'See j resume --help.'),
        (("forget",), b'See j forget --help.'),
        (("pause", too_long), b'at most 1024 bytes'),
    ):
        proc = sp.run([binary, *args], cwd=one, env=env, capture_output=True, timeout=15)
        assert proc.returncode == 64 and not proc.stdout
        assert message in proc.stderr and too_long.encode() not in proc.stderr
        if args == ("pause", "-todo"):
            assert b'j pause -- "-note"' in proc.stderr
    quote = b'Put the note in quotes, for example j pause "next step".'
    for args in (("fix", "the", "bug"), ("-m", "fix"), ("--message", "fix", "it")):
        proc = sp.run([binary, "pause", *args], cwd=one, env=env, capture_output=True,
                      timeout=15)
        assert proc.returncode == 64 and not proc.stdout
        assert b"See j pause --help." in proc.stderr and quote in proc.stderr
        assert b"bug" not in proc.stderr and b"-m" not in proc.stderr
        assert b'"-note"' not in proc.stderr
    for args in (("-todo",), ("note", "--bogus"), ("--json", "--json")):
        proc = sp.run([binary, "pause", *args], cwd=one, env=env, capture_output=True,
                      timeout=15)
        assert proc.returncode == 64 and quote not in proc.stderr
    assert db.read_bytes() == saved
    assert b'j pause -- "-note"' in run("pause", "--help")
    run("pause", "other", cwd=third)
    assert run("resume", "--path", "--project", "api") == os.fsencode(one) + b"\n"
    (one / "scratch").touch()
    refreshed = report("pause", "--keep-note", cwd=one)["session"]
    assert refreshed["note"] == note and refreshed["untracked"] == 1
    assert report("resume")["session"] == refreshed
    run("pause", "unrelated", cwd=two)
    before = db.read_bytes()
    absent = "No saved project has this name. Check j recent."
    several = "Several saved projects match. Use a longer path, such as --project team/api."
    for query, message in (("api", several), ("api/", several), ("API/", absent), ("absent", absent),
                           ("one/api", absent), ("///", absent)):
        obj = report("resume", "--project", query, code=1)
        assert obj == {"schema": 1, "error": message, "error_code": "no_unique_project"}, obj
        for args in (("resume",), ("resume", "--path"), ("resume", "--changes"), ("forget",)):
            proc = sp.run([binary, *args, "--project", query], cwd=home, env=env,
                          capture_output=True, timeout=15)
            assert proc.returncode == 1 and not proc.stdout, (args, query, proc)
            assert proc.stderr.decode() == f"j: {message}\n", (args, query, proc.stderr)
        row, = (c for c in report("departure", "--project", query, code=1)["checks"]
                if c["id"] == "project")
        assert row["status"] == "FAIL" and row["detail"] + "." == message[0].lower() + message[1:], row
    assert report("resume", "--project", "lab one/api")["session"] == refreshed
    assert report("resume", "--project", one)["session"] == refreshed
    assert db.read_bytes() == before
    (dashed / "base").write_text("base")
    sp.run(["git", "add", "base"], env=env, cwd=dashed, check=True, timeout=15)
    sp.run(["git", "commit", "-qm", "base"], env=env, cwd=dashed, check=True, timeout=15)
    dashed_saved = report("pause", "dashed-note", cwd=dashed)["session"]
    (dashed / "next").write_text("next")
    sp.run(["git", "add", "next"], env=env, cwd=dashed, check=True, timeout=15)
    sp.run(["git", "commit", "-qm", "next"], env=env, cwd=dashed, check=True, timeout=15)
    assert run("resume", "--project=-équipe=a", "--path") == os.fsencode(dashed) + b"\n"
    assert report("resume", "--project=-équipe=a")["session"] == dashed_saved
    changed = report("resume", "--project=-équipe=a", "--changes")
    assert changed["scope"] == "committed_paths"
    assert changed["changes"] == [{"status": "A", "path": "next"}]
    # The positional note has the same byte limit as standard input.
    for longest in ("x" * 1024, "é" * 512):
        assert report("pause", longest, cwd=one)["session"]["note"] == longest
    before = db.read_bytes()
    for args in (("é" * 512 + "x",), ("--", "x" * 1025)):
        run("pause", *args, cwd=one, code=64)
        assert db.read_bytes() == before
    before = db.read_bytes()
    for bad in (b"", b"\n", b"\r\n", b"bad\0note", b"x" * 1025, b"x" * 1025 + b"\r\n"):
        run("pause", "--stdin", data=bad, code=64, cwd=one)
        assert db.read_bytes() == before
    # Interactive stdin must never wait for a note. A read error must not save one.
    master, slave = pty.openpty()
    try:
        proc = sp.run([binary, "pause", "--stdin"], cwd=one, env=env, stdin=slave,
                      capture_output=True, timeout=5)
        assert proc.returncode == 64 and not proc.stdout
    finally:
        os.close(slave)
        os.close(master)
    with open(os.devnull, "wb") as write_only:
        proc = sp.run([binary, "pause", "--stdin", "--json"], cwd=one, env=env,
                      stdin=write_only, capture_output=True, timeout=5)
        assert proc.returncode == 2 and json.loads(proc.stdout)["error_code"] == "other"
    assert db.read_bytes() == before
    for raw in (b"--stdin", b"x" * 1024, b"line 1\nline 2", "é".encode() * 512):
        for ending in (b"", b"\n", b"\r\n"):
            obj = report("pause", "--stdin", cwd=one, data=raw + ending)
            assert obj["session"]["note"] == raw.decode()
    for literal in ("--stdin", "-h"):
        run("pause", "--", literal, cwd=one)
        assert report("resume")["session"]["note"] == literal
    assert report("pause", cwd=one)["session"]["note"] == ""
    # Plain output names a loss without repeating the note.
    cleared = b"Warning  Previous note cleared."
    dropped = b"Warning  Project limit reached."
    assert b"Warning" not in run("pause", "PRIVATE_FIRST", cwd=one)
    assert b"Warning" not in run("pause", "PRIVATE_SECOND", cwd=one)
    assert b"Warning" not in run("pause", "--keep-note", cwd=one)
    for args, data in ((("pause",), b""), (("pause", ""), b"")):
        run("pause", "PRIVATE_SECOND", cwd=one)
        result = run(*args, cwd=one, data=data)
        assert cleared in result and dropped not in result
        assert b"It cannot be recovered. Write it again." in result
        assert b"Use --keep-note on the next pause" in result
        assert b"PRIVATE" not in result
        assert b"Warning" not in run(*args, cwd=one, data=data)
        kept_empty = run("pause", "--keep-note", cwd=one)
        assert b"Warning  No note to keep for this path." in kept_empty
        assert b"PRIVATE" not in kept_empty
        assert report("resume", cwd=one)["session"]["note"] == ""
    # An entry whose note is empty gets a different warning from no entry.
    absent = b"Warning  No earlier note was found for this path."
    assert absent not in run("pause", "--keep-note", cwd=one)
    old, new = home / "PRIVATE_BEFORE", home / "renamed"
    sp.run(["git", "init", "-q", "-b", "main", old], env=env, check=True, timeout=15)
    run("pause", "PRIVATE_NOTE", cwd=old)
    old.rename(new)
    result = run("pause", "--keep-note", cwd=new)
    assert absent in result and b"j recent" in result and result.count(b"Warning") == 1
    assert b"PRIVATE" not in result
    assert absent not in run("pause", "--keep-note", cwd=new)
    kept = report("resume", "--project", old, code=1)
    assert kept["session"]["note"] == "PRIVATE_NOTE"
    # Follow the guide: save the note under the new path, then forget the old one.
    assert b"Warning" not in run("pause", "PRIVATE_NOTE", cwd=new)
    run("forget", "--project", old)
    assert b"PRIVATE_NOTE" in run("resume", "--project", new)
    run("forget", "--project", str(new) + "/")
    # JSON reports the same two losses as booleans that are always present.
    def losses(*args, **kwargs):
        raw = run("pause", *args, "--json", **kwargs)
        assert b"PRIVATE" not in raw
        obj = json.loads(raw)
        assert set(obj) == {"schema", "session", "note_cleared", "project_dropped", "operation",
                            "submodule_files", "submodule_no_commit", "changes_reason",
                            "directory_ignored"}
        assert type(obj["note_cleared"]) is type(obj["project_dropped"]) is bool
        return obj["note_cleared"], obj["project_dropped"]

    run("pause", "PRIVATE_NOTE", cwd=one)
    assert losses(cwd=one) == (True, False)
    assert losses(cwd=one) == (False, False)
    run("pause", "PRIVATE_NOTE", cwd=one)
    assert losses("replaced", cwd=one) == (False, False)
    assert losses("--keep-note", cwd=one) == (False, False)
    assert losses("--stdin", cwd=one, data=b"piped") == (False, False)
    run("forget", "--all")
    for args in ((), ("--keep-note",), ("first",)):
        assert losses(*args, cwd=one) == (False, False)
        run("forget", "--all")

    oldest = home / "PRIVATE_OLDEST"
    fill = [oldest, *(home / f"fill-{i}" for i in range(32))]
    for root in fill:
        sp.run(["git", "init", "-q", "-b", "main", root], env=env, check=True, timeout=15)
    for root in fill[:32]:
        assert b"Warning" not in run("pause", "PRIVATE_NOTE", cwd=root)
    assert b"Warning" not in run("pause", "--keep-note", cwd=oldest)
    assert b"Warning" not in run("pause", "PRIVATE_NOTE", cwd=fill[1])
    result = run("pause", cwd=fill[32])
    assert dropped in result and cleared not in result and b"PRIVATE" not in result
    assert len(report("recent")["sessions"]) == 32
    # Saving an existing project at the limit evicts nothing, even the oldest.
    last = Path(report("recent")["sessions"][-1]["root"])
    result = run("pause", cwd=last)
    assert dropped not in result and cleared in result
    for root in fill[:32]:
        run("pause", "PRIVATE_NOTE", cwd=root)
    assert losses(cwd=fill[32]) == (False, True)
    assert str(oldest) not in [s["root"] for s in report("recent")["sessions"]]
    assert losses(cwd=fill[1]) == (True, False)
    # The note of a dropped project is already gone when that project returns.
    returned = report("pause", cwd=oldest)
    assert (returned["note_cleared"], returned["project_dropped"]) == (False, True)
    run("forget", "--all")
    run("pause", "other", cwd=third)
    run("pause", "unrelated", cwd=two)
    run("pause", cwd=one)

    # Either spelling of an accent selects a session. The same bytes come first.
    forms = ("NFC", "NFD")
    for number, form in enumerate(forms):
        name = unicodedata.normalize(form, f"été {number}")
        root = home / "accents" / name
        root.mkdir(parents=True)  # Not by Git, which may compose names on macOS.
        sp.run(["git", "init", "-q", "-b", "main"], cwd=root, env=env, check=True, timeout=15)
        saved = report("pause", "accent-note", cwd=root)["session"]
        for typed in forms:
            query = unicodedata.normalize(typed, name)
            for selector in (query, "accents/" + query,
                             unicodedata.normalize(typed, saved["root"])):
                assert report("resume", "--project", selector)["session"] == saved
                path = run("resume", f"--project={selector}", "--path")
                assert path == os.fsencode(saved["root"]) + b"\n"
            checks = report("departure", "--project", query + "/", code=2)["checks"]
            assert not any(c["id"] == "project" for c in checks), checks
        run("resume", "--project", f"ete {number}", code=1)
        run("resume", "--project", unicodedata.normalize(form, f"Été {number}"), code=1)
        run("forget", "--project", unicodedata.normalize(forms[1 - number], name))
        assert saved["root"] not in [s["root"] for s in report("recent")["sessions"]]
    twins = [home / "twins" / unicodedata.normalize(form, "été") for form in forms]
    twins[0].mkdir(parents=True)
    try:
        twins[1].mkdir()
    except FileExistsError:
        print("skip: this filesystem holds one spelling only")
    else:
        for root in twins:
            sp.run(["git", "init", "-q", "-b", "main", root], env=env, check=True, timeout=15)
            run("pause", cwd=root)
        for root in twins:
            assert report("resume", "--project", root.name)["session"]["root"] == str(root)
        before = db.read_bytes()
        mixed = twins[0].name[0] + twins[1].name[2:]
        for args in (("resume", "--project", mixed), ("forget", "--project", mixed)):
            run(*args, code=1)
        assert db.read_bytes() == before
        for root in twins:
            run("forget", "--project", root.name)
            assert str(root) not in [s["root"] for s in report("recent")["sessions"]]

    two.rename(home / "moved")
    run("resume", "--project", "api", code=1)
    missing = report("resume", "--project", "lab two/api", code=1)
    assert missing["current"] is None and missing["session"]["note"] == "unrelated"

    # Saved line breaks stay indented, so note text cannot pose as a report label.
    for ending, first in ((b"\n", b"first"), (b"\r\n", b"first\\u000d")):
        raw = ending.join((b"first", b"Warning  forged \\u000a", b"", b"\tlast\x1b\xe2\x80\xae"))
        saved = report("pause", "--stdin", cwd=one, data=raw)["session"]["note"]
        assert saved == raw.decode()
        plain = run("resume", "--project", one)
        cr = b"\\u000d" if ending == b"\r\n" else b""
        expected = (b"\nNote     " + first + b"\n         Warning  forged \\u000a" + cr +
                    b"\n         " + cr + b"\n         \\u0009last\\u001b\\u202e\n")
        assert plain.endswith(expected), plain
        assert b"\nWarning" not in plain and b"\r" not in plain and b"\x1b" not in plain
    # Forget names the entry as the history stood before the removal.
    env["XDG_STATE_HOME"] = str(home / "names-state")
    folders = [home / name for name in ("team/api", "labs/api", "x/labs/api", "solo")]
    for root in folders:
        sp.run(["git", "init", "-q", "-b", "main", root], env=env, check=True, timeout=15)
        run("pause", cwd=root)
    # Newest first: solo, x/labs/api, labs/api and team/api.
    for selector, name in ((("3",), f"{home.name}/labs/api"), (("--project", "x/labs/api"), "labs/api"),
                           (("1",), "solo"), (("1",), "api")):
        assert run("forget", *selector) == (f"Saved context removed for {name}. "
                                            "Worktrees are unchanged.\n").encode()
    assert report("recent")["sessions"] == []
    # The whole path is the last resort: here the other path ends with all of it.
    nested = Path(str(home / "deep") + str(home / "labs/api"))
    sp.run(["git", "init", "-q", "-b", "main", nested], env=env, check=True, timeout=15)
    for root in (nested, home / "labs/api"):
        run("pause", cwd=root)
    assert run("forget", "1") == (f"Saved context removed for {home}/labs/api. "
                                  "Worktrees are unchanged.\n").encode()
    env["XDG_STATE_HOME"] = str(home / "state")
    dropped_project(fill[1:31])
    move_note_at_limit(fill[:31])
    print("ok moving a note at the project limit preserves all other notes")
    print("ok a pause at the limit names the project it drops")
    print("ok bounded note input, retained notes and exact saved-project selection")
