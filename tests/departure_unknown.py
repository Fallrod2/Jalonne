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
    """Require one exit code and the exact set of UNKNOWN checks. Return every row."""
    proc = sp.run([binary, "departure", "--json"], cwd=cwd, env={**env, **overrides},
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    for marker in (b"private-", os.fsencode(root)):
        assert marker not in proc.stdout + proc.stderr
    assert not proc.stderr
    report = json.loads(proc.stdout)
    assert proc.returncode == report["exit_code"] == code, report
    checks = {item["id"]: item["status"] for item in report["checks"]}
    assert {key for key, state in checks.items() if state == "UNKNOWN"} == unknown, report
    return {item["id"]: (item["status"], item["detail"]) for item in report["checks"]}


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

    # Lines of a tag list that do not start with a type and an object ID.
    plain = wrapper.read_text()
    git(repo, "tag", "private-tag")
    for bad in ("", "f" * 39, "f" * 65, "f" * 300, "g" * 40):
        wrapper.write_text(plain.replace("os.execv(", (
            "if 'for-each-ref' in sys.argv and 'refs/tags' in sys.argv:\n"
            f"    Path({str(failed)!r}).touch()\n"
            f"    print('commit {bad} private-tag\\n' * 20, end='')\n"
            "    raise SystemExit(0)\n"
            "os.execv(")))
        departure(repo, 2, {"tags"})
        assert failed.exists(), bad
        failed.unlink()
    wrapper.write_text(plain)
    git(repo, "tag", "-d", "private-tag")
    print("ok departure reports tags UNKNOWN when their IDs are malformed")

    # Git can skip a branch it cannot read, warn and still exit 0. An empty list
    # would then make every branch look published.
    plain = wrapper.read_text()
    wrapper.write_text(plain.replace("os.execv(", (
        "if '--stdin' in sys.argv:\n"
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
        "if '--stdin' in sys.argv:\n"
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

    # Only the tips matter, so the number of unpublished commits has no limit. 30,000 IDs
    # take more than the 1 MiB that Jalonne keeps of a whole reply.
    long = root / "private-long"
    git(root, "clone", remote, long)
    git(long, "branch", "--no-track", "private-published")
    parent, reports = git(long, "rev-parse", "HEAD"), []
    for first, last in ((0, 20000), (20000, 30000)):
        stream = "".join("commit refs/heads/main\ncommitter F <f@example.invalid> "
                         f"{1800000000 + i} +0000\ndata 0\n"
                         + (f"from {parent}\n" if i == first else "") + "\n"
                         for i in range(first, last))
        sp.run([real_git, "fast-import", "--quiet"], cwd=long, env=env, check=True, timeout=60,
               input=stream.encode(), capture_output=True)
        parent = git(long, "rev-parse", "HEAD")
        reports.append(departure(long, 1, set())["other_branches"])
    assert int(git(long, "rev-list", "--count", "origin/main..main")) == 30000
    assert reports[0] == reports[1] == (
        "PASS", "1 total, 0 ahead or divergent, 0 behind, 0 without cached upstream, "
        "1 on a cached remote branch"), reports
    print("ok 20,000 and 30,000 unpublished commits give the same report")

    # A line cut or damaged in such a list could be a tip.
    for damage in ("reply[:-1]", "reply[:-20]", "reply[:41 * 28000 + 7]",
                   "reply[:41 * 28000] + b'x' + reply[41 * 28000 + 1:]"):
        wrapper.write_text(plain.replace("os.execv(", (
            "if '--stdin' in sys.argv:\n"
            "    import subprocess\n"
            f"    reply = subprocess.run([{real_git!r}, *sys.argv[1:]],\n"
            "                           stdout=subprocess.PIPE).stdout\n"
            f"    sys.stdout.buffer.write({damage})\n"
            "    raise SystemExit(0)\n"
            "os.execv(")))
        found = departure(long, 2, {"current_branch", "other_branches"})["other_branches"]
        assert found[1].endswith("1 without cached upstream, unexpected Git reply"), found
    wrapper.write_text(plain)
    print("ok a damaged list of 30,000 commits leaves the branches UNKNOWN")

    shallow = root / "private-shallow"
    git(root, "clone", "--depth", "1", remote.as_uri(), shallow)
    assert git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    departure(shallow, 2, {"history"})
    print("ok departure reports history UNKNOWN in a shallow clone")

    def rows(expected):
        """Return the details of a report with this exit code and its Git calls."""
        calls.write_text("")
        proc = sp.run([binary, "departure", "--json"], cwd=repo, stdin=sp.DEVNULL,
                      capture_output=True, timeout=15,
                      env={**env, "PATH": f"{counter}{os.pathsep}{env['PATH']}"})
        assert b"private-" not in proc.stdout and not proc.stderr
        report = json.loads(proc.stdout)
        assert proc.returncode == expected, report
        return ({item["id"]: (item["status"], item["detail"]) for item in report["checks"]},
                calls.read_text().count("\n"))

    counter, calls = root / "counter", root / "calls"
    counter.mkdir()
    (counter / "git").write_text(f"#!/bin/sh\necho >> '{calls}'\nexec '{real_git}' \"$@\"\n")
    (counter / "git").chmod(0o700)
    ordinary = rows(0)
    orphan = git(repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "private-only")
    git(repo, "tag", "-a", "-m", "private-tag", "private-tag", orphan)
    annotated = git(repo, "rev-parse", "private-tag")
    git(repo, "tag", "-d", "private-tag")
    heads, packed = repo / ".git/refs/heads", repo / ".git/packed-refs"
    kept = packed.read_text()
    trees = (annotated, git(repo, "rev-parse", "HEAD^{tree}"),
             git(repo, "hash-object", "-w", str(wrapper)))
    for oid in trees:
        # As a file, then as a packed line, which must stay sorted.
        (heads / "odd").write_text(oid + "\n")
        departure(repo, 2, {"other_branches"})
        (heads / "odd").unlink()
        lines = kept.splitlines()[1:] + [f"{oid} refs/heads/odd"]
        packed.write_text("# pack-refs with: sorted \n" + "".join(
            line + "\n" for line in sorted(lines, key=lambda line: line.split(" ", 1)[-1])
            if not line.startswith("^")))
        found, count = rows(2)
        assert found["other_branches"] == (
            "UNKNOWN", "1 total, 0 ahead or divergent, 0 behind, 0 without cached upstream, "
            "1 not naming a commit"), found
        assert found["current_branch"] == ordinary[0]["current_branch"], found
        assert count <= ordinary[1], (count, ordinary)
        packed.write_text(kept)
    # An ordinary branch beside it keeps its own count.
    (heads / "odd").write_text(annotated + "\n")
    git(repo, "branch", "--no-track", "private-work", orphan)
    assert rows(2)[0]["other_branches"][1] == (
        "2 total, 0 ahead or divergent, 0 behind, 1 without cached upstream, "
        "1 not naming a commit")
    # Git gives no type of a lost commit. Only the row of that branch suffers.
    lost = repo / ".git/objects" / orphan[:2] / orphan[2:]
    lost.rename(root / "lost")
    (heads / "odd").unlink()
    found, _ = rows(2)
    assert found["current_branch"] == ordinary[0]["current_branch"], found
    assert found["other_branches"][0] == "UNKNOWN" and "branches" not in found, found
    (root / "lost").rename(lost)
    git(repo, "branch", "-D", "private-work")
    main = (heads / "main").read_text()
    (heads / "main").write_text(annotated + "\n")
    found, _ = rows(2)
    assert found["current_branch"] == ("UNKNOWN", "branch does not name a commit"), found
    (heads / "main").write_text(main)
    print("ok a branch that names no commit is UNKNOWN")

    # Git gives this name the upstream of the current branch.
    git(repo, "update-ref", "refs/heads/HEAD", orphan)
    found, _ = rows(2)
    assert found["other_branches"] == (
        "UNKNOWN", "1 total, 0 ahead or divergent, 0 behind, 1 without cached upstream"), found
    git(repo, "update-ref", "refs/heads/HEAD", "HEAD~1")
    assert rows(0)[0]["other_branches"][1].endswith(", 1 on a cached remote branch")
    git(repo, "update-ref", "-d", "refs/heads/HEAD")
    assert rows(0) == ordinary
    print("ok the commits of a branch named HEAD are compared")
