"""Verify that the quickstart hand-in block stays out of CDPATH projects."""
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def git(cwd, *args, env):
    proc = sp.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, (args, proc)
    return proc.stdout


def extract_block():
    text = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
    section = text.split("## Try a safe hand-in\n", 1)[1].split("\n## ", 1)[0]
    match = re.search(r"```sh\n(.*?)```", section, re.S)
    assert match, "quickstart hand-in shell block missing"
    return match.group(1)


def snapshot(repo, env):
    return (
        git(repo, "rev-list", "--all", "--format=%H %s", env=env),
        git(repo, "status", "--porcelain=v1", "--untracked-files=all", env=env),
        git(repo, "remote", "-v", env=env),
        git(repo, "config", "--local", "--list", env=env),
        sorted(p.relative_to(repo).as_posix() for p in repo.rglob("*") if ".git" not in p.parts),
    )


block = extract_block()
assert "cd ./work" in block, block

shells = [shutil.which("sh")]
bash = shutil.which("bash")
if bash:
    shells.append(bash)
shells = [s for s in shells if s]
assert shells

base_env = {
    "PATH": os.environ["PATH"],
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_TERMINAL_PROMPT": "0",
}

with tempfile.TemporaryDirectory(prefix="jalonne-cdpath-") as directory:
    tmp = Path(directory).resolve()
    cdroot = tmp / "dev"
    cdroot.mkdir()
    victim = cdroot / "work"
    victim.mkdir()
    git(victim, "init", "-q", "-b", "main", env=base_env)
    (victim / "existing.txt").write_text("keep\n", encoding="utf-8")
    git(victim, "add", "existing.txt", env=base_env)
    git(victim, "-c", "user.name=Owner", "-c", "user.email=owner@example.invalid",
        "commit", "-qm", "initial", env=base_env)
    (victim / "draft").write_text("staged work\n", encoding="utf-8")
    git(victim, "add", "draft", env=base_env)

    # Substitute J="$PWD/j" so the documented block uses the binary passed to the test.
    script = block.replace('J="$PWD/j"', 'J="$1"', 1)

    # On macOS, mktemp without a template can pick the system temp folder.
    # Give the fixture an explicit parent while keeping the cd commands intact.
    assert "demo=$(mktemp -d)" in script
    script = script.replace("demo=$(mktemp -d)", 'demo=$(mktemp -d "$TMPDIR/demo.XXXXXXXX")', 1)
    demos = tmp / "demos"
    demos.mkdir()
    for has_origin in (False, True):
        if has_origin:
            git(victim, "remote", "add", "origin", "https://example.invalid/real.git", env=base_env)
        before = snapshot(victim, base_env)
        for shell in shells:
            for cdpath in (str(cdroot), f"{cdroot}:."):
                run_env = {
                    **base_env, "CDPATH": cdpath, "HOME": str(tmp / "home"),
                    "TMPDIR": str(demos),
                }
                (tmp / "home").mkdir(exist_ok=True)
                proc = sp.run([shell, "-c", script, "quickstart", str(binary)], cwd=ROOT, env=run_env,
                              capture_output=True, text=True, timeout=30)
                assert proc.returncode == 0, (shell, cdpath, has_origin, proc)
                match = re.search(r"Temporary demo directory (.+)", proc.stdout)
                assert match, proc.stdout
                demo_dir = Path(match.group(1)).resolve(strict=True)
                assert demo_dir.is_dir() and demo_dir.parent == demos, demo_dir
                assert snapshot(victim, base_env) == before, (shell, cdpath, has_origin)

print("ok quickstart hand-in block leaves CDPATH work repository untouched")
