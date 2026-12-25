"""Change synthetic Git configuration, HEAD or branch after a real local advertisement."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

# Pass through every operation except the single advertisement. Alter the
# repository after Git has read the remote but before the receipt can finish its checks.
shim = """#!/bin/sh
for arg in "$@"; do
    if [ "$arg" = ls-remote ]; then
        printf '%s\\n' query >> "$COUNTER"
        "$REAL_GIT" "$@" || exit $?
        case "$DRIFT" in
            stable) exit 0 ;;
            commit) exec "$REAL_GIT" -c user.name=Sample -c user.email=a@example.invalid \\
                commit -q --allow-empty -m moved ;;
            switch) exec "$REAL_GIT" switch -q -c other ;;
            both) exec "$REAL_GIT" remote set-url origin "$OTHER" ;;
            push) exec "$REAL_GIT" config remote.origin.pushurl "$OTHER" ;;
            fetch) exec "$REAL_GIT" config remote.origin.url "$OTHER" ;;
            extra) exec "$REAL_GIT" config --add remote.origin.url "$OTHER" ;;
            rewrite) exec "$REAL_GIT" config "url.$OTHER.insteadOf" "$FIRST" ;;
            branch) exec "$REAL_GIT" config branch.main.remote elsewhere ;;
            pushes) exec "$REAL_GIT" config branch.main.pushRemote elsewhere ;;
            missing) exec "$REAL_GIT" remote remove origin ;;
        esac
        exit 1
    fi
done
exec "$REAL_GIT" "$@"
"""


def git(*args):
    p = sp.run([env["REAL_GIT"], *args], env=env, cwd=base,
               capture_output=True, timeout=10)
    assert p.returncode == 0, "fixture setup failed"
    return p.stdout.strip().decode()


def check(mode, plain=False):
    repo = base / "work"
    git("-C", repo, "remote", "add", "origin", first)
    if mode == "fetch":
        git("-C", repo, "config", "remote.origin.pushurl", first)
    counter.write_text("")
    args = [binary, "receipt", "--expect", head]
    if mode in ("branch", "pushes"):
        # The named branch supplies the remote even when HEAD is elsewhere.
        git("-C", repo, "switch", "-q", "--detach")
    if mode in ("switch", "branch", "pushes"):
        # An explicit ref stays the same, leaving only the branch or its remote to differ.
        args += ["--branch", "main"]
    if not plain:
        args.append("--json")
    proc = sp.run(args, cwd=repo, env=dict(env, DRIFT=mode),
                  capture_output=True, timeout=15)
    assert counter.read_text().splitlines() == ["query"], mode
    assert b"private-marker" not in proc.stdout + proc.stderr and not proc.stderr, mode
    expected = 0 if mode == "stable" else 2
    assert proc.returncode == expected, (mode, proc.returncode, expected)
    if plain:
        assert b"snapshot" in proc.stdout and b"UNKNOWN" in proc.stdout
    else:
        data = json.loads(proc.stdout)
        assert data["exit_code"] == expected and data["schema"] == 1
        checks = {c["id"]: c["status"] for c in data["checks"]}
        assert checks["remote_commit"] == checks["expected_commit"] == "PASS"
        assert checks.get("snapshot") == (None if mode == "stable" else "UNKNOWN")
        details = {c["id"]: c["detail"] for c in data["checks"]}
    if mode == "commit":
        assert checks["snapshot"] == "UNKNOWN"
        assert details["snapshot"] == "HEAD changed during inspection"
        assert git("-C", repo, "rev-parse", "HEAD") != head
        git("-C", repo, "reset", "-q", "--soft", head)
    if mode == "switch":
        assert details["snapshot"] == "branch or target changed during inspection"
        assert git("-C", repo, "symbolic-ref", "--short", "HEAD") == "other"
        assert git("-C", repo, "rev-parse", "HEAD") == head
        git("-C", repo, "switch", "-q", "main")
        git("-C", repo, "branch", "-q", "-D", "other")
    if mode in ("branch", "pushes"):
        assert details["snapshot"] == "branch or target changed during inspection"
        git("-C", repo, "config", "--remove-section", "branch.main")
        git("-C", repo, "switch", "-q", "main")
    if mode == "rewrite":
        assert git("-C", repo, "config", "remote.origin.url") == str(first)
        assert git("-C", repo, "remote", "get-url", "origin") == str(other)
        git("-C", repo, "config", "--unset", f"url.{other}.insteadOf")
    if mode != "missing":
        git("-C", repo, "remote", "remove", "origin")
    print("ok target", mode, "text" if plain else "json")


with tempfile.TemporaryDirectory(prefix="jalonne-drift-") as root:
    base = Path(root).resolve()
    first, other = (base / ("private-marker-" + n) for n in ("one", "two"))
    counter = base / "counter"
    helper = base / "git"
    helper.write_text(shim)
    helper.chmod(0o700)
    env = dict(PATH=str(base) + os.pathsep + os.environ["PATH"], HOME=str(base),
               REAL_GIT=shutil.which("git"), COUNTER=str(counter), OTHER=str(other), FIRST=str(first),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", LC_ALL="C")
    git("init", "-b", "main", "work")
    git("-C", "work", "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "baseline")
    git("clone", "--bare", "work", first)
    git("init", "--bare", "-b", "main", other)
    head = git("-C", "work", "rev-parse", "HEAD")
    for mode in ("stable", "both", "push", "fetch", "extra", "rewrite", "missing",
                 "commit", "switch", "branch", "pushes"):
        check(mode)
    check("both", plain=True)
