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
    overview = run(binary, "spec", "--help")
    assert b"j spec check --help" in overview and b"j help spec check" in overview
    for subcommand, usage in (("template", b"j spec template"),
                              ("validate", b"j spec validate FILE"),
                              ("check", b"j spec check FILE")):
        direct = run(binary, "spec", subcommand, "--help")
        assert usage in direct, direct
        assert run(binary, "help", "spec", subcommand) == direct
        assert not run(binary, "help", "spec", subcommand, "extra", code=64)
    for name in ("--help", "-h"):
        (tmp / name).write_bytes(template)
        assert run(binary, "spec", "validate", "./" + name).startswith(b"Valid spec v1")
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

    # Both interfaces report physical lines, even in JSON mode. Never echo input.
    def invalid(data, reason):
        spec.write_bytes(data)
        for args in (("spec", "validate", spec), ("receipt", "--json", "--spec", spec)):
            proc = sp.run([binary, *args], cwd=cwd, env=env, capture_output=True, timeout=12)
            assert proc.returncode == 64 and not proc.stdout
            assert proc.stderr == (reason + ". See j spec template.\n").encode(), proc.stderr

    for ending in (b"\n", b"\r\n"):
        prefix = ending.join([b"# sample", b"", b"jarvis-spec 1", b"require private",
                              b"", b"# another comment", b""])
        for last, reason in ((b"require private", "duplicate path"),
                             (b"forbid private", "conflicting rules"),
                             (b"require private/child", "conflicting rules"),
                             (b"require ../private", "invalid path or pattern"),
                             (b"build private", "unknown rule"),
                             (b"require", "missing operand"),
                             (b"# private\x00", "invalid control byte"),
                             (b"# private\rX", "invalid control byte")):
            invalid(prefix + last, "Invalid spec at line 7: " + reason)
        invalid(prefix + b"require private" + ending, "Invalid spec at line 7: duplicate path")
    invalid(b"\n# private\njarvis-spec 2", "Invalid spec at line 3: expected jarvis-spec 1")
    invalid(b"# private\n", "Invalid spec: missing jarvis-spec 1 header")
    invalid(b"jarvis-spec 1\n", "Invalid spec: missing rules")
    invalid(b"x" * 65537, "Invalid or unreadable spec")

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
    # The remote answered without the tag: every rule is skipped, exclusions included.
    absent = receipt("--tag", "absent", "--require", "tests/data.bin", code=1)
    assert absent["remote_commit", "ref not advertised"] == "FAIL"
    for item, status in checks.items():
        if item[0] in ("required_file", "executable_file", "forbidden_path"):
            assert status == "PASS" and absent[item] == "SKIPPED", item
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
    # Exact checklist limits are inclusive; one past either limit is invalid.
    for size in (65536, 65537):
        padding = size - len(template) - 2
        assert padding >= 0
        spec.write_bytes(template + b"#" + b"x" * padding + b"\n")
        assert spec.stat().st_size == size
        run(binary, "spec", "validate", spec, code=0 if size == 65536 else 64)
    for count in (64, 65):
        rules = b"".join(f"require f{i}\n".encode() for i in range(count))
        spec.write_bytes(b"jarvis-spec 1\n" + rules)
        run(binary, "spec", "validate", spec, code=0 if count == 64 else 64)
    print("ok reviewed specs and advertised tree")
