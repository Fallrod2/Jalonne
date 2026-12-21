"""Exercise reviewed rules against a disposable bare remote."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=12)
    assert proc.returncode == code, (args, proc)
    return proc.stdout


def receipt(*args, code=0):
    raw = run(binary, "receipt", "--json", "--spec", spec, *args, code=code)
    data = json.loads(raw)
    assert data["exit_code"] == code
    return {(c["id"], c["detail"]): c["status"] for c in data["checks"]}


with tempfile.TemporaryDirectory(prefix="jarvis-spec-") as directory:
    cwd = tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file", LC_ALL="C")
    spec = tmp / "reviewed.rules"
    template = run(binary, "spec", "template")
    spec.write_bytes(template)
    run(binary, "spec", "validate", spec)
    run(binary, "spec", "--help")
    run(binary, "spec", "validate", tmp, code=64)
    link = tmp / "link"
    link.symlink_to(spec)
    run(binary, "spec", "validate", link, code=64)
    pipe = tmp / "pipe"
    os.mkfifo(pipe)
    run(binary, "spec", "validate", pipe, code=64)
    for bad in (b"", b"jarvis-spec 2\nrequire a", b"require a", b"jarvis-spec 1",
                template + b"build make", template + b"require ../other",
                template + b"require /absolute", template + b"forbid **/*.a",
                template + b"require x\0y", template + b"require Makefile",
                template + b"require main.o", template + b"forbid tests/run.sh",
                template + b"require Makefile/child", template + b"forbid tests",
                template + b"require lib.o/child",
                template + b"require  leading", template + b"#" * 65536,
                b"jarvis-spec 1\n" + b"".join(f"require f{i}\n".encode() for i in range(65))):
        spec.write_bytes(bad)
        run(binary, "spec", "validate", spec, code=64)
        run(binary, "receipt", "--spec", spec, code=64)

    cwd = tmp / "project"
    cwd.mkdir()
    run("git", "init", "-b", "main")
    nested = cwd / "tests"
    nested.mkdir()
    (cwd / "Makefile").write_text("all:\n\t@touch UNEXPECTED\n")
    (nested / "run.sh").write_text("touch UNEXPECTED\n")
    (nested / "run.sh").chmod(0o755)
    (nested / "link").symlink_to("run.sh")
    (nested / "a b").write_text("fixture")
    (nested / "data.bin").touch()
    run("git", "add", ".")
    run("git", "-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
        "commit", "-m", "fixture")
    run("git", "clone", "--bare", ".", tmp / "remote.git")
    run("git", "remote", "add", "origin", tmp / "remote.git")
    cwd = nested
    spec.write_bytes(b"# reviewed\r\n" + template.replace(b"\n", b"\r\n") + b"require tests/a b")
    checks = receipt("--require", "tests/data.bin")
    for item in (("required_file", "Makefile"), ("executable_file", "tests/run.sh"),
                 ("forbidden_path", "*.o"), ("required_file", "tests/a b"),
                 ("required_file", "tests/data.bin")):
        assert checks[item] == "PASS"
    assert receipt("--offline", code=2)["forbidden_path", "*.o"] == "UNKNOWN"
    spec.write_text("jarvis-spec 1\nexecutable Makefile\nrequire tests/link\n"
                    "forbid tests/a b\nforbid *.bin\nrequire local\n")
    (nested / "data.bin").unlink()
    (cwd.parent / "local").touch()
    checks = receipt(code=1)
    for item in (("executable_file", "Makefile"), ("required_file", "tests/link"),
                 ("forbidden_path", "tests/a b"), ("forbidden_path", "*.bin"),
                 ("required_file", "local")):
        assert checks[item] == "FAIL"
    assert not list(tmp.rglob("UNEXPECTED"))
    print("ok reviewed specs and advertised tree")
