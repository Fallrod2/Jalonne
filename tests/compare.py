"""Compare two trusted binaries on identical local fixtures. Times include process startup."""
import os
from pathlib import Path
import statistics
import subprocess as sp
import sys
import tempfile
import time

if len(sys.argv) != 3:
    raise SystemExit("Usage: python3 tests/compare.py BASELINE CURRENT")

baseline, current = [str(Path(s).resolve()) for s in sys.argv[1:]]


def run(*args):
    sp.run(args, cwd=project, env=env, stdout=sp.DEVNULL, stderr=sp.PIPE,
           timeout=12, check=True)


def bench(label, *args):
    times = []
    for i in range(13):
        start = time.perf_counter_ns()
        run(*args)
        if i >= 2:
            times.append((time.perf_counter_ns() - start) / 1e6)
    print(label, round(statistics.median(times), 2), "ms", flush=True)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C")
    project = root / "work"
    project.mkdir()
    run("git", "init", "-b", "main")
    paths = []
    for n in range(64):
        (project / f"f{n}").write_text("x")
        paths.extend(["--require", f"f{n}"])
    run("git", "add", ".")
    run("git", "-c", "user.name=Test", "-c", "user.email=a@example.invalid",
        "commit", "-m", "synthetic")
    run("git", "clone", "--bare", ".", root / "remote")
    run("git", "remote", "add", "origin", root / "remote")
    for name, binary in (("before", baseline), ("after", current)):
        print(name)
        bench("receipt64", binary, "receipt", "--json", *paths)
        bench("receipt", binary, "receipt", "--json")
        bench("dashboard", binary, "--json")
    projects = root / "projects"
    for i in range(1000):
        (projects / f"project-{i}" / ".git").mkdir(parents=True)
    bench("scan1000", current, "scan", projects)
    bench("find", current, "find", "prj99")
    bench("go", current, "go", "project-999")
