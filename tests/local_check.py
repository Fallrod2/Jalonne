"""Check committed files offline. All Git data and identities are disposable."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, code=0, cwd=None):
    proc = sp.run(args, cwd=cwd or repo, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[0], args[1], proc.returncode)
    if code == 64:
        assert not proc.stdout and proc.stderr and b"private" not in proc.stderr
    return proc.stdout


def git(*args):
    return run("git", *args).strip().decode()


def check(*args, code=0, cwd=None):
    result = json.loads(run(binary, "spec", "check", spec, "--json", *args, code=code, cwd=cwd))
    assert result["schema"] == 1 and result["scope"] == "local_commit"
    assert result["source"] == ("explicit" if "--commit" in args else "HEAD")
    assert result["exit_code"] == code
    checks = result["checks"]
    assert checks[0]["id"] == "commit"
    assert [c["line"] for c in checks[1:]] == [4, 5, 6, 7]
    assert [c["detail"] for c in checks[1:]] == ["Makefile", "test runner", "build", "*.o"]
    return checks


def unknown(*args, cwd=None):
    rows = check(*args, code=2, cwd=cwd)
    assert all(c["status"] == "UNKNOWN" for c in rows)


def commit():
    git("commit", "-qm", "fixture")
    return git("rev-parse", "HEAD")


with tempfile.TemporaryDirectory(prefix="jalonne-local-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="", GIT_CEILING_DIRECTORIES=str(tmp),
               LC_ALL="C", XDG_STATE_HOME=str(tmp / "state"))
    spec = tmp / "private.rules"
    repo = tmp / "empty"
    repo.mkdir()
    assert b"offline" in run(binary, "spec", "check", "--help")
    assert b"spec check" in run(binary, "spec", "--help")
    spec.write_text("jarvis-spec 1\nrequire private/../leak\n")
    run(binary, "spec", "check", spec, "--json", code=64)
    spec.write_bytes(b"# reviewed\r\njarvis-spec 1\r\n\r\nrequire Makefile\r\n"
                     b"executable test runner\nforbid build\nforbid *.o")
    for args in [(), ("--json",), (spec, spec), ("--unknown", spec), (spec, "--json", "--json"),
                 (spec, "--commit"), (spec, "--commit", "a" * 40, "--commit", "a" * 40)]:
        run(binary, "spec", "check", *args, code=64)
    for oid in ("", "main", "HEAD~1", "f" * 39, "A" * 40, "a" * 65, "--json"):
        run(binary, "spec", "check", spec, "--commit", oid, code=64)
    unknown()
    for fmt in ("sha1", "sha256"):
        repo = tmp / fmt
        repo.mkdir()
        git("init", "-q", "-b", "main", "--object-format=" + fmt)
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "maintenance.auto", "false")
        unknown()
        sub = repo / "sub"
        sub.mkdir()
        runner = repo / "test runner"
        runner.write_text("#!/bin/sh\ntouch UNEXPECTED\n")
        runner.chmod(0o755)
        (sub / "private.o").touch()
        (repo / "build").mkdir()
        (repo / "build" / "hidden").touch()
        git("add", ".")
        git("update-index", "--chmod=+x", "test runner")
        first = commit()
        (repo / "Makefile").touch()
        git("add", "Makefile")
        git("rm", "-qr", "build", "sub/private.o")
        before = (repo / ".git/index").read_bytes()
        rows = check(code=1)
        assert rows[0]["detail"] == first
        assert [c["status"] for c in rows[1:]] == ["FAIL", "PASS", "FAIL", "FAIL"]
        plain = run(binary, "spec", "check", spec, code=1)
        assert b"Local checklist" in plain and b"line 4" in plain and b"private.o" not in plain
        assert (repo / ".git/index").read_bytes() == before
        second = commit()
        sub.mkdir(exist_ok=True)
        runner.unlink()
        (sub / "new.o").touch()
        git("config", "filter.unused.clean", "false")
        (repo / ".gitattributes").write_text("* filter=unused\n")
        tip = check(cwd=sub)
        assert all(c["status"] == "PASS" for c in tip) and tip[0]["detail"] == second
        assert check("--commit", first, code=1, cwd=sub) == rows
        assert check("--commit", second) == tip
        if fmt == "sha256":
            unknown("--commit", second[:40])
        git("tag", "-a", "sample", "-m", "annotated")
        for oid in ("f" * len(first), git("rev-parse", "HEAD:Makefile"),
                    git("rev-parse", "HEAD^{tree}"), git("rev-parse", "sample")):
            unknown("--commit", oid)
        git("switch", "--detach", "-q")
        assert check() == tip
        assert not (repo / "UNEXPECTED").exists() and not (tmp / "state").exists()
        # Remove a loose tree from the disposable repository. Never infer absence.
        tree = git("rev-parse", "HEAD^{tree}")
        (repo / ".git/objects" / tree[:2] / tree[2:]).unlink()
        missing = check(code=2)
        assert missing[0]["status"] == "PASS"
        assert all(c["status"] == "UNKNOWN" for c in missing[1:])
        print("ok offline local rules, pinned commit, missing tree and unchanged index", fmt)
