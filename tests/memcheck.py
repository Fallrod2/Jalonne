"""Run a representative local-only workflow through Valgrind Memcheck."""
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix="jarvis-memory-") as directory:
    home = Path(directory).resolve()
    project = home / "work" / "sample"
    project.mkdir(parents=True)
    env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH", "VALGRIND_LIB") if k in os.environ}
    env.update(HOME=str(home), LC_ALL="C", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file")

    def git(*args):
        sp.run(["git", *args], env=env, cwd=project, check=True, timeout=15, capture_output=True)

    def check(*args, expected=0):
        log = home / "memcheck"
        flags = ["--child-silent-after-fork=yes", "--trace-children=no", "--leak-check=full",
                 "--errors-for-leak-kinds=definite,indirect,possible", "--error-exitcode=42",
                 f"--log-file={log}"]
        result = sp.run(["valgrind", *flags, *sys.argv[2:], binary, *args], cwd=project,
                        env=env, capture_output=True, timeout=90)
        report = log.read_text()
        if result.returncode != expected or "ERROR SUMMARY: 0 errors" not in report:
            raise RuntimeError((args[0], result.returncode, report[-1600:]))
        log.unlink()
        print("ok memcheck", args[0], flush=True)

    git("init", "-b", "main")
    (project / "Makefile").touch()
    git("add", "Makefile")
    git("-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "-m", "fixture")
    git("init", "--bare", "-b", "main", home / "remote")
    git("remote", "add", "origin", home / "remote")
    git("push", "-u", "origin", "main")
    rules = home / "sample.rules"
    rules.write_text("jarvis-spec 1\nrequire Makefile\nforbid *.o\n")
    check("scan", project.parent, "--json")
    check("find", "smpl")
    check("go", "sample")
    check("pause", "Recheck")
    check("doctor", "--json")
    check("sweep", "--json")
    check("resume", "--json")
    check("dashboard", "--json")
    check("departure", "--json")
    check("receipt", "--spec", rules, "--require", "Makefile", "--json")
    check("receipt", "--offline", expected=2)
    check("forget", "--all")
    check("scan", "--clear")
