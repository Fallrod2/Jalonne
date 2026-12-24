"""Reject incomplete or ambiguous ls-remote advertisements."""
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


def run(cwd, *args, code=0, **overrides):
    proc = sp.run(args, cwd=cwd, env={**env, **overrides}, stdin=sp.DEVNULL,
                  capture_output=True, timeout=15)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    return proc


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).stdout.decode().strip()


def receipt(case, *args, code=0):
    proc = run(repo, binary, "receipt", "--json", "--remote", "origin", *args,
               code=code, ADVERTISEMENT_CASE=case)
    assert not proc.stderr
    assert marker.encode() not in proc.stdout
    report = json.loads(proc.stdout)
    assert report["schema"] == 1 and report["exit_code"] == code
    checks = {item["id"]: item for item in report["checks"]}
    return checks


with tempfile.TemporaryDirectory(prefix="jalonne-advertisement-") as directory:
    root = Path(directory).resolve()
    real_git = shutil.which("git")
    assert real_git
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo = root / "work"
    remote = root / "remote.git"
    git(root, "init", "--bare", "-b", "main", remote)
    git(root, "init", "-b", "main", repo)
    (repo / "tracked").write_text("base\n")
    git(repo, "add", "tracked")
    git(repo, "commit", "-m", "base")
    alternate = git(repo, "rev-parse", "HEAD")
    (repo / "tracked").write_text("current\n")
    git(repo, "commit", "-am", "current")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "tag", "light")
    git(repo, "tag", "-a", "annotated", "-m", "fixture")
    tag = git(repo, "rev-parse", "refs/tags/annotated")
    git(repo, "remote", "add", "origin", remote)

    marker = "private-malformed-advertisement"
    wrapper_dir = root / "wrapper"
    wrapper_dir.mkdir()
    wrapper = wrapper_dir / "git"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "import sys\n"
        f"real = {real_git!r}\n"
        f"head = {head!r}\n"
        f"alternate = {alternate!r}\n"
        f"tag = {tag!r}\n"
        f"marker = {marker!r}\n"
        "if 'ls-remote' in sys.argv:\n"
        "    case = os.environ.get('ADVERTISEMENT_CASE')\n"
        "    branch = 'refs/heads/main'\n"
        "    light = 'refs/tags/light'\n"
        "    annotated = 'refs/tags/annotated'\n"
        "    stray, nested = 'refs/heads/' + branch, 'refs/heads/' + annotated\n"
        "    records = {\n"
        "        'suffix': (f'{alternate}\\t{stray}\\n{head}\\t{branch}\\n'\n"
        "                   f'{alternate}\\trefs/tags/{branch}\\n{alternate}\\trefs/tags/{branch}^{{}}\\n'),\n"
        "        'suffix-tag': (f'{alternate}\\t{nested}\\n{alternate}\\t{nested}^{{}}\\n'\n"
        "                       f'{tag}\\t{annotated}\\n{head}\\t{annotated}^{{}}\\n'),\n"
        "        'suffix-only': f'{head}\\t{stray}\\n',\n"
        "        'suffix-only-tag': f'{head}\\t{nested}\\n{head}\\t{nested}^{{}}\\n',\n"
        "        'suffix-bad-oid': f'{head}\\t{branch}\\n{marker}\\t{stray}\\n',\n"
        "        'suffix-extra-tab': f'{head}\\t{branch}\\n{head}\\t{stray}\\t{branch}\\n',\n"
        "        'suffix-space': f'{head}\\t{branch}\\n{head}\\trefs/{marker} x/{branch}\\n',\n"
        "        'suffix-truncated': f'{head}\\t{branch}\\n{head}\\t{stray}',\n"
        "        'suffix-duplicate': f'{head}\\t{stray}\\n{head}\\t{branch}\\n{head}\\t{branch}\\n',\n"
        "        'not-refs': f'{head}\\t{branch}\\n{head}\\t{marker}/{branch}\\n',\n"
        "        'no-slash': f'{head}\\t{branch}\\n{head}\\trefs/{marker}-{branch}\\n',\n"
        "        'branch': f'{head}\\t{branch}\\n',\n"
        "        'branch-peeled': f'{alternate}\\t{branch}\\n{head}\\t{branch}^{{}}\\n',\n"
        "        'duplicate-base': f'{alternate}\\t{branch}\\n{head}\\t{branch}\\n',\n"
        "        'malformed-tail': f'{head}\\t{branch}\\n{marker}\\n',\n"
        "        'head': f'{alternate}\\tHEAD\\n{head}\\t{branch}\\n',\n"
        "        'head-only': f'{head}\\tHEAD\\n',\n"
        "        'head-nested-only': f'{head}\\trefs/remotes/origin/HEAD\\n{head}\\trefs/HEAD\\n',\n"
        "        'head-nested': f'{head}\\t{branch}\\n{head}\\trefs/remotes/origin/HEAD\\n',\n"
        "        'head-duplicate': f'{head}\\tHEAD\\n{head}\\tHEAD\\n{head}\\t{branch}\\n',\n"
        "        'head-duplicate-only': f'{head}\\tHEAD\\n{head}\\tHEAD\\n',\n"
        "        'head-bad-oid': f'{marker}\\tHEAD\\n{head}\\t{branch}\\n',\n"
        "        'head-width': f'{head}{head[:24]}\\tHEAD\\n{head}\\t{branch}\\n',\n"
        "        'head-peeled': f'{head}\\tHEAD^{{}}\\n{head}\\t{branch}\\n',\n"
        "        'head-stray': f'{head}\\tHEAD\\n{head}\\t{stray}\\n',\n"
        "        'head-tag': f'{head}\\tHEAD\\n{head}\\t{light}\\n',\n"
        "        'lightweight': f'{head}\\t{light}\\n',\n"
        "        'annotated': f'{tag}\\t{annotated}\\n{head}\\t{annotated}^{{}}\\n',\n"
        "        'duplicate-peeled': (f'{tag}\\t{annotated}\\n'\n"
        "                             f'{head}\\t{annotated}^{{}}\\n'\n"
        "                             f'{head}\\t{annotated}^{{}}\\n'),\n"
        "    }\n"
        "    data = records.get(case)\n"
        "    if data is None:\n"
        "        sys.exit(2)\n"
        "    sys.stdout.write(data)\n"
        "    sys.exit(0)\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    env["PATH"] = f"{wrapper_dir}{os.pathsep}{env['PATH']}"

    for case, args in (("branch-peeled", ("--branch", "main", "--expect", head)),
                       ("duplicate-base", ("--branch", "main", "--expect", head)),
                       ("malformed-tail", ("--branch", "main", "--expect", head)),
                       ("duplicate-peeled", ("--tag", "annotated", "--expect", head))):
        checks = receipt(case, *args, code=2)
        assert checks["remote_commit"]["status"] == "UNKNOWN", (case, checks)
        assert checks["expected_commit"]["status"] == "SKIPPED", (case, checks)

    checks = receipt("branch", "--branch", "main", "--expect", head)
    assert checks["remote_commit"]["status"] == "PASS"
    assert checks["expected_commit"]["status"] == "PASS"
    checks = receipt("lightweight", "--tag", "light", "--expect", head)
    assert checks["remote_commit"]["status"] == "PASS"
    assert checks["remote_commit"]["detail"] == head
    assert checks["expected_commit"]["status"] == "PASS"
    checks = receipt("annotated", "--tag", "annotated", "--expect", head)
    assert checks["remote_commit"]["status"] == "PASS"
    assert checks["remote_commit"]["detail"] == head
    assert checks["expected_commit"]["status"] == "PASS"
    for case, args in (("suffix", ("--branch", "main")),
                       ("suffix-tag", ("--tag", "annotated"))):
        checks = receipt(case, *args, "--expect", head)
        assert checks["remote_commit"] == {"id": "remote_commit", "status": "PASS",
                                           "detail": head}, (case, checks)
    for case, args in (("suffix-only", ("--branch", "main")),
                       ("suffix-only-tag", ("--tag", "annotated")),
                       ("suffix-bad-oid", ("--branch", "main")),
                       ("suffix-extra-tab", ("--branch", "main")),
                       ("suffix-space", ("--branch", "main")),
                       ("suffix-truncated", ("--branch", "main")),
                       ("suffix-duplicate", ("--branch", "main")),
                       ("not-refs", ("--branch", "main")),
                       ("no-slash", ("--branch", "main"))):
        checks = receipt(case, *args, "--expect", head, code=2)
        assert checks["remote_commit"]["status"] == "UNKNOWN", (case, checks)
        assert checks["expected_commit"]["status"] == "SKIPPED", (case, checks)
    print("ok receipt validates every advertised record and rejects duplicate refs")

    # HEAD is evidence about a plain clone only, never about the branch.
    note = {"id": "server_head", "status": "SKIPPED", "detail":
            "a plain clone selects no branch; check the branch name in the instructions"}
    for case, expected in (("head", None), ("branch", note), ("head-nested", note)):
        checks = receipt(case, "--branch", "main")
        assert checks["remote_commit"]["detail"] == head, (case, checks)
        assert checks.get("server_head") == expected, (case, checks)
    for case in ("head-only", "head-nested-only"):
        checks = receipt(case, "--branch", "main", "--require", "tracked", code=1)
        found = checks["remote_commit"]
        assert (found["status"], found["detail"]) == ("FAIL", "ref not advertised"), checks
        assert checks["required_file"]["status"] == "SKIPPED" and "server_head" not in checks
    for case in ("head-duplicate", "head-duplicate-only", "head-bad-oid", "head-width",
                 "head-peeled", "head-stray"):
        checks = receipt(case, "--branch", "main", code=2)
        assert checks["remote_commit"]["status"] == "UNKNOWN", (case, checks)
        assert "server_head" not in checks, (case, checks)
    assert receipt("head-tag", "--tag", "light", code=2)["remote_commit"]["status"] == "UNKNOWN"
    print("ok receipt validates the advertised HEAD")

    # Real Git: stray refs sharing a suffix do not hide or replace the exact ref.
    env["PATH"] = env["PATH"].split(os.pathsep, 1)[1]
    git(repo, "push", "origin", "main", "light", "annotated",
        f"{alternate}:refs/heads/refs/heads/main", "annotated:refs/tags/refs/tags/annotated",
        "light:refs/tags/refs/tags/light")
    for args in (("--branch", "main"), ("--tag", "light"), ("--tag", "annotated")):
        checks = receipt("", *args)
        assert checks["remote_commit"]["detail"] == head, (args, checks)
        assert checks["revision"]["status"] == "PASS", (args, checks)
    # A server whose HEAD names a missing branch: a plain clone has no files.
    assert "server_head" not in receipt("", "--branch", "main")
    git(remote, "symbolic-ref", "HEAD", "refs/heads/absent")
    assert receipt("", "--branch", "main")["server_head"] == note
    assert "server_head" not in receipt("", "--tag", "light")
    git(root, "clone", remote, root / "copy")
    assert [p.name for p in (root / "copy").iterdir()] == [".git"]
    git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    for name in ("refs/heads/main", "refs/tags/light", "refs/tags/annotated"):
        git(remote, "update-ref", "-d", name)
    for args in (("--branch", "main"), ("--tag", "light"), ("--tag", "annotated")):
        checks = receipt("", *args, code=2)
        assert checks["remote_commit"]["status"] == "UNKNOWN", (args, checks)
    print("ok receipt ignores real refs that only share a suffix")
