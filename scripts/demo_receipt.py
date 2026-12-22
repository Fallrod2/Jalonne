"""Show how a clean, pushed branch can leave a submission tag behind."""
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile


J = Path(__file__).resolve().parents[1] / "j"


def demo(home):
    env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=str(home), LC_ALL="C",
               GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid")
    repo = home / "project"
    repo.mkdir()

    def run(*args, code=0):
        proc = sp.run(args, cwd=repo, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=15)
        if proc.returncode != code:
            raise SystemExit(f"Demo failed during {args[1]} (exit {proc.returncode}).")
        return proc.stdout

    run("git", "init", "--template=", "-b", "main")
    run("git", "init", "--template=", "--bare", "-b", "main", "../origin.git")
    run("git", "remote", "add", "origin", "../origin.git")
    run("git", "commit", "--allow-empty", "-m", "Start project")
    run("git", "tag", "submission")
    old = run("git", "rev-parse", "HEAD").decode().strip()
    run("git", "push", "origin", "submission")
    (repo / "Makefile").touch()
    run("git", "add", "Makefile")
    run("git", "commit", "-m", "Add Makefile")
    head = run("git", "rev-parse", "HEAD").decode().strip()
    run("git", "push", "origin", "main")
    if old == head or run("git", "status", "--porcelain"):
        raise SystemExit("Demo setup failed to produce two commits and a clean worktree.")

    print("Local demo | git push origin main succeeded. The worktree is clean.")
    print("We tagged submission, then added Makefile on main.")
    for option, name, ref, oid, code in [
        ("--tag", "submission", "refs/tags/submission", old, 1),
        ("--branch", "main", "refs/heads/main", head, 0),
    ]:
        args = ("receipt", "--remote", "origin", option, name, "--require", "Makefile", "--json")
        report = json.loads(run(J, *args, code=code))
        checks = {c["id"]: (c["status"], c["detail"]) for c in report["checks"]}
        status = "FAIL" if code else "PASS"
        expected = {
            "head": ("PASS", head), "remote": ("PASS", "origin"),
            "remote_commit": ("PASS", oid), "target": ("PASS", ref),
            "staged": ("PASS", "none"), "unstaged": ("PASS", "none"),
            "untracked": ("PASS", "none"),
            "revision": (status, "ahead" if code else "synchronized"),
            "required_file": (status, "Makefile"),
        }
        if (report["schema"] != 1 or report["exit_code"] != code
                or report["academic_acceptance"] is not None
                or len(checks) != len(report["checks"])
                or not expected.items() <= checks.items()):
            raise SystemExit(f"Unexpected receipt for {name}.")
        print("\n$ ./j", *args)
        print(f"Selected checks (exit {code})")
        for key in ("target", "revision", "required_file"):
            result, detail = checks[key]
            print(f"{result:<8} {key:<16} {detail}")

    print("\nMakefile is missing from the submission tag. It is present on main.")
    print("Git evidence only. Academic acceptance remains unverified.")


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="jalonne-receipt-") as directory:
            demo(Path(directory).resolve())
    except sp.TimeoutExpired:
        raise SystemExit("Receipt demo timed out.") from None
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit("Receipt demo failed. Check Git, the j binary and receipt JSON.") from None
