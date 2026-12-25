"""Note a required script whose first line ends with CR LF. No script is started."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
NOTE = "first line ends with a carriage return; the script may not start on Linux or macOS"
UNREAD = "first line not checked for a carriage return: file too large, or a Git object unreadable"
LIMIT = 64 * 1024


def run(cwd, *args, code=0):
    proc = sp.run(args, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=30)
    assert proc.returncode == code, (args, code, proc.returncode, proc.stderr)
    assert b"private-text" not in proc.stdout + proc.stderr, proc
    return proc.stdout


def git(cwd, *args):
    return run(cwd, real_git, "-c", "maintenance.auto=false", *args).decode().strip()


def hints(rules, code=0, receipt_code=None, cwd=None, status="PASS"):
    """Return the hint of each rule after comparing both commands."""
    spec.write_text("jarvis-spec 1\n" + "".join(rule + "\n" for rule in rules))
    found = []
    for command, expected in ((("spec", "check", spec), code),
                              (("receipt", "--spec", spec),
                               code if receipt_code is None else receipt_code)):
        report = json.loads(run(cwd or repo, BIN, *command, "--json", code=expected))
        rows = [c for c in report["checks"]
                if c["id"] in ("required_file", "executable_file", "forbidden_path")]
        assert [c["detail"] for c in rows] == [rule.split(" ", 1)[1] for rule in rules], rows
        assert {c["status"] for c in rows} == {status}, rows
        found.append([c.get("hint") for c in rows])
    assert found[0] == found[1], found
    return found[0]


def fixture(fmt):
    work, server = root / fmt, root / (fmt + ".git")
    git(root, "init", "--bare", "-b", "main", "--object-format=" + fmt, server)
    git(root, "init", "-b", "main", "--object-format=" + fmt, work)
    git(work, "config", "core.autocrlf", "false")
    git(work, "remote", "add", "origin", server)
    for name, (data, _) in scripts.items():
        (work / name).parent.mkdir(exist_ok=True)
        (work / name).write_bytes(data)
        (work / name).chmod(0o755)
    (work / "plain.sh").write_bytes(CRLF)
    git(work, "add", ".")
    git(work, "commit", "-m", "fixture")
    git(work, "push", "-u", "origin", "main")
    return work


with tempfile.TemporaryDirectory(prefix="jalonne-line-end-") as directory:
    root = Path(directory).resolve()
    real_git, spec, marker = shutil.which("git"), root / "handin.rules", root / "started"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    body = f"touch '{marker}' # private-text\n".encode()
    LF = b"#!/bin/sh\n" + body
    CRLF = LF.replace(b"\n", b"\r\n")
    scripts = {
        "crlf.sh": (CRLF, NOTE), "dir/two words.sh": (b"#!/usr/bin/env python3\r\n", NOTE),
        "same.sh": (CRLF, NOTE), "lf.sh": (LF, None),
        "later.sh": (b"#!/bin/sh\n" + body.replace(b"\n", b"\r\n"), None),
        "no-shebang": (b"echo private-text\r\n", None), "late-shebang": (b"\n#!/bin/sh\r\n", None),
        "binary": (b"\x7fELF\0\0private-text\r\n", None), "empty": (b"", None),
        "one-byte": (b"#", None), "two-bytes": (b"#!", None),
        "no-end": (b"#!/bin/sh\r", None), "cr-inside": (b"#!/bin/sh\r \n", None),
        "largest": (CRLF.ljust(LIMIT - 1, b"#"), NOTE),
        "too-large": (CRLF.ljust(LIMIT, b"#"), UNREAD),
        "far-larger": (LF.ljust(3 * LIMIT, b"#"), UNREAD),
    }
    rules = [f"executable {name}" for name in scripts]
    expected = [note for _, note in scripts.values()]
    for fmt in ("sha1", "sha256"):
        repo = fixture(fmt)
        assert hints(rules) == expected, fmt
    repo = root / "sha1"
    assert hints(["executable crlf.sh"]) == [NOTE]
    for command in ("receipt", "--spec", spec), ("spec", "check", spec):
        plain = run(repo, BIN, *command).decode()
        assert f"crlf.sh\n  hint: {NOTE}\n" in plain, plain
    # Only a passing executable rule reads a file.
    assert hints(["require crlf.sh", "require plain.sh", "forbid build"]) == [None] * 3
    assert hints(["executable plain.sh"], code=1, status="FAIL") == [
        "this revision has the file without the executable bit"]
    # The commit counts, not the working copy.
    (repo / "crlf.sh").write_bytes(LF)
    (repo / "lf.sh").write_bytes(CRLF)
    assert hints(["executable crlf.sh", "executable lf.sh"], receipt_code=1) == [NOTE, None]
    git(repo, "checkout", "--", ".")
    print("ok required scripts with a Windows line end in their first line")

    # Two Git calls for every 16 rules. A reply that does not add up is not guessed.
    calls, shim = root / "calls", root / "bin/git"
    shim.parent.mkdir()
    shim.write_text(f"""#!/bin/sh
for arg do
    if [ "$arg" = show ] || [ "$arg" = -l ]; then
        echo "$arg" >> '{calls}'
    fi
    if [ "$arg" = show ]; then
        [ "$REPLY" = fail ] && exit 128
        [ "$REPLY" = short ] && {{ printf '#!/bin/sh\\r\\n'; exit 0; }}
    fi
done
exec '{real_git}' "$@"
""")
    shim.chmod(0o700)
    env["PATH"] = f"{shim.parent}{os.pathsep}{env['PATH']}"
    for index in range(20):
        shutil.copy(repo / "crlf.sh", repo / f"copy{index}.sh")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "more scripts")
    git(repo, "push")
    many = [f"executable copy{index}.sh" for index in range(20)]
    assert hints(many) == [NOTE] * 20
    assert calls.read_text().split() == ["-l", "show"] * 4
    calls.unlink()
    assert hints(["executable too-large", "executable empty"]) == [UNREAD, None]
    assert calls.read_text().split() == ["-l"] * 2
    for reply in ("fail", "short"):
        env["REPLY"] = reply
        assert hints(["executable crlf.sh"]) == [UNREAD], reply
    del env["REPLY"]

    # A blob missing from a partial clone is not fetched, and its rule still passes.
    server = root / "sha1.git"
    git(server, "config", "uploadpack.allowFilter", "true")
    partial = root / "partial"
    git(root, "clone", "--no-checkout", "--filter=blob:none", f"file://{server}", partial)
    git(partial, "sparse-checkout", "set", "--no-cone", "/lf.sh")
    git(partial, "checkout", "main")
    before = sorted((partial / ".git/objects").rglob("*"))
    assert hints(["executable crlf.sh"], cwd=partial) == [UNREAD]
    assert hints(["executable lf.sh"], cwd=partial) == [None]
    assert sorted((partial / ".git/objects").rglob("*")) == before
    assert not marker.exists()
    print("ok a script that could not be read is not reported as checked")
