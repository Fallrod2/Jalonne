"""A shallow clone gets the same verdict from every offline command."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from fixture_files import same_advice

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout


def git(cwd, *args):
    return run(cwd, "git", "-c", "maintenance.auto=false", *args)


def departure(code=2):
    report = json.loads(run(clone, binary, "departure", "--json", code=code))
    return {c["id"]: (c["status"], c["detail"]) for c in report["checks"]}


def verdict(equal):
    """Sweep and dashboard must agree, whatever departure can add."""
    run(clone, binary, "pause")
    counts = {"ahead": 0, "behind": 0} if equal else None
    row, = json.loads(run(root, binary, "sweep", "--json", code=0 if equal else 2))["projects"]
    assert row["status"] == ("CLEAN" if equal else "UNKNOWN"), row
    assert row["cached_upstream"] == counts, row
    board = json.loads(run(clone, binary, "dashboard", "--json"))
    assert board["cached_upstream"] == counts, board
    checks = departure()
    assert checks["history"] == ("UNKNOWN", "history may be incomplete")
    lines = run(clone, binary, "departure", code=2).decode().splitlines()
    at, = [i for i, line in enumerate(lines) if line.split()[:2] == ["UNKNOWN", "history"]]
    assert lines[at + 1].strip() == "Run git fetch --unshallow to retrieve the full history", lines
    status, detail = checks["current_branch"]
    if equal:
        assert (status, detail) == ("PASS", "matches cached upstream")
    else:
        assert status == "WARNING" and detail.startswith("differs from cached upstream"), detail
    for claim in ("ahead", "behind", "diverged"):
        assert claim not in detail
    doctor = json.loads(run(clone, binary, "doctor", "--json", code=1))
    named, = [c for c in doctor["checks"] if c["id"] == "clone"]
    assert named["status"] == "WARNING" and "shallow" in named["detail"]
    assert named["detail"].endswith(", run git fetch --unshallow"), named
    return checks


for algorithm in ("sha1", "sha256"):
    with tempfile.TemporaryDirectory(prefix="jalonne-shallow-") as directory:
        root = Path(directory).resolve()
        env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
                   GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
                   GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
        seed, remote, clone = root / "seed", root / "remote", root / "clone"
        git(root, "init", "-b", "main", f"--object-format={algorithm}", seed)
        for message in ("one", "two"):
            git(seed, "commit", "--allow-empty", "-m", message)
        git(root, "clone", "--bare", seed, remote)
        git(seed, "remote", "add", "origin", remote)
        git(root, "clone", "--depth", "1", remote.as_uri(), clone)
        assert git(clone, "rev-parse", "--is-shallow-repository") == b"true\n"
        assert verdict(True)["other_branches"][0] == "PASS"

        # Ahead by one commit, on the current branch and then on another one.
        git(clone, "commit", "--allow-empty", "-m", "local")
        verdict(False)
        git(clone, "branch", "--track", "side", "origin/main")
        git(clone, "switch", "side")
        status, detail = verdict(True)["other_branches"]
        assert status == "WARNING" and detail.startswith("1 total, 1 differ with relation unknown")
        git(clone, "switch", "main")
        git(clone, "branch", "-D", "side")
        git(clone, "reset", "--hard", "origin/main")

        # Only behind, although Git calls the cut histories diverged.
        git(seed, "commit", "--allow-empty", "-m", "three")
        git(seed, "push", "origin", "main")
        git(clone, "fetch", "--depth", "1")
        track = git(clone, "for-each-ref", "--format=%(upstream:trackshort)", "refs/heads/main")
        assert track == b"<>\n"
        verdict(False)

        git(clone, "fetch", "--unshallow")
        checks = departure(1)
        assert checks["current_branch"] == ("WARNING", "behind cached upstream")
        assert "history" not in checks
        assert b"--unshallow" not in run(clone, binary, "departure", code=1)
        doctor = json.loads(run(clone, binary, "doctor", "--json"))
        assert "clone" not in {c["id"] for c in doctor["checks"]}
        print("ok shallow equal, ahead and behind clones agree across commands,", algorithm)

# These clones fetch over their own branches, so the advice must not name a plain fetch.
SAFE = "run git fetch --refmap= --unshallow REMOTE "
with tempfile.TemporaryDirectory(prefix="jalonne-shallow-") as directory:
    root = Path(directory).resolve()
    env.update(HOME=str(root))
    seed, remote = root / "seed", root / "remote"
    git(root, "init", "-b", "main", seed)
    for message in ("one", "two"):
        git(seed, "commit", "--allow-empty", "-m", message)
    git(root, "clone", "--bare", seed, remote)
    git(seed, "remote", "add", "origin", remote)
    for kind, target in (("--mirror", None), ("--bare", "+refs/heads/*:refs/heads/*"),
                         ("--bare", "+refs/heads/main:main")):
        name = f"{kind}{target}".replace("/", "").replace("*", "")
        bare, clone, side = (root / f"{part}{name}" for part in ("bare", "work", "side"))
        git(root, "clone", kind, "--depth", "1", remote.as_uri(), bare)
        if target:
            git(bare, "config", "remote.origin.fetch", target)
        git(bare, "worktree", "add", side, "main")
        git(side, "commit", "--allow-empty", "-m", "only here")
        git(side, "switch", "--detach")
        git(bare, "worktree", "add", "-b", "work", clone, "main~0")
        git(clone, "commit", "--allow-empty", "-m", "local")
        git(seed, "commit", "--allow-empty", "-m", "later")
        git(seed, "tag", "-f", "handin")
        git(seed, "push", "-f", "origin", "main", "handin")
        git(clone, "fetch", "--refmap=", "--depth", "1", "origin", "main")
        kept = git(clone, "rev-parse", "main")

        text = run(clone, binary, "departure", code=2).decode()
        assert SAFE[1:] + "BRANCH" in text, text
        assert "git fetch --unshallow" not in text, text
        checks = json.loads(run(clone, binary, "departure", "--json", code=2))["checks"]
        same_advice(text, checks)
        hint, = [c["hint"] for c in checks if c["id"] == "history"]
        assert "can overwrite local branches" in hint, hint
        doctor = json.loads(run(clone, binary, "doctor", "--json", code=1))
        detail, = [c["detail"] for c in doctor["checks"] if c["id"] == "clone"]
        assert SAFE + "BRANCH" in detail, detail
        for detached in (False, True):
            if detached:
                git(clone, "switch", "--detach")
            for option in (("--branch", "main"), ("--tag", "handin")):
                text = run(clone, binary, "receipt", "--remote", "origin", *option,
                           code=2).decode()
                assert "different" in text and SAFE + "NAME" in text, text
        git(clone, "fetch", "--refmap=", "--unshallow", "origin", "main")
        assert git(clone, "rev-parse", "--is-shallow-repository") == b"false\n"
        assert git(clone, "rev-parse", "main") == kept
        assert b"unshallow" not in run(clone, binary, "departure", code=2)
print("ok shallow clones that fetch over local branches get a step that keeps them")
