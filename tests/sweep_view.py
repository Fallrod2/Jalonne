"""The interactive sweep names every cause that the plain row of the project gives.

The words come from the tables in src/sweep.c and src/snapshot.c, so a cause that the
command prints without them fails here, and so does one that the view leaves out."""
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

from pty_checks import browse

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

SOURCE = Path(__file__).resolve().parent.parent / "src"
SIZES = ((14, 38), (24, 80), (40, 140))
MORE = re.compile(r"\+\d+ more")
RESCAN = "Press r to sweep again"
DEPARTURE = "j departure"
# Evidence with a line of its own in the panel, in its longest and shorter words.
FIXED = {
    "revision changed": ("->", "branch changed", "saved in no branch", "saved commit"),
    "saved commit in no branch or tag": ("saved in no branch or tag",),
    "saved commit not in this checkout": ("saved commit not here",),
    "saved commit unknown": ("saved commit unknown",),
    "upstream is a local path": ("local",),
    "upstream is this same repository": ("same repo",),
    "upstream address unknown": ("address unknown", "address?"),
    "upstream has several push addresses": ("several push", "2+ pushes"),
}
# Moves HEAD after the counts, or fails one query of one project.
WRAPPER = """#!/bin/sh
case "$PWD " in
*"/$FAIL_IN "*) case " $* " in *" $FAIL_ON "*) exit 77 ;; esac ;;
*"/$MOVE_IN "*)
    case " $* " in *" rev-list "*)
        "$REAL_GIT" "$@" || exit
        exec "$REAL_GIT" switch -q --detach ;;
    esac ;;
esac
exec "$REAL_GIT" "$@"
"""


def tables():
    """Map each plain text to its short words, from the initializers in the source."""
    header = (SOURCE / "snapshot.h").read_text()
    macros = dict(re.findall(r'^#define (\w+) ("[^"]*")$', header, re.M))
    sweep = re.sub(r"\b[A-Z_]{8,}\b", lambda m: macros.get(m[0], m[0]),
                   (SOURCE / "sweep.c").read_text())
    causes = re.findall(r'\{\{CODE_\w+,\s*("[^"]*"|NULL)\},\s*("[^"]*"|NULL),\s*("[^"]*"|\w+)\}',
                        sweep)
    alerts = re.findall(r'\{"([^"]+)", "",\s*"([^"]+)", "([^"]+)", (?:true|false)\}', sweep)
    scans = re.findall(r'\{\{CODE_\w+,\s*"([^"]*)"\},\s*"([^"]*)",',
                       (SOURCE / "snapshot.c").read_text())
    # A cause written in another way would escape the checks below.
    assert causes and len(causes) == sweep.count("{{CODE_"), causes
    assert alerts and len(alerts) == sweep.count("= {\""), alerts
    assert scans, "no scan causes"
    words = {}
    for text, brief, following in causes:
        assert (text == "NULL") == (brief == "NULL"), (text, "has no short words")
        assert len(brief) <= 19 + 2 and len(following) <= 25 + 2, (brief, following)
        if text != "NULL":
            words[text[1:-1]] = (brief[1:-1],)
    for text, brief, word in alerts:
        assert len(brief) <= 20 and len(word) <= 9, (brief, word)
        words[text] = brief, word
    words.update((text, (brief,)) for text, brief in scans)
    return words


def accepted(phrase):
    """The words that name one phrase of a plain row. An unknown phrase is an error."""
    if phrase in FIXED:
        return FIXED[phrase]
    found = re.fullmatch(r"(\d+) staged, (\d+) modified, (\d+) new", phrase)
    if found:
        return ("{} staged   {} modified   {} new".format(*found.groups()),
                "S{}  M{}  ?{}".format(*found.groups()), "conflict")
    found = re.fullmatch(r"(\d+) ahead, (\d+) behind", phrase)
    if found:
        return ("{} ahead   {} behind".format(*found.groups()), "+{} -{}".format(*found.groups()))
    found = re.fullmatch(r"unfinished (.+)", phrase)
    if found:
        return phrase, found[1]
    if phrase == "upstream unknown":
        return (phrase,)
    found = re.fullmatch(r"(?:upstream|changes) unknown \((.+)\)", phrase)
    text = found[1] if found else phrase
    assert text in WORDS, (phrase, "is printed by j sweep but has no words for the view")
    return text, *WORDS[text]


def run(cwd, *args, code=0, **extra):
    proc = sp.run(list(map(str, args)), cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=60)
    assert code is None or proc.returncode == code, (args, code, proc)
    return proc.stdout.decode()


def git(cwd, *args, code=0):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args, code=code).strip()


def compare(**extra):
    """Check every row at each size. Return {(name, columns): (observation, panel)}."""
    shown = {}
    plain = [re.fullmatch(r"(CLEAN|REVIEW|UNKNOWN) +j resume (\d+) +(\S+)   (.*)", line)
             for line in run(home, binary, "sweep", code=None, **extra).splitlines()]
    plain = [found.groups() for found in plain if found]
    for rows, columns in SIZES:
        frames = browse([binary, "-i"], home, {**env, **extra}, rows, columns,
                        [b"s"] + [b"j"] * (len(plain) - 1))[1:]
        assert len(plain) == len(frames)
        for (status, number, name, text), (lines, _) in zip(plain, frames):
            where = name, columns, text, lines
            selected, = (line for line in lines if line.startswith("  >"))
            assert selected[3:].split()[0] == number and f"  {status}" in selected, where
            top = next(i for i, line in enumerate(lines) if line.startswith("  WORKTREE"))
            fields = [re.fullmatch(r"  (IN REPO|\S+) +(.*)", line).groups()
                      for line in lines[top:top + 4]]
            panel = dict(fields)
            assert [key for key, _ in fields[:2]] == ["WORKTREE", "CACHED"], where
            assert not any(value.endswith("~") for value in panel.values()), where
            following = panel.get("IN REPO", panel.get("NEXT"))
            assert following and ("NEXT" in panel) == (
                following in (RESCAN, f"j resume {number}")), where
            evidence = " ".join(value for _, value in fields[:3]).lower()
            counted = MORE.search(panel["WORKTREE"])
            assert not counted or "j departure" in following, where
            phrases = [part for whole in text.split("   ")
                       for part in re.split(r"(?<=conflict), |(?<=conflicts), ", whole)]
            for phrase in phrases:
                if re.fullmatch(r"\d+ conflicts?", phrase):
                    assert phrase in evidence, where
                    continue
                words = accepted(phrase)
                assert counted or any(word.lower() in evidence for word in words), (phrase, where)
            shown[name, columns] = selected, panel
    if os.environ.get("SHOW"):
        for (name, columns), (line, panel) in shown.items():
            print(columns, line, *panel.items(), sep="\n    ")
    return shown


def expect(shown, name, line, narrow, wide, following):
    for columns, words in ((38, narrow), (80, wide), (140, wide)):
        selected, panel = shown[name, columns]
        assert panel[line] == words, (name, columns, panel)
        # Newer Git versions can lose more evidence with the store, which adds departure.
        assert panel.get("IN REPO", panel.get("NEXT")) in (
            following, f"{following}, j departure"), (name, columns, panel)


def project(name, *options):
    root = home / name
    git(home, "clone", "-q", *options, remote, root)
    return root


def submodule(root, url="https://example.invalid/mod"):
    """Record a commit of a submodule that its cached remote branch does not have."""
    mod = root / "mod"
    git(home, "clone", "-q", remote, mod)
    (root / ".gitmodules").write_text(f'[submodule "mod"]\n\tpath = mod\n\turl = {url}\n')
    git(mod, "commit", "-q", "--allow-empty", "-m", "only here")
    git(root, "add", ".gitmodules", "mod")
    git(root, "commit", "-q", "-m", "record")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return mod


def pause(root):
    run(root, binary, "pause", "note")


WORDS = tables()

with tempfile.TemporaryDirectory(prefix="jalonne-sweep-view-") as directory:
    home = Path(directory).resolve()
    real_git = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C.UTF-8", TERM="xterm-256color",
               NO_COLOR="1", REAL_GIT=real_git, GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
               GIT_CEILING_DIRECTORIES=str(home),
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed, remote = home / "seed", home / "remote"
    git(home, "init", "-q", "-b", "main", seed)
    (seed / "file").write_text("one\n")
    git(seed, "add", "file")
    for message in ("base", "next"):
        git(seed, "commit", "-q", "--allow-empty", "-m", message)
    git(home, "clone", "-q", "--bare", seed, remote)

    # Why there is no snapshot at all.
    roots = [project(name) for name in ("intact", "broken", "absent", "config")]
    git(roots[1], "commit", "-q", "--allow-empty", "-m", "lost")
    for root in roots:
        pause(root)
    tip = git(roots[1], "rev-parse", "HEAD")
    (roots[1] / ".git" / "objects" / tip[:2] / tip[2:]).unlink()
    roots[2].rename(home / "elsewhere")
    (roots[3] / ".git" / "config").write_text("[broken\n")
    shown = compare()
    expect(shown, "broken", "WORKTREE", "Commit unreadable", "Commit unreadable", "git fsck")
    expect(shown, "absent", "WORKTREE", "Path unavailable", "Path unavailable", "j resume 2")
    expect(shown, "config", "WORKTREE", "Git query failed", "Git query failed", "j doctor")
    empty = home / "empty"
    empty.mkdir()
    shown = compare(PATH=str(empty))
    for name in ("intact", "broken", "config"):
        expect(shown, name, "WORKTREE", "Git 2.45+ required", "Git 2.45+ required", "j doctor")
    tools = home / "bin"
    tools.mkdir()
    (tools / "git").write_text(WRAPPER)
    (tools / "git").chmod(0o700)
    wrapped = f"{tools}{os.pathsep}{env['PATH']}"
    shown = compare(PATH=wrapped, FAIL_IN="intact", FAIL_ON="rev-list")
    expect(shown, "intact", "CACHED", "Unknown, Git query failed",
           "Upstream unknown (Git query failed)", RESCAN)
    # Each sweep must see the move, so return to the branch every time.
    for rows, columns in SIZES:
        git(roots[0], "switch", "-q", "main")
        lines = browse([binary, "-i"], home, {**env, "PATH": wrapped, "MOVE_IN": "intact"},
                       rows, columns, [b"s", b"j", b"j", b"j"])[-1][0]
        assert any("NEXT" in line and RESCAN in line for line in lines), lines
        assert any("CACHED" in line and "HEAD changed" in line for line in lines), lines
    git(roots[0], "switch", "-q", "main")
    run(home, binary, "forget", "--all")
    print("ok the view names why a worktree has no snapshot")

    # Why the upstream is unknown.
    root = project("detached")
    git(root, "switch", "-q", "--detach")
    git(root, "commit", "-q", "--allow-empty", "-m", "loose")
    git(project("nobranch"), "switch", "-q", "-c", "topic", "--no-track")
    git(project("gone"), "update-ref", "-d", "refs/remotes/origin/main")
    git(home, "init", "-q", "-b", "main", home / "unborn")
    root = home / "shallow"
    git(home, "clone", "-q", "--depth", "1", remote.as_uri(), root)
    git(root, "commit", "-q", "--allow-empty", "-m", "ahead")
    for name, setting in (("leftout", "+refs/heads/main:refs/remotes/origin/main"),
                          ("excluded", "^refs/heads/topic"), ("norefspec", None)):
        root = project(name)
        git(root, "switch", "-q", "-c", "topic", "--no-track")
        git(root, "config", "branch.topic.remote", "origin")
        git(root, "config", "branch.topic.merge", "refs/heads/topic")
        if setting:
            git(root, "config", *(["--add"] if setting[0] == "^" else []),
                "remote.origin.fetch", setting)
        else:
            git(root, "config", "--unset-all", "remote.origin.fetch")
    for name in ("detached", "nobranch", "gone", "unborn", "shallow", "leftout",
                 "excluded", "norefspec"):
        pause(home / name)
    root = project("store")
    pause(root)
    (root / ".git" / "objects" / "info" / "alternates").write_text(f"{home}/nowhere\n")
    shown = compare()
    for name, narrow, wide, following in (
            ("detached", "Unknown, detached HEAD", "detached HEAD", DEPARTURE),
            ("nobranch", "No cached upstream", "no cached remote upstream", DEPARTURE),
            ("gone", "No cached upstream", "no cached remote upstream", DEPARTURE),
            ("unborn", "Unknown, no local commit", "no local commit", DEPARTURE),
            ("shallow", "Unknown, shallow history", "shallow history", "j doctor"),
            ("leftout", "Upstream left out", "upstream left out by the fetch settings",
             DEPARTURE),
            ("excluded", "Upstream excluded", "upstream left out by a negative fetch refspec",
             DEPARTURE),
            ("norefspec", "No fetch settings", "remote without fetch settings", DEPARTURE),
            ("store", "Store unavailable", "alternate store unavailable", "j doctor")):
        expect(shown, name, "CACHED", narrow, f"Upstream unknown ({wide})", following)
    assert "Store unavailable" in shown["store", 80][0], shown["store", 80]
    run(home, binary, "forget", "--all")
    print("ok the view names why the upstream is unknown")

    # Alerts beside edits, operations and a missing upstream.
    submodule(project("uncached"))
    root = project("localurl")
    (root / ".gitmodules").write_text('[submodule "mod"]\n\tpath = mod\n\turl = /srv/mod\n')
    git(root, "update-index", "--add", "--cacheinfo",
        f"160000,{git(root, 'rev-parse', 'HEAD')},mod")
    git(root, "add", ".gitmodules")
    git(root, "commit", "-q", "-m", "record")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    (root / "mod").mkdir()
    root = project("edited")
    submodule(root)
    (root / "file").write_text("two\n")
    root = project("unpushed")
    submodule(root)
    git(root, "switch", "-q", "-c", "topic", "--no-track")
    mod = submodule(project("compared"))
    git(mod, "update-ref", "-d", "refs/remotes/origin/main")
    git(mod, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    root = project("held")
    git(root, "update-ref", "MERGE_AUTOSTASH", "HEAD")
    (root / "file").write_text("two\n")
    root = project("several")
    submodule(root, "/srv/mod")
    git(root, "update-ref", "MERGE_AUTOSTASH", "HEAD")
    root = project("everything")
    submodule(root, "/srv/mod")
    git(root, "update-ref", "MERGE_AUTOSTASH", "HEAD")
    (root / "file").write_text("two\n")
    root = project("conflict")
    submodule(root)
    git(root, "switch", "-q", "-c", "other")
    (root / "file").write_text("two\n")
    git(root, "commit", "-qam", "two")
    git(root, "switch", "-q", "main")
    (root / "file").write_text("three\n")
    git(root, "commit", "-qam", "three")
    git(root, "merge", "other", code=1)
    root = project("merging")
    git(root, "switch", "-q", "-c", "other")
    (root / "file").write_text("two\n")
    git(root, "commit", "-qam", "two")
    git(root, "switch", "-q", "main")
    (root / "file").write_text("three\n")
    git(root, "commit", "-qam", "three")
    git(root, "merge", "other", code=1)
    root = project("filtered")
    submodule(root)
    git(root, "update-index", "--assume-unchanged", "file")
    root = project("unusable")
    submodule(root, "/srv/mod")
    (root / "mod" / ".git").rename(home / "mod-git")
    for name in ("uncached", "localurl", "edited", "unpushed", "compared", "held", "several",
                 "everything", "conflict", "merging", "filtered", "unusable"):
        pause(home / name)
    shown = compare()
    expect(shown, "uncached", "WORKTREE", "submodule not cached",
           "submodule commit on no cached remote branch", DEPARTURE)
    expect(shown, "localurl", "WORKTREE", "local submodule",
           "submodule url only works here", DEPARTURE)
    expect(shown, "compared", "WORKTREE", "submodule no remote",
           "submodule without a cached remote branch", DEPARTURE)
    for name, word in (("edited", "submodule"), ("held", "autostash")):
        for columns in (38, 80):
            panel = shown[name, columns][1]
            assert word in panel["WORKTREE"] and "1" in panel["WORKTREE"], panel
            assert panel["IN REPO"] == DEPARTURE, panel
    for columns in (38, 80, 140):
        panel = shown["unpushed", columns][1]
        assert "submodule" in panel["WORKTREE"] and "cached" in panel["CACHED"], panel
    assert MORE.search(shown["everything", 38][1]["WORKTREE"]), shown["everything", 38]
    assert "conflict" in shown["conflict", 38][1]["WORKTREE"], shown["conflict", 38]
    assert shown["merging", 38][1]["WORKTREE"] == "1 conflict  merge", shown["merging", 38]
    assert shown["merging", 38][1]["IN REPO"] == "git status", shown["merging", 38]
    assert "Submodule unusable" in shown["unusable", 80][0], shown["unusable", 80]
    run(home, binary, "forget", "--all")
    print("ok the panel names or counts every alert beside other evidence")

    # Notes on the address of the upstream.
    second = "https://example.invalid/second"
    for name, url, pushes in (("one", None, ()), ("two", None, (remote, second)),
                              ("server", "https://example.invalid/first",
                               ("https://example.invalid/first", second)),
                              ("own", ".", ()), ("both", ".", (".", second))):
        root = project(name)
        if url:
            git(root, "remote", "set-url", "origin", url)
        for address in pushes:
            git(root, "remote", "set-url", "--add", "--push", "origin", address)
        pause(root)
    shown = compare()
    expect(shown, "one", "CACHED", "0 ahead   0 behind  local",
           "0 ahead   0 behind   local path", DEPARTURE)
    expect(shown, "two", "CACHED", "+0 -0 local 2+ pushes",
           "0 ahead   0 behind   local path   several push addresses", DEPARTURE)
    expect(shown, "server", "CACHED", "+0 -0  several pushes",
           "0 ahead   0 behind   several push addresses", DEPARTURE)
    expect(shown, "own", "CACHED", "+0 -0  same repo",
           "0 ahead   0 behind   same repository", "git remote -v")
    expect(shown, "both", "CACHED", "+0 -0 same repo 2+ pushes",
           "0 ahead   0 behind   same repository   several push addresses", "git remote -v")
    for name in ("one", "two", "server"):
        assert "CLEAN" in shown[name, 38][0], shown[name, 38]
    for name in ("one", "both"):
        shown = compare(PATH=wrapped, FAIL_IN=name, FAIL_ON="remote")
        assert "UNKNOWN" in shown[name, 38][0], shown[name, 38]
        expect(shown, name, "CACHED", "+0 -0  address unknown",
               "0 ahead   0 behind   address unknown", DEPARTURE)
    print("ok the view keeps the notes on the upstream address")
