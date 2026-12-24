"""Cross-project evidence remains local and does not reopen the discovery index."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
COUNT_MARKER = b"PRIVATE_COUNT_MARKER"
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    # Background maintenance must not outlive setup and change a later byte snapshot.
    argv = ["git", "-c", "maintenance.auto=false", *args[1:]] if args[0] == "git" else args
    proc = sp.run(argv, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (proc.returncode, proc.stderr, proc.stdout[:300])
    return proc.stdout


def sweep(code):
    raw = run(tmp, binary, "sweep", "--json", code=code)
    assert b"secret-note" not in raw and COUNT_MARKER not in raw
    report = json.loads(raw)
    assert report["exit_code"] == code and report["offline"]
    return report["projects"]


with tempfile.TemporaryDirectory(prefix="jarvis-sweep-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    assert sweep(0) == []
    # Without a commit at pause there is nothing to compare, only to record.
    unborn = tmp/"unborn"
    env["XDG_STATE_HOME"] = str(tmp/"unborn-state")
    run(tmp, "git", "init", "-q", "-b", "main", unborn)
    run(unborn, binary, "pause")
    run(unborn, "git", "commit", "-q", "--allow-empty", "-m", "first")
    resumed = run(unborn, binary, "resume")
    assert b"--keep-note" in resumed and b"--changes" not in resumed
    del env["XDG_STATE_HOME"]
    run(tmp, binary, "sweep", "--online", code=64)
    repo, peer, remote = tmp/"one", tmp/"two", tmp/"remote"
    run(tmp, "git", "init", "-b", "main", repo)
    run(repo, "git", "commit", "--allow-empty", "-m", "baseline")
    run(tmp, "git", "clone", "--bare", repo, remote)
    run(tmp, "git", "clone", remote, peer)
    run(peer, binary, "pause", "secret-note")
    remote.rename(tmp/"disconnected")
    assert sweep(0)[0]["status"] == "CLEAN"
    for args in (("sweep",), ("resume",)):
        assert b"--keep-note" not in run(tmp, binary, *args)
    run(peer, "git", "commit", "--allow-empty", "-m", "local")
    (peer / "local file").touch()
    row = sweep(1)[0]
    assert row["changed"] and row["current"]["untracked"] == 1
    assert row["cached_upstream"] == {"ahead": 1, "behind": 0}
    plain = run(tmp, binary, "sweep", code=1)
    assert b"secret-note" not in plain
    assert b"j resume N --changes" in plain and b"j pause --keep-note" in plain
    resumed = run(tmp, binary, "resume", "1")
    assert b"Inspect  j resume 1 --changes\n" in resumed
    assert b"Record   j pause --keep-note from that checkout" in resumed
    assert b"j resume 1 --changes" not in run(tmp, binary, "resume", "--json")

    # Cached counts require the complete bounded Git record: <uint>\t<uint>\n.
    real_git = shutil.which("git", path=env["PATH"])
    assert real_git
    shim_dir = tmp / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "import sys\n"
        "if 'rev-list' in sys.argv and '--count' in sys.argv:\n"
        "    replies = {\n"
        "        'exact': b'0\\t0\\n',\n"
        "        'no_lf': b'0\\t0',\n"
        "        'suffix': b'0\\t0PRIVATE_COUNT_MARKER\\n',\n"
        "        'nul': b'0\\t0\\0PRIVATE_COUNT_MARKER\\n',\n"
        "        'separator': b'0 0\\n',\n"
        "        'overflow': b'999999999999999999999999\\t0\\n',\n"
        "    }\n"
        "    os.write(1, replies[os.environ['COUNT_VARIANT']])\n"
        "    raise SystemExit(0)\n"
        "real = os.environ['REAL_GIT']\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    shim.chmod(0o700)
    env["REAL_GIT"] = real_git
    original_path = env["PATH"]
    env["PATH"] = str(shim_dir) + os.pathsep + original_path

    def fixture_files():
        return {p.relative_to(tmp): p.read_bytes() for p in tmp.rglob("*") if p.is_file()}

    env["COUNT_VARIANT"] = "exact"
    assert sweep(1)[0]["cached_upstream"] == {"ahead": 0, "behind": 0}
    before_malformed = fixture_files()
    for variant in ("no_lf", "suffix", "nul", "separator", "overflow"):
        env["COUNT_VARIANT"] = variant
        assert sweep(2)[0]["cached_upstream"] is None
        assert fixture_files() == before_malformed
    env.pop("COUNT_VARIANT")
    env.pop("REAL_GIT")
    env["PATH"] = original_path

    run(repo, binary, "pause")
    both = sweep(2)
    assert both[0]["status"] == "UNKNOWN" and both[1]["number"] == 2
    assert both[1]["status"] == "REVIEW" and both[1]["saved"] == row["saved"]
    run(repo, "git", "branch", "local")
    run(repo, "git", "branch", "--set-upstream-to=local")
    assert sweep(2)[0]["cached_upstream"] is None
    repo.rename(tmp / "moved")
    repo.symlink_to(peer)
    assert sweep(2)[0]["current"] is None
    print("ok sweep clean, offline edits, unknown upstream, replaced root and note privacy")
