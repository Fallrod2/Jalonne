"""Every failed departure query stays UNKNOWN and never reads as safe to leave."""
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


def git(cwd, *args):
    proc = sp.run([real_git, "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  stdin=sp.DEVNULL, check=True, capture_output=True, timeout=15)
    return proc.stdout.decode().strip()


def departure(cwd, code, unknown, **overrides):
    """Require one exit code and the exact set of UNKNOWN checks."""
    proc = sp.run([binary, "departure", "--json"], cwd=cwd, env={**env, **overrides},
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    for marker in (b"private-", os.fsencode(root)):
        assert marker not in proc.stdout + proc.stderr
    assert not proc.stderr
    report = json.loads(proc.stdout)
    assert proc.returncode == report["exit_code"] == code, report
    checks = {item["id"]: item["status"] for item in report["checks"]}
    assert {key for key, state in checks.items() if state == "UNKNOWN"} == unknown, report


def trace_reports(cwd, **overrides):
    reports = {}
    for command in ("departure", "receipt", "doctor"):
        proc = sp.run([binary, command, "--json"], cwd=cwd, env={**env, **overrides},
                      stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert b"private-trace" not in proc.stdout + proc.stderr
        assert os.fsencode(root) not in proc.stdout + proc.stderr
        assert not proc.stderr
        report = json.loads(proc.stdout)
        assert proc.returncode == report["exit_code"], report
        reports[command] = report
    return reports


with tempfile.TemporaryDirectory(prefix="jalonne-departure-unknown-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    seed = root / "seed"
    remote = root / "private-remote.git"
    repo = root / "private-worktree"
    git(root, "init", "-b", "main", seed)
    git(seed, "commit", "--allow-empty", "-m", "private-base")
    git(seed, "commit", "--allow-empty", "-m", "private-next")
    git(root, "clone", "--bare", seed, remote)
    git(root, "clone", remote, repo)

    # Git disables an invalid trace2 target without changing the command's reply.
    clean = trace_reports(repo)
    assert all(report["exit_code"] == 0 for report in clean.values()), clean
    target = "~/private-trace.log"
    cases = []
    for setting, variable in (("eventTarget", "GIT_TRACE2_EVENT"),
                              ("normalTarget", "GIT_TRACE2")):
        file = root / setting
        sp.run([real_git, "config", "--global", f"trace2.{setting}", target],
               cwd=repo, env={**env, "GIT_CONFIG_GLOBAL": str(file)},
               stdin=sp.DEVNULL, check=True, capture_output=True, timeout=15)
        cases.extend([(variable, {"GIT_CONFIG_GLOBAL": str(file)}),
                      (variable, {variable: target})])
    for variable, overrides in cases:
        proc = sp.run([real_git, "status", "--short"], cwd=repo, env={**env, **overrides},
                      stdin=sp.DEVNULL, capture_output=True, timeout=15)
        assert proc.returncode == 0 and not proc.stdout
        assert f"warning: trace2: unknown value for '{variable}'".encode() in proc.stderr
        reports = trace_reports(repo, **overrides)
        assert reports == clean, (variable, reports)
    print("ok rejected trace2 targets leave departure, receipt and doctor unchanged")

    # The shim fails one query, with private bytes on both streams.
    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    failed = root / "query-failed"
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "from pathlib import Path\n"
        "import sys\n"
        "query = os.environ.get('FAIL_QUERY', '').split()\n"
        "if query and all(word in sys.argv for word in query):\n"
        f"    Path({str(failed)!r}).touch()\n"
        "    os.write(1, b'private-reply\\n')\n"
        "    os.write(2, b'private-error\\n')\n"
        "    raise SystemExit(128)\n"
        f"os.execv({real_git!r}, [{real_git!r}, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    env["PATH"] = str(wrapper_dir) + os.pathsep + env["PATH"]

    departure(repo, 0, set())
    counts = {"staged", "modified", "untracked"}
    # The index still shows conflicts when only the scan fails. The same call
    # gives the depth of history and the directory that lists tags and branches.
    for query, unknown in (("for-each-ref refs/heads", {"branches"}),
                           ("status", counts),
                           ("ls-files", counts | {"conflicts", "embedded_repos", "submodule_files"}),
                           ("rev-parse --is-shallow-repository",
                            {"history", "other_branches", "tags", "worktrees"}),
                           ("show-ref refs/stash", {"stash"}),
                           ("worktree list", {"worktrees"})):
        departure(repo, 2, unknown, FAIL_QUERY=query)
        assert failed.exists(), query
        failed.unlink()
        print("ok departure reports", *sorted(unknown), "UNKNOWN when Git fails")

    # Git can skip a branch it cannot read, warn and still exit 0. An empty list
    # would then make every branch look published.
    plain = wrapper.read_text()
    wrapper.write_text(plain.replace("os.execv(", (
        "if '--branches' in sys.argv:\n"
        f"    Path({str(failed)!r}).touch()\n"
        "    os.write(2, b'warning: ignoring broken ref refs/heads/private-work\\n')\n"
        "    raise SystemExit(0)\n"
        "os.execv(")))
    git(repo, "branch", "--no-track", "private-work")
    git(repo, "switch", "private-work")
    git(repo, "commit", "--allow-empty", "-m", "private-only")
    # The current branch without an upstream, beside main and its folder upstream.
    departure(repo, 2, {"current_branch", "other_branches"})
    assert failed.exists()
    failed.unlink()
    git(repo, "switch", "main")
    departure(repo, 2, {"other_branches"})
    assert failed.exists()
    failed.unlink()
    # This branch matches its upstream, so only the search for a hosted copy runs.
    git(repo, "branch", "-D", "private-work")
    git(repo, "branch", "--track", "private-same", "origin/main")
    departure(repo, 2, {"other_branches"})
    assert failed.exists()
    failed.unlink()
    wrapper.write_text(plain)
    departure(repo, 0, set())
    git(repo, "branch", "-D", "private-same")
    print("ok a warning during a branch comparison leaves it UNKNOWN")

    # Other trace2 warnings must remain incomplete evidence.
    wrapper.write_text(plain.replace("os.execv(", (
        "if 'status' in sys.argv:\n"
        "    os.write(2, b'warning: trace2: private-other warning\\n')\n"
        "os.execv(")))
    departure(repo, 2, counts)
    wrapper.write_text(plain)
    print("ok an unfamiliar trace2 warning leaves the scan UNKNOWN")

    # A list that loses its end would also make a branch look published. Only an
    # empty one says that a cached remote branch has every commit.
    wrapper.write_text(plain.replace("os.execv(", (
        "if '--branches' in sys.argv:\n"
        "    import subprocess\n"
        f"    reply = subprocess.run([{real_git!r}, *sys.argv[1:]], stdout=subprocess.PIPE)\n"
        f"    Path({str(failed)!r}).touch()\n"
        "    size = len(reply.stdout)\n"
        "    os.write(1, reply.stdout[:size - 1 if os.environ.get('CUT_LINE') else size // 2])\n"
        "    raise SystemExit(reply.returncode)\n"
        "os.execv(")))
    git(repo, "branch", "--no-track", "private-old", "HEAD~1")
    departure(repo, 0, set())
    assert failed.exists()
    git(repo, "branch", "-D", "private-old")
    for tracking in ("--no-track", "--track"):
        git(repo, "switch", "-c", "private-cut", tracking, "origin/main")
        git(repo, "commit", "--allow-empty", "-m", "private-only")
        for cut in ({}, {"CUT_LINE": "1"}):
            departure(repo, 2, {"current_branch", "other_branches"}, **cut)
        git(repo, "switch", "main")
        for cut in ({}, {"CUT_LINE": "1"}):
            departure(repo, 2, {"other_branches"}, **cut)
        git(repo, "branch", "-D", "private-cut")
    failed.unlink()
    wrapper.write_text(plain)
    departure(repo, 0, set())
    print("ok a commit list that is cut short leaves the branches UNKNOWN")

    shallow = root / "private-shallow"
    git(root, "clone", "--depth", "1", remote.as_uri(), shallow)
    assert git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    departure(shallow, 2, {"history"})
    print("ok departure reports history UNKNOWN in a shallow clone")
