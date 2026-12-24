"""Trusted links above the state directory are followed; all others are refused."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
owners_binary = Path(sys.argv[2]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")
ME = os.geteuid()
THIRD = ME + 1


def run(*args, code=0, cwd=None, program=None):
    pairs = ",".join(f"{path.lstat().st_ino}:{uid}" for path, uid in owners.items())
    proc = sp.run((program or owners_binary, *args), cwd=cwd or repo,
                  env=dict(env, TEST_OWNERS=pairs), stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc.stdout


def notes():
    sessions = json.loads(run("recent", "--json"))["sessions"]
    assert len(sessions) == 1
    return json.loads(run("resume", "--json"))["session"]["note"]


def doctor_state(code=0):
    checks = json.loads(run("doctor", "--json", code=code, cwd=root))["checks"]
    return next(row["status"] for row in checks if row["id"] == "state")


def refused():
    before = tree()
    for command in (("pause", "refused"), ("recent",), ("scan", str(repo))):
        run(*command, code=2)
    assert tree() == before


def tree():
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")
                  if ".git" not in p.parts)


def link(path, target, owner=None):
    path.symlink_to(target)
    if owner is not None:
        owners[path] = owner
    return path


with tempfile.TemporaryDirectory(prefix="jalonne-state-links-") as directory:
    root = Path(directory).resolve()
    repo = root / "repo"
    real = root / "real"
    # Stands for a directory such as / that only root can change.
    system = root / "system"
    home = real / "me"
    for path in (root / "repo", home, system):
        path.mkdir(parents=True)
    system.chmod(0o755)
    owners = {system: 0}
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    sp.run(("git", "init", "-b", "main", repo), env=env, check=True, capture_output=True)
    state = home / ".local" / "state" / "jarvis"

    # A HOME reached through the user's own or a root link saves at the physical
    # path. Reading uses the same rule.
    for number, owner in enumerate((None, 0)):
        alias = link(system / f"home-{number}", real, owner)
        env["HOME"] = str(alias / "me")
        run("pause", f"note-{number}")
        assert notes() == f"note-{number}" and (state / "sessions.v1").is_file()
        if ME:
            owners[system] = ME
            refused()
            owners[system] = 0
    link(system / "nested", "data")  # relative, then a second link
    (system / "data").mkdir()
    link(system / "data" / "home", home)
    (system / "data").chmod(0o755)
    owners[system / "data"] = 0
    env["HOME"] = str(system / "nested" / "home")
    run("pause", "chain")
    assert notes() == "chain"

    # Doctor agrees before the first save, when the link itself is the closest
    # existing component, and still inspects the directory it leads to.
    fresh = real / "fresh"
    fresh.mkdir()
    alias = link(system / "fresh", fresh)
    env["HOME"] = str(alias)
    assert doctor_state() == "SKIPPED"
    if ME:  # root ignores directory modes
        fresh.chmod(0o500)
        assert doctor_state(1) == "FAIL"
        fresh.chmod(0o700)
    owners[alias] = THIRD
    assert doctor_state(1) == "FAIL"
    del owners[alias]
    run("pause", "first")
    assert notes() == "first" and doctor_state() == "PASS"

    # XDG_STATE_HOME follows the same rule, and missing parts after a link in
    # the configured path are still created.
    env["XDG_STATE_HOME"] = str(link(system / "state", real) / "new" / "state")
    run("pause", "xdg")
    assert notes() == "xdg" and (real / "new" / "state" / "jarvis").is_dir()
    alias = link(system / "trusted", real)
    env["XDG_STATE_HOME"] = str(alias / "me" / ".local" / "state")
    run("pause", "trusted")

    # A followed system link gives no trust to a link in the user's own home.
    if ME:
        link(home / "mine", real)
        env["XDG_STATE_HOME"] = str(alias / "me" / "mine" / "new" / "state")
        refused()
        assert doctor_state(1) == "FAIL"
        env["XDG_STATE_HOME"] = str(alias / "me" / ".local" / "state")

    # Untrusted link owner, holder owner or holder mode.
    owners[alias] = THIRD
    refused()
    del owners[alias]
    owners[system] = THIRD
    refused()
    owners[system] = 0
    for mode in (0o775, 0o757, 0o1777):
        system.chmod(mode)
        refused()
    system.chmod(0o755)
    assert notes() == "trusted"

    # The Jalonne directory and its files never follow links.
    holder = system / "holder"
    holder.mkdir(mode=0o755)
    owners[holder] = 0
    link(holder / "jarvis", state)
    env["XDG_STATE_HOME"] = str(holder)
    refused()
    db = state / "sessions.v1"
    saved = db.rename(state / "moved")
    link(db, saved)
    env["XDG_STATE_HOME"] = str(state.parent)
    run("recent", code=2)
    db.unlink()
    saved.rename(db)

    # A link into the worktree is judged by where it leads.
    env["XDG_STATE_HOME"] = str(link(system / "inside", repo) / "private")
    run("pause", code=2)
    assert not (repo / "private").exists()
    env["XDG_STATE_HOME"] = str(link(system / "worktree", repo))
    run("pause", code=2)
    assert not (repo / "jarvis").exists()

    # A dangling link is an error, not an empty history, and creates nothing.
    env["XDG_STATE_HOME"] = str(link(system / "dangling", root / "absent" / "state"))
    refused()
    env["XDG_STATE_HOME"] = str(link(system / "partial", real / "absent"))
    refused()

    # Also when a further link comes before the missing part of the target.
    link(system / "data" / "more", real)
    env["XDG_STATE_HOME"] = str(link(system / "deep", "data/more/absent") / "state")
    refused()

    # Eight links are followed, not nine.
    link(system / "hop-1", real)
    for hop in range(2, 10):
        link(system / f"hop-{hop}", f"hop-{hop - 1}")
    env["XDG_STATE_HOME"] = str(system / "hop-8" / "hops")
    run("pause", "hops")
    env["XDG_STATE_HOME"] = str(system / "hop-9" / "hops")
    refused()

    # Parent traversal in a target and link loops are refused.
    env["XDG_STATE_HOME"] = str(link(system / "traversal", "../real"))
    refused()
    env["XDG_STATE_HOME"] = str(link(system / "loop", "loop") / "state")
    refused()

    # The joined path is too long, although the link and the setting both fit.
    # macOS limits a link target to 1,023 bytes.
    env["XDG_STATE_HOME"] = str(link(system / "long", "x/" * 500)) + "/y" * 1700
    assert len(env["XDG_STATE_HOME"]) < 4000
    run("recent", code=2)

    # Without the test owners, a link in the user's own directory stays refused.
    if ME:
        owners.clear()
        env["XDG_STATE_HOME"] = str(link(root / "mine", real))
        run("pause", code=2, program=binary)
        run("recent", code=2, program=binary)
    print("ok only trusted links above the state directory are followed")
