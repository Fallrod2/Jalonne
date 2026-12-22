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
        "#!/usr/bin/env python3\n"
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
        "    records = {\n"
        "        'branch': f'{head}\\t{branch}\\n',\n"
        "        'branch-peeled': f'{alternate}\\t{branch}\\n{head}\\t{branch}^{{}}\\n',\n"
        "        'duplicate-base': f'{alternate}\\t{branch}\\n{head}\\t{branch}\\n',\n"
        "        'malformed-tail': f'{head}\\t{branch}\\n{marker}\\n',\n"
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
    print("ok receipt validates every advertised record and rejects duplicate refs")
