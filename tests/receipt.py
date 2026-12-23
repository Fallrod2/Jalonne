"""Black-box checks using only temporary local Git repositories."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
MARKER = "FAKE_PRIVATE_MARKER"
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *args):
    return sp.run(args, cwd=cwd, env=env, capture_output=True, timeout=30)


def git(cwd, *args):
    # Setup writers must finish before the byte-for-byte snapshot begins.
    p = run(cwd, "git", "-c", "maintenance.auto=false", *args)
    p.check_returncode()
    return p.stdout.decode().strip()


def snapshot():
    return {p.relative_to(tmp): os.readlink(p) if p.is_symlink() else p.read_bytes()
            for p in tmp.rglob("*") if p.is_symlink() or p.is_file()}


def receipt(code, *args, cwd=None, **expected):
    before = snapshot()
    proc = run(cwd or repo, BIN, "receipt", "--json", *args)
    after = snapshot()
    if after != before:
        changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
        remote_files = sum(p.parts[0] == "remote.git" for p in changed)
        raise AssertionError(f"changed files in bare remote {remote_files}, elsewhere {len(changed) - remote_files}")
    assert MARKER.encode() not in proc.stdout + proc.stderr, "remote data leaked"
    assert proc.returncode == code, (args, proc.returncode)
    assert not proc.stderr
    result = json.loads(proc.stdout)
    assert result["schema"] == 1
    assert result["exit_code"] == code and result["academic_acceptance"] is None
    checks = {c["id"]: c for c in result["checks"]}
    for key, value in expected.items():
        field = "status" if value.isupper() else "detail"
        assert checks[key][field] == value, (args, checks, key, value)
    print("ok", *args, expected)
    return checks


with tempfile.TemporaryDirectory(prefix="jarvis-") as directory:
    # macOS places temporary homes below /var, a symlink to /private/var.
    # Choose the physical path for the fixture. Jalonne rejects state aliases.
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               LC_ALL="C", GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo, remote, peer = tmp/"work", tmp/"remote.git", tmp/"other"
    for opts in ((), ("--help",), ("receipt", "--help")):
        help_result = run(tmp, BIN, *opts)
        assert help_result.returncode == 0, (opts, help_result.returncode)
        assert b"--offline" in help_result.stdout, opts
    receipt(2, cwd=tmp, repository="UNKNOWN")
    git(tmp, "init", "--bare", "-b", "main", remote)
    # The disposable receive-pack process has its own configuration.
    git(remote, "config", "receive.autogc", "false")
    git(tmp, "init", "-b", "main", repo)
    receipt(2, head="UNKNOWN")
    (repo/"Makefile").write_text("all:\n\t@touch MUST_NOT_RUN\n")
    (repo/"src").mkdir()
    (repo/"src/main.c").write_text("int main(void) {return 0;}\n")
    (repo/"link").symlink_to("Makefile")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "baseline")
    receipt(1, remote="FAIL")
    git(repo, "remote", "add", "origin", remote)
    receipt(1, remote_commit="FAIL")
    # Only the test fixture writes to its own disposable local bare repository.
    git(repo, "push", "-u", "origin", "main")
    receipt(0, revision="synchronized", unpushed="PASS")
    receipt(0, "--require", "Makefile", cwd=repo/"src", required_file="PASS")
    receipt(0, "--require", "src/main.c", required_file="PASS")
    receipt(1, "--require", "src", required_file="FAIL")
    receipt(1, "--require", "link", required_file="FAIL")
    group = ["Makefile", "src/main.c", "link", "missing"] * 16
    args = [part for path in group for part in ("--require", path)]
    batch = run(repo / "src", BIN, "receipt", "--json", *args)
    assert batch.returncode == 1
    checks = [c for c in json.loads(batch.stdout)["checks"] if c["id"] == "required_file"]
    assert [c["detail"] for c in checks] == group
    assert [c["status"] for c in checks] == ["PASS", "PASS", "FAIL", "FAIL"] * 16
    receipt(0, "--require", "src/main.c", cwd=repo/"src", required_file="PASS")
    git(repo, "remote", "add", "school", remote)
    git(repo, "push", "-u", "school", "main:refs/heads/handin/final")
    receipt(0, remote="school", target="refs/heads/handin/final", revision="synchronized")
    receipt(0, "--remote", "origin", target="refs/heads/main")
    git(repo, "branch", "--set-upstream-to=origin/main", "main")
    for key in ("remote.pushDefault", "branch.main.pushRemote"):
        git(repo, "config", key, "school")
        receipt(2, target="UNKNOWN")
        receipt(0, "--remote", "origin", revision="synchronized")
        git(repo, "config", "--unset", key)
    git(repo, "tag", "simple")
    git(repo, "push", "origin", "refs/tags/simple")
    receipt(0, "--tag", "simple", target="refs/tags/simple", revision="synchronized")
    receipt(1, "--require", "*.c", required_file="FAIL")
    receipt(2, "--offline", remote_commit="UNKNOWN")
    receipt(1, "--tag", "submission", remote_commit="FAIL")
    git(repo, "tag", "-a", "submission", "-m", "fixture")
    git(repo, "push", "origin", "refs/tags/submission")
    receipt(0, "--tag", "submission", revision="synchronized")
    blob = git(repo, "rev-parse", "HEAD:Makefile")
    git(repo, "tag", "blob", blob)
    git(repo, "push", "origin", "refs/tags/blob")
    receipt(2, "--tag", "blob", "--expect", blob, object="FAIL", expected_commit="FAIL",
            unpushed="UNKNOWN")
    pinned = git(repo, "rev-parse", "HEAD")
    receipt(0, "--tag", "submission", "--expect", pinned, expected_commit="PASS")
    receipt(1, "--expect", "b"*64, revision="synchronized", expected_commit="FAIL")
    git(repo, "remote", "add", "offline", tmp/MARKER)
    receipt(2, "--remote", "offline", remote_commit="UNKNOWN")
    plain = run(repo, BIN, "receipt", "--remote", "offline")
    assert plain.returncode == 2 and MARKER.encode() not in plain.stdout + plain.stderr
    for protocols in ("https", "", "filex:ssh"):
        env["GIT_ALLOW_PROTOCOL"] = protocols
        receipt(2, remote_commit="UNKNOWN")
    env["GIT_ALLOW_PROTOCOL"] = "file"
    git(repo, "config", "remote.origin.pushurl", tmp/"alternate.git")
    receipt(2, remote="UNKNOWN")
    git(repo, "config", "--unset", "remote.origin.pushurl")
    git(repo, "switch", "--detach")
    receipt(2, target="UNKNOWN")
    receipt(0, "--branch", "main", revision="synchronized")
    git(repo, "switch", "main")
    git(repo, "config", "filter.fixture.clean", "touch MUST_NOT_RUN")
    receipt(2, worktree="UNKNOWN")
    git(repo, "config", "--unset", "filter.fixture.clean")
    env["GIT_CONFIG_GLOBAL"] = str(tmp/"global.gitconfig")
    git(repo, "config", "--global", "filter.fixture.process", "touch MUST_NOT_RUN")
    receipt(2, worktree="UNKNOWN")
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    invalid = [("--require", path) for path in ("", "../bad", "/bad", "a//b", "a/./b", "a/")]
    invalid.extend([("--branch", "b", "--tag", "t"), ("--remote", "-bad"),
                    ("--tag",), ("--unknown",), ("--require", "Makefile") * 65])
    invalid.extend((opt, "--offline") for opt in ("--branch", "--tag", "--require"))
    invalid.append(("--require", "--json"))
    invalid.extend(("--expect", value) for value in ("HEAD", pinned[:12], "x"*40, "a"*65))
    invalid.append(("--expect", pinned, "--expect", pinned))
    for args in invalid:
        bad = run(repo, BIN, "receipt", "--json", *args)
        assert bad.returncode == 64 and not bad.stdout and bad.stderr, args
    (repo/'new"\nfile').write_text("local only")
    receipt(1, "--require", 'new"\nfile', untracked="WARNING", required_file="FAIL")
    (repo/"Makefile").write_text("edited\n")
    git(repo, "add", "Makefile")
    (repo/"Makefile").write_text("edited again\n")
    receipt(1, staged="WARNING", unstaged="WARNING")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "local")
    receipt(1, revision="ahead", unpushed="FAIL")
    grafts = repo/".git/info/grafts"
    head = git(repo, "rev-parse", "HEAD")
    grafts.write_text(git(repo, "rev-parse", "origin/main") + f" {head}\n{head}\n")
    receipt(1, revision="ahead", unpushed="FAIL")
    grafts.unlink()
    if os.geteuid():
        # Git skips an unreadable directory and exits 0. Root can read it.
        (repo/MARKER).mkdir()
        (repo/MARKER/"work").touch()
        before = run(repo, BIN, "receipt", "--json")
        (repo/MARKER).chmod(0)
        after = run(repo, BIN, "receipt", "--json")
        (repo/MARKER).chmod(0o700)
        assert before.returncode == 1 and after.returncode == 2
        assert MARKER.encode() not in after.stdout and not after.stderr
        states = {c["id"]: c["status"] for c in json.loads(after.stdout)["checks"]}
        assert states["worktree"] == "UNKNOWN" and "untracked" not in states
        (repo/MARKER/"work").unlink()
        (repo/MARKER).rmdir()
    git(tmp, "clone", remote, peer)
    (peer/"peer").write_text("remote change")
    git(peer, "add", "peer")
    git(peer, "commit", "-m", "remote")
    git(peer, "push", "origin", "main")
    receipt(2, object="UNKNOWN")
    receipt(2, "--expect", pinned, object="UNKNOWN", expected_commit="FAIL")
    receipt(2, "--expect", git(peer, "rev-parse", "HEAD"), expected_commit="SKIPPED")
    receipt(1, "--expect", pinned, cwd=peer, revision="synchronized", expected_commit="FAIL")
    git(repo, "fetch", "origin")
    receipt(1, revision="divergent", unpushed="FAIL")
    git(repo, "switch", "--detach", "submission")
    receipt(1, "--branch", "main", revision="behind", unpushed="PASS")
    assert not (repo/"MUST_NOT_RUN").exists()
    assert b"Academic acceptance" in run(peer, BIN, "receipt").stdout

    sha256 = tmp / "sha256"
    git(tmp, "init", "--object-format=sha256", "-b", "main", sha256)
    git(sha256, "commit", "--allow-empty", "-m", "fixture")
    git(tmp, "clone", "--bare", sha256, tmp / "sha256.git")
    git(sha256, "remote", "add", "origin", tmp / "sha256.git")
    full = git(sha256, "rev-parse", "HEAD")
    assert len(full) == 64
    receipt(0, "--expect", full, cwd=sha256, expected_commit="PASS")

    literal = tmp / "literal"
    git(tmp, "init", "-b", "main", literal)
    (literal / "*.c").write_text("/* fixture */\n")
    git(literal, "add", ".")
    git(literal, "commit", "-m", "literal asterisk")
    git(tmp, "clone", "--bare", literal, tmp / "literal.git")
    git(literal, "remote", "add", "origin", tmp / "literal.git")
    checks = receipt(0, "--require", "*.c", cwd=literal, required_file="PASS")
    assert checks["required_file"]["detail"] == "*.c"

    # A copied checkout can keep an absolute core.worktree naming the original.
    copy = tmp / "copy"
    shutil.copytree(literal, copy)
    git(copy, "config", "core.worktree", literal)
    (copy / "*.c").write_text("/* edited */\n")
    (copy / "sub").mkdir()
    (copy / "sub" / "new").touch()
    for cwd in (copy, copy / "sub"):
        checks = receipt(2, cwd=cwd, repository="UNKNOWN")
        assert set(checks) == {"repository"}
        assert checks["repository"]["detail"] == "Git worktree unavailable"
    # The original can contain the copy and ignore it.
    shutil.copytree(copy, literal / "backup")
    for checkout in (literal, literal / "backup"):
        (checkout / ".git" / "info" / "exclude").write_text("/backup/\n")
    receipt(0, cwd=literal, repository="literal", unstaged="PASS", untracked="PASS")
    receipt(2, cwd=literal / "backup", repository="UNKNOWN")
    git(copy, "config", "--unset", "core.worktree")
    receipt(1, cwd=copy / "sub", repository="copy", unstaged="WARNING", untracked="WARNING")

    # Index flags. The receipt helper also proves that the index stays identical.
    flags = tmp / "flags"
    git(tmp, "clone", tmp / "literal.git", flags)
    (flags / "nested").mkdir()
    edited = flags / "*.c"
    git(flags, "update-index", "--assume-unchanged", "*.c")
    receipt(2, cwd=flags, worktree="index flags may hide edits")
    edited.write_text("/* changed */\n")
    for cwd in (flags, flags / "nested"):
        checks = receipt(2, cwd=cwd, worktree="UNKNOWN")
        assert "unstaged" not in checks
    git(flags, "update-index", "--no-assume-unchanged", "*.c")
    receipt(1, cwd=flags, unstaged="WARNING")
    git(flags, "restore", "*.c")
    git(flags, "update-index", "--skip-worktree", "*.c")
    receipt(0, cwd=flags, unstaged="PASS")
    edited.write_text("/* changed */\n")
    for cwd in (flags, flags / "nested"):
        receipt(1, cwd=cwd, staged="PASS", unstaged="WARNING")
    edited.unlink()
    receipt(2, cwd=flags, worktree="index flags may hide edits")
    git(flags, "update-index", "--no-skip-worktree", "*.c")
    git(flags, "restore", "*.c")
    (flags / "outside").mkdir()
    (flags / "outside/file").write_text("base\n")
    git(flags, "add", "outside")
    git(flags, "commit", "-m", "outside")
    git(flags, "push", "origin", "main")
    git(flags, "sparse-checkout", "set", "--cone", "nested")
    assert not (flags / "outside/file").exists()
    receipt(0, cwd=flags, unstaged="PASS")
    (flags / "outside").mkdir()
    (flags / "outside/file").write_text("draft\n")
    receipt(1, cwd=flags, unstaged="WARNING")
    # Expanding a sparse index would write a tree object for the staged file.
    # The receipt helper also compares .git/objects.
    (flags / "outside/file").unlink()
    (flags / "outside").rmdir()
    git(flags, "sparse-checkout", "set", "--cone", "--sparse-index", "nested")
    assert "outside/" in git(flags, "ls-files", "--sparse").splitlines()
    receipt(0, cwd=flags, unstaged="PASS")
    (flags / "nested/new").write_text("new\n")
    git(flags, "add", "nested/new")
    receipt(1, cwd=flags, staged="WARNING", unstaged="PASS", untracked="PASS")
    (flags / "outside").mkdir()
    (flags / "outside/file").write_text("draft\n")
    receipt(2, cwd=flags, worktree="files outside the sparse checkout")

    # A submodule pointer belongs to the superproject, even with ignore = all.
    # Its files do not, and none of its filters or hooks can run.
    parent, module, ran = tmp / "parent", tmp / "parent/module", tmp / "SUBMODULE_RAN"
    git(tmp, "init", "-b", "main", parent)
    (parent / ".gitmodules").write_text(
        '[submodule "module"]\n\tpath = module\n\turl = ./module\n\tignore = all\n')
    git(parent, "add", ".gitmodules")
    git(parent, "commit", "-m", "base")
    git(tmp, "clone", "--bare", parent, tmp / "parent.git")
    git(parent, "remote", "add", "origin", tmp / "parent.git")
    git(tmp, "init", "-b", "main", module)
    (module / "file").write_text("one\n")
    (module / ".gitattributes").write_text("* filter=trap\n")
    git(module, "add", ".")
    git(module, "commit", "-m", "base")
    git(parent, "add", "--force", "module")
    receipt(1, cwd=parent, staged="WARNING", unstaged="PASS")
    git(parent, "commit", "-m", "module")
    git(parent, "push", "origin", "main")
    trap = tmp / "trap"
    trap.write_text(f"#!/bin/sh\ntouch '{ran}'\ncat\n")
    trap.chmod(0o700)
    (module / ".git/hooks").mkdir(exist_ok=True)
    (module / ".git/hooks/post-index-change").symlink_to(trap)
    git(module, "config", "filter.trap.clean", trap)
    (module / "file").write_text("two\n")
    git(module, "status")
    assert ran.exists(), "the submodule trap must work for this check to mean anything"
    ran.unlink()
    git(module, "config", "core.fsmonitor", trap)
    receipt(0, cwd=parent, staged="PASS", unstaged="PASS", untracked="PASS")
    git(module, "-c", "core.fsmonitor=false", "commit", "--allow-empty", "-m", "advance")
    receipt(1, cwd=parent, staged="PASS", unstaged="WARNING")
    git(parent, "add", "--force", "module")
    receipt(1, cwd=parent, staged="WARNING", unstaged="PASS")
    git(parent, "rm", "--cached", "--force", "module")
    receipt(1, cwd=parent, staged="WARNING", unstaged="PASS")
