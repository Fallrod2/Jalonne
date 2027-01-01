"""Black-box checks using only temporary local Git repositories."""
import json
import os
from pathlib import Path
import resource
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unicodedata

from fixture_files import contents, empty_template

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
    if "--bare" in args:  # A push starts maintenance in the server too.
        run(cwd, "git", "-C", args[-1], "config", "receive.autogc", "false").check_returncode()
    return p.stdout.decode().strip()


def snapshot():
    return contents(tmp, links=True)


def receipt(code, *args, cwd=None, **expected):
    before = snapshot()
    proc = run(cwd or repo, BIN, "receipt", "--json", *args)
    after = snapshot()
    if after != before:
        changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
        remote_files = sum(p.split("/")[0] == "remote.git" for p in changed)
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
               LC_ALL="C", GIT_CEILING_DIRECTORIES=str(tmp.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    env["GIT_TEMPLATE_DIR"] = empty_template(tmp)
    repo, remote, peer = tmp/"work", tmp/"remote.git", tmp/"other"
    for opts in ((), ("--help",), ("receipt", "--help")):
        help_result = run(tmp, BIN, *opts)
        assert help_result.returncode == 0, (opts, help_result.returncode)
        assert b"--offline" in help_result.stdout, opts
    receipt(2, cwd=tmp, repository="UNKNOWN")
    git(tmp, "init", "--bare", "-b", "main", remote)
    # The disposable receive-pack process has its own configuration.
    git(tmp, "init", "-b", "main", repo)
    receipt(2, head="UNKNOWN")
    (repo/"Makefile").write_text("all:\n\t@touch MUST_NOT_RUN\n")
    (repo/"src").mkdir()
    (repo/"src/main.c").write_text("int main(void) {return 0;}\n")
    (repo/"link").symlink_to("Makefile")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "baseline")
    # The failed check says what is missing, whatever other remotes exist.
    unset = " is not configured in this repository"
    receipt(1, remote="origin" + unset)
    receipt(1, "--offline", remote="FAIL")
    git(repo, "remote", "add", "upstream", tmp / MARKER)
    for args, name in (((), "origin"), (("--remote", "upstrem"), "upstrem")):
        checks = receipt(1, *args, remote=name + unset)
        assert checks["remote"]["status"] == "FAIL" and "remote_commit" not in checks
        plain = run(repo, BIN, "receipt", *args)
        assert plain.returncode == 1 and (name + unset).encode() in plain.stdout
        assert b"upstream" not in plain.stdout and MARKER.encode() not in plain.stdout
    git(repo, "remote", "remove", "upstream")
    git(repo, "remote", "add", "origin", remote)
    receipt(1, remote_commit="FAIL")
    receipt(1, "--require", "Makefile", remote_commit="FAIL", required_file="SKIPPED")
    # Only the test fixture writes to its own disposable local bare repository.
    git(repo, "push", "-u", "origin", "main")
    receipt(0, revision="synchronized", unpushed="PASS")
    # Git get-url echoes the name if the fetch address is missing, even with
    # insteadOf. A real same-name relative URL is not the absent-address case.
    (repo / "origin").symlink_to(remote, target_is_directory=True)
    with (repo / ".git/info/exclude").open("a") as excludes:
        excludes.write("\n/origin\n")
    git(repo, "config", "--unset", "remote.origin.url")
    no_address = "origin has no configured URL"
    for args in ((), ("--offline",)):
        checks = receipt(1, *args, remote=no_address)
        assert checks["remote"]["status"] == "FAIL"
        assert "local_remote" not in checks and "remote_commit" not in checks
    git(repo, "config", "url.https://example.invalid/.insteadOf", "origin")
    checks = receipt(1, "--offline", remote=no_address)
    assert "local_remote" not in checks and "remote_commit" not in checks
    git(repo, "config", "--unset", "url.https://example.invalid/.insteadOf")
    git(repo, "config", "remote.origin.url", "origin")
    receipt(0, remote="PASS", local_remote="SKIPPED", revision="synchronized")
    receipt(2, "--offline", remote="PASS", local_remote="SKIPPED", remote_commit="UNKNOWN")
    git(repo, "config", "remote.origin.url", str(remote))
    (repo / "origin").unlink()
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
    # An attached value is always a path. Both forms keep their order and share the limit.
    dashed = ["--x", "--offline", "-", "--sub/--json", "a=b", "=", "--require=x"]
    (repo / "--sub").mkdir()
    for name in dashed:
        (repo / name).write_text("fixture\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "dashed")
    git(repo, "push", "origin", "main")
    names = ["Makefile", *((dashed + ["--missing", "--sub", "Makefile"]) * 7)][:64]
    attached = [f"--require={name}" for name in names[1:]]
    for cwd in (repo, repo / "src"):
        proc = run(cwd, BIN, "receipt", "--json", "--require", names[0], *attached)
        assert proc.returncode == 1 and not proc.stderr, proc
        checks = [c for c in json.loads(proc.stdout)["checks"] if c["id"] == "required_file"]
        assert [(c["detail"], c["status"]) for c in checks] == [
            (name, "FAIL" if name in ("--missing", "--sub") else "PASS") for name in names]
    receipt(0, "--require=--x", required_file="PASS")
    receipt(2, "--require=--offline", "--offline", required_file="UNKNOWN")
    git(repo, "remote", "add", "school", remote)
    git(repo, "push", "-u", "school", "main:refs/heads/handin/final")
    receipt(0, remote="school", target="refs/heads/handin/final", revision="synchronized")
    receipt(0, "--remote", "origin", target="refs/heads/main")
    git(repo, "branch", "--set-upstream-to=origin/main", "main")
    for key in ("remote.pushDefault", "branch.main.pushRemote"):
        git(repo, "config", key, "school")
        receipt(2, target="push remote differs; choose with --remote")
        receipt(0, "--remote", "origin", revision="synchronized")
        git(repo, "config", "--unset", key)
    # Every unchosen target names its cause without echoing configured values.
    ambiguous = "ambiguous or unreadable Git configuration"
    # Only upstream merge refs stay ambiguous when repeated. An empty last
    # value of a single-valued key cannot be used.
    for key, added in (("branch.main.remote", ""), ("branch.main.merge", MARKER),
                       ("branch.main.pushRemote", ""), ("remote.pushDefault", "")):
        saved = run(repo, "git", "config", "--get-all", key).stdout.decode().split()
        git(repo, "config", "--add", key, added)
        receipt(2, target=ambiguous)
        git(repo, "config", "--unset-all", key)
        for value in saved:
            git(repo, "config", "--add", key, value)
    git(repo, "config", "branch.main.remote", "team/" + MARKER)
    receipt(2, target="unsupported configured remote name")
    git(repo, "config", "branch.main.remote", "origin")
    # A branch that tracks a local one names no remote. The advice must work.
    local = "upstream is a local branch; choose with --remote"
    git(repo, "branch", "feat", "--track", "main")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/feat")
    receipt(2, "--offline", target=local)
    receipt(0, "--branch", "main", remote="origin")  # main has its own remote.
    receipt(2, "--offline", "--remote", "origin", target="refs/heads/feat")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    receipt(2, "--branch", "feat", target=local)
    git(repo, "branch", "-D", "feat")
    git(repo, "config", "branch.main.merge", "refs/tags/" + MARKER)
    receipt(2, target="upstream is not a branch; use --branch or --tag")
    git(repo, "config", "branch.main.merge", "refs/heads/main")
    for option in ("--branch", "--tag"):
        receipt(2, option, "bad name", target="invalid branch or tag name")
    receipt(2, "--branch", "x" * 4096, target="invalid branch or tag name")
    git(repo, "symbolic-ref", "HEAD", "refs/remotes/origin/main")
    receipt(2, target="HEAD unavailable or not a local branch")
    git(repo, "symbolic-ref", "HEAD", "refs/heads/main")

    # A local value overrides a global one, as in Git. Both files are fixtures.
    shared = tmp / "global.gitconfig"
    env["GIT_CONFIG_GLOBAL"] = str(shared)
    for key in ("remote.pushDefault", "branch.main.pushRemote"):
        for global_value, local_value in (("school", "origin"), ("origin", "origin")):
            git(repo, "config", "--global", key, global_value)
            git(repo, "config", key, local_value)
            receipt(0, revision="synchronized")
        git(repo, "config", "--global", key, "origin")
        git(repo, "config", key, "school")
        receipt(2, target="UNKNOWN")
        git(repo, "config", "--global", "--unset", key)
        git(repo, "config", "--unset", key)
    for global_value in ("school", "origin"):
        git(repo, "config", "--global", "branch.main.remote", global_value)
        receipt(0, remote="origin", revision="synchronized")
    git(repo, "config", "branch.main.remote", "elsewhere")
    receipt(1, remote="elsewhere" + unset)
    git(repo, "config", "branch.main.remote", "origin")
    git(repo, "config", "--global", "--unset", "branch.main.remote")
    git(repo, "config", "--global", "branch.main.merge", "refs/heads/main")
    receipt(2, target="UNKNOWN")
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    shared.unlink()
    git(repo, "tag", "simple")
    git(repo, "push", "origin", "refs/tags/simple")
    receipt(0, "--tag", "simple", target="refs/tags/simple", revision="synchronized")
    receipt(1, "--require", "*.c", required_file="FAIL")
    receipt(2, "--offline", remote_commit="UNKNOWN")
    receipt(2, "--offline", "--require", "Makefile", required_file="UNKNOWN")
    receipt(1, "--tag", "submission", remote_commit="FAIL")
    # A forgotten push is a definite failure, not incomplete evidence.
    checks = receipt(1, "--tag", "submission", "--require", "missing", remote_commit="FAIL",
                     required_file="SKIPPED", unpushed="SKIPPED")
    assert checks["required_file"]["detail"] == "missing"
    # Incomplete evidence elsewhere still takes precedence over the missing ref.
    (repo/".git/info/attributes").write_text("* filter=fixture\n")
    git(repo, "config", "filter.fixture.clean", "cat")
    receipt(2, "--tag", "submission", "--require", "missing", worktree="UNKNOWN",
            remote_commit="FAIL", required_file="SKIPPED")
    (repo/".git/info/attributes").unlink()
    git(repo, "config", "--unset", "filter.fixture.clean")
    # A server that exits 2 is unavailable. Only Git's own exit 2 means an absent ref.
    broken = tmp / "broken-server" / "ssh"
    broken.parent.mkdir()
    broken.write_text("#!/bin/sh\nexit 2\n")
    broken.chmod(0o755)
    git(repo, "remote", "set-url", "origin", "ssh://fixture.invalid/x.git")
    saved = env["PATH"], env["GIT_ALLOW_PROTOCOL"]
    env.update(PATH=f"{broken.parent}{os.pathsep}{saved[0]}", GIT_ALLOW_PROTOCOL="ssh")
    receipt(2, "--tag", "submission", "--require", "missing", remote_commit="UNKNOWN",
            required_file="UNKNOWN")
    env["PATH"], env["GIT_ALLOW_PROTOCOL"] = saved
    git(repo, "remote", "set-url", "origin", remote)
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
    tag_object = git(repo, "rev-parse", "submission")
    assert tag_object != pinned
    receipt(1, "--tag", "submission", "--expect", tag_object, expected_commit="FAIL")
    hint = "ID is the advertised tag object; use remote_commit ID"
    checks = receipt(1, "--tag", "submission", "--expect", tag_object, remote_commit=pinned)
    assert checks["expected_commit"]["detail"] == hint
    # Only the advertised tag object gets the hint.
    checks = receipt(1, "--expect", tag_object, expected_commit="FAIL")
    assert checks["expected_commit"]["detail"] == "different advertised revision"
    receipt(1, "--expect", "b"*64, revision="synchronized", expected_commit="FAIL")
    git(repo, "remote", "add", "offline", tmp/MARKER)
    receipt(2, "--remote", "offline", remote_commit="UNKNOWN")
    receipt(2, "--remote", "offline", "--require", "Makefile", required_file="UNKNOWN")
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
    receipt(2, target="detached HEAD; use --branch or --tag")
    receipt(0, "--branch", "main", revision="synchronized")
    git(repo, "switch", "main")
    (repo/".git/info/attributes").write_text("* filter=fixture\n")
    git(repo, "config", "filter.fixture.clean", "touch MUST_NOT_RUN")
    receipt(2, worktree="UNKNOWN")
    git(repo, "config", "--unset", "filter.fixture.clean")
    env["GIT_CONFIG_GLOBAL"] = str(tmp/"global.gitconfig")
    git(repo, "config", "--global", "filter.fixture.process", "touch MUST_NOT_RUN")
    receipt(2, worktree="UNKNOWN")
    (repo/".git/info/attributes").unlink()
    receipt(0, staged="PASS", unstaged="PASS", untracked="PASS")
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
    # Each message names the option and the form, never the rejected value.
    conflict = "--{} conflicts with an earlier option; choose either --branch or --tag"
    path_form = ("--require needs a file path from the repository root, "
                 "without ./, .., // or a leading or final /")
    remote_form = "--remote needs a simple remote name such as origin, not a URL or path"
    oid_form = "--expect needs a full lowercase commit ID of 40 or 64 hexadecimal digits"
    refused = [(("--require", path), path_form) for path in
               (f"./{MARKER}", f"{MARKER}/", f"/{MARKER}", f"../{MARKER}", f"a//{MARKER}")]
    refused += [((f"--require={path}",), path_form) for path in
                (f"./{MARKER}", f"{MARKER}/", f"/{MARKER}", f"--{MARKER}/../x", f"--{MARKER}//x")]
    refused += [((f"{option}={value}", *rest), f"{option} needs a space before its value, not =")
                for option in ("--remote", "--branch", "--tag", "--spec", "--expect")
                for value in (MARKER, f"{MARKER}=x", "") for rest in ((), ("x",))]
    refused += [((f"{option}={MARKER}", "x"), "unknown option or unexpected value")
                for option in ("--offline", "--json", "--bran", "--branches", "--")]
    refused += [(("--require", "Makefile") * 64 + ("--require=--x",), "--require can be used at most 64 times"),
                (("--require=Makefile",) * 65, "--require can be used at most 64 times")]
    refused += [(("--remote", value), remote_form) for value in
                (f"https://{MARKER}@example.invalid/x.git", f"../{MARKER}", f"-{MARKER}")]
    refused += [(("--expect", value), oid_form) for value in
                (pinned[:7], pinned.upper(), "HEAD", MARKER)]
    options = ("--remote", "--branch", "--tag", "--require", "--spec", "--expect")
    refused += [((option, *value), f"{option} needs a value that does not start with --")
                for option in options for value in ((), ("--json",), (f"--{MARKER}",))]
    empty = "needs a value, but the value is empty (a shell variable may not be set)"
    refused += [((option, ""), f"{option} {empty}") for option in options]
    refused.append((("--require=",), f"--require {empty}"))
    refused += [((option, value, option, value), f"{option} can be used only once")
                for option in options if option != "--require"
                for value in (pinned if option == "--expect" else "name",)]
    refused += [(("--branch", MARKER, "--tag", MARKER), conflict.format("tag")),
                (("--tag", MARKER, "--branch", MARKER), conflict.format("branch")),
                (("--require", "Makefile") * 65, "--require can be used at most 64 times"),
                (("--help",), "use --help alone")]
    refused += [((value, "x"), "unknown option or unexpected value")
                for value in (MARKER, f"--{MARKER}", "-h", "")]
    for args, message in refused:
        bad = run(repo, BIN, "receipt", "--json", *args)
        assert bad.returncode == 64 and not bad.stdout, args
        assert bad.stderr.decode() == f"Invalid arguments: {message}. See j receipt --help.\n", args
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
    advice = "fetch the target ref shown above and run receipt again"
    checks = receipt(2, object="UNKNOWN", target="refs/heads/main")
    assert advice in checks["object"]["detail"]
    plain = run(repo, BIN, "receipt").stdout.decode()
    assert advice in plain and str(remote) not in plain
    receipt(2, "--require", "Makefile", object="UNKNOWN", required_file="UNKNOWN")
    receipt(2, "--expect", pinned, object="UNKNOWN", expected_commit="FAIL")
    receipt(2, "--expect", git(peer, "rev-parse", "HEAD"), expected_commit="SKIPPED")
    receipt(1, "--expect", pinned, cwd=peer, revision="synchronized", expected_commit="FAIL")
    # The advice works for a branch and for a tag moved to a commit on no branch.
    git(repo, "fetch", "origin", "refs/heads/main")
    assert "object" not in receipt(1, revision="divergent", unpushed="FAIL")
    git(peer, "switch", "--detach")
    git(peer, "commit", "--allow-empty", "-m", "moved")
    git(peer, "tag", "-a", "-f", "simple", "-m", "moved")
    git(peer, "push", "-f", "origin", "refs/tags/simple")
    git(peer, "switch", "main")
    git(repo, "fetch", "origin")
    checks = receipt(2, "--tag", "simple", object="UNKNOWN", target="refs/tags/simple")
    assert advice in checks["object"]["detail"]
    git(repo, "fetch", "origin", "refs/tags/simple")
    assert "object" not in receipt(1, "--tag", "simple", revision="divergent")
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
    # The longer object ID must not change how other branches are related.
    git(sha256, "push", "-u", "origin", "main")
    git(sha256, "switch", "-c", "ahead", "--track", "origin/main")
    receipt(0, cwd=sha256, revision="PASS")
    git(sha256, "commit", "--allow-empty", "-m", "unpushed")
    git(sha256, "switch", "main")
    receipt(1, cwd=sha256, revision="PASS", local_branch="WARNING")
    git(sha256, "branch", "-D", "ahead")

    # The tag in a clone can differ from the advertised one in either direction.
    server, author = tmp / "tags.git", tmp / "author"
    moved = "local tag is not the advertised revision"
    replace = ("compare both commits and do not force the tag on the server; if the server's "
               "tag is the one to submit, note the commit of your local tag, then replace only "
               "that copy with git fetch REMOTE '+refs/tags/NAME:refs/tags/NAME'")
    git(tmp, "init", "--bare", "-b", "main", server)
    git(tmp, "init", "--ref-format=files", "-b", "main", author)
    git(author, "remote", "add", "origin", server)
    git(author, "commit", "--allow-empty", "-m", "first")
    first = git(author, "rev-parse", "HEAD")
    kinds = {"light": (), "annotated": ("-a", "-m", "fixture")}
    for name, options in kinds.items():
        git(author, "tag", *options, name)
    git(author, "push", "-u", "origin", "main", "--tags")
    for name in kinds:
        git(tmp, "clone", server, tmp / f"mate-{name}")
    git(author, "switch", "-c", "fix")
    git(author, "commit", "--allow-empty", "-m", "second")
    git(author, "push", "origin", "fix")
    second = git(author, "rev-parse", "HEAD")
    git(author, "switch", "main")
    for name, options in kinds.items():
        checks = receipt(0, "--tag", name, cwd=author, revision="synchronized")
        assert "local_tag" not in checks
        # Another tag object or kind for the same commit is still the same revision.
        for same in kinds.values():
            git(author, "tag", "-f", *same, name, first)
            assert "local_tag" not in receipt(0, "--tag", name, cwd=author)

        # The new local tag is rejected, so the server keeps the old revision.
        git(author, "tag", "-f", *options, name, second)
        assert run(author, "git", "push", "origin", f"refs/tags/{name}").returncode == 1
        checks = receipt(1, "--tag", name, "--expect", first, cwd=author, local_tag="WARNING",
                         remote_commit=first, revision="synchronized", expected_commit="PASS")
        assert checks["local_tag"]["detail"] == moved
        assert checks["local_tag"]["hint"] == replace
        plain = run(author, BIN, "receipt", "--tag", name).stdout.decode()
        assert f"{moved}\n  hint: {replace}\n" in plain, plain
        assert "local_tag" not in receipt(0, cwd=author, revision="synchronized")
        checks = receipt(2, "--tag", name, "--offline", cwd=author, remote_commit="UNKNOWN")
        assert "local_tag" not in checks

        # A teammate moves the tag. The stale clone does not hold the new commit.
        mate = tmp / f"mate-{name}"
        git(author, "push", "-f", "origin", f"refs/tags/{name}")
        receipt(2, "--tag", name, cwd=mate, remote_commit=second, object="UNKNOWN",
                local_tag="WARNING")
        git(mate, "fetch", "--no-tags", "origin", "fix")
        receipt(1, "--tag", name, cwd=mate, revision="behind", local_tag="WARNING")
        git(mate, "switch", "--detach", second)
        checks = receipt(1, "--tag", name, cwd=mate, revision="synchronized",
                         local_tag="WARNING")
        assert checks["local_tag"]["hint"] == replace
        # Follow the hint, also with a branch of the same name. Only the local tag changes.
        old = git(mate, "rev-parse", f"refs/tags/{name}")
        git(mate, "branch", name, first)
        refs = git(server, "for-each-ref")
        assert run(mate, "git", "fetch", "--tags", "origin").returncode == 1
        assert run(mate, "git", "push", "origin", f"refs/tags/{name}").returncode == 1
        step = replace.partition(" with ")[2].replace("REMOTE", "origin").replace("NAME", name)
        git(mate, *shlex.split(step)[1:])
        assert "local_tag" not in receipt(0, "--tag", name, cwd=mate, revision="synchronized")
        assert git(server, "for-each-ref") == refs
        git(mate, "update-ref", f"refs/tags/{name}", old)  # The noted ID brings it back.
        receipt(1, "--tag", name, cwd=mate, local_tag="WARNING")
        git(mate, "branch", "-D", name)

        # An absent local tag adds nothing, even if a branch has its full name.
        git(mate, "tag", "-d", name)
        git(mate, "branch", f"refs/tags/{name}", first)
        assert "local_tag" not in receipt(0, "--tag", name, cwd=mate, revision="synchronized")
        git(mate, "fetch", "origin", f"refs/tags/{name}:refs/tags/{name}")
        assert "local_tag" not in receipt(0, "--tag", name, cwd=mate, revision="synchronized")

    # Local tag a prevents a/b from existing here, whatever the server holds.
    git(author, "push", "origin", f"{first}:refs/tags/group/one/two")
    git(author, "tag", "group")
    assert "local_tag" not in receipt(0, "--tag", "group/one/two", cwd=author)
    # The reverse: local tag deep/er makes deep a directory, not an unreadable tag.
    git(author, "push", "origin", f"{first}:refs/tags/deep")
    git(author, "tag", "deep/er", second)
    assert "local_tag" not in receipt(0, "--tag", "deep", cwd=author)
    # Present but unreadable is not absent.
    git(author, "push", "origin", f"{first}:refs/tags/dangling", f"{first}:refs/tags/damaged")
    git(author, "symbolic-ref", "refs/tags/dangling", "refs/tags/nowhere")
    (author / ".git/refs/tags/damaged").write_text(MARKER)
    for name in ("dangling", "damaged"):
        receipt(2, "--tag", name, cwd=author, revision="synchronized", local_tag="UNKNOWN")
    # A tag that is not on the server has nothing to be compared with.
    git(author, "tag", "forgotten", second)
    checks = receipt(1, "--tag", "forgotten", cwd=author, remote_commit="ref not advertised")
    assert "local_tag" not in checks

    # A plain push leaves tags behind, so say that one on HEAD was not checked.
    server, tagged = tmp / "tagged.git", tmp / "tagged"
    git(tmp, "init", "--bare", "-b", "main", server)
    git(tmp, "clone", server, tagged)
    git(tagged, "commit", "--allow-empty", "-m", "first")
    git(tagged, "tag", "older")
    git(tagged, "tag", "-a", "older-note", "-m", "note")
    git(tagged, "commit", "--allow-empty", "-m", "second")
    git(tagged, "push", "-u", "origin", "main")
    (tagged / ".git/blob").write_text("text")
    git(tagged, "tag", "text", git(tagged, "hash-object", "-w", ".git/blob"))
    head = git(tagged, "rev-parse", "HEAD")

    def on_head(status, *args, code=0, **expected):
        checks = receipt(code, *args, cwd=tagged, **expected)
        assert checks.get("head_tag", {}).get("status") == status, checks
        plain = run(tagged, BIN, "receipt", *args).stdout
        assert plain.count(b"head_tag") == (status is not None) and b"handin" not in plain
        return checks.get("head_tag", {}).get("detail")

    # A tag stays behind when a last fix follows it. HEAD has none here.
    behind = ("local tag on a recent commit, not on HEAD; "
              "if you submit a tag, run j receipt --tag NAME")
    assert on_head("SKIPPED", revision="synchronized") == behind
    unchecked = "local tag on HEAD not checked; run j receipt --tag NAME"
    for kind in ((), ("-a", "-m", "note")):
        git(tagged, "tag", *kind, "handin")
        assert on_head("SKIPPED", revision="synchronized") == unchecked
        if kind:  # A tag of a tag leads to HEAD as well.
            git(tagged, "tag", *kind, "handin-again", "handin")
        git(tagged, "tag", "-d", "handin")
    on_head("SKIPPED")
    many = "".join(f"create refs/tags/handin-{i:03} {head}\n" for i in range(300))
    sp.run(["git", "update-ref", "--stdin"], cwd=tagged, env=env, input=many.encode(), check=True)
    git(tagged, "pack-refs", "--all")
    on_head("SKIPPED", "--branch", "main")
    on_head("SKIPPED", "--offline", code=2)
    git(tagged, "switch", "--detach")
    on_head("SKIPPED", code=2, target="detached HEAD; use --branch or --tag")
    git(tagged, "switch", "main")
    # The row makes no claim about the server, and --tag replaces it with a check.
    git(tagged, "push", "origin", "handin-000")
    on_head("SKIPPED")
    for name, code in (("handin-000", 0), ("handin-001", 1)):
        assert "head_tag" not in receipt(code, "--tag", name, cwd=tagged)
    # A failed listing is not an absence of tags, but the branch is still fine.
    (tagged / ".git/refs/tags/damaged").write_text("1" * len(head) + "\n")
    assert on_head("SKIPPED", revision="synchronized") == "local tags unreadable"

    # Only a tag on one of the five commits before HEAD counts. Others are history.
    server, fixed = tmp / "fixed.git", tmp / "fixed"
    git(tmp, "init", "--bare", "-b", "main", server)
    git(tmp, "clone", server, fixed)
    git(fixed, "commit", "--allow-empty", "-m", "first")
    # Settings that hide tags from git log, or make it check signatures.
    git(fixed, "config", "log.excludeDecoration", "refs/tags/*")
    git(fixed, "config", "log.showSignature", "true")

    def late(expected, *args, code=0, cwd=fixed):
        row = receipt(code, *args, cwd=cwd).get("head_tag")
        assert row == (expected and {"id": "head_tag", "status": "SKIPPED",
                                     "detail": expected}), row

    git(fixed, "push", "-u", "origin", "main")
    late(None)
    git(fixed, "switch", "-c", "side")
    git(fixed, "commit", "--allow-empty", "-m", "side")
    git(fixed, "tag", "elsewhere")
    git(fixed, "switch", "main")
    late(None)  # That tag does not lead to an ancestor.
    for kind in ((), ("-a", "-m", "note")):
        git(fixed, "tag", *kind, "handin")
        late(unchecked)
        for step in range(1, 7):
            git(fixed, "commit", "--allow-empty", "-m", "fix")
            git(fixed, "push", "origin", "main")
            late(behind if step <= 5 else None)
            if step == 1:
                late(behind, "--offline", code=2)
                git(fixed, "tag", "now")
                late(unchecked)  # A tag on HEAD comes first.
                git(fixed, "tag", "-d", "now")
        git(fixed, "tag", "-d", "handin")
    # The cut commit of a shallow clone carries a mark of its own, but no tag.
    git(tmp, "clone", "--depth", "2", server.as_uri(), tmp / "cut")
    late(None, cwd=tmp / "cut")
    git(tmp / "cut", "tag", "handin", "HEAD~1")
    late(behind, cwd=tmp / "cut")
    # The number of Git processes and the size of a reply do not follow the tags.
    shim, calls, usual_path = tmp / "count/git", tmp / "calls", env["PATH"]
    shim.parent.mkdir()
    shim.write_text(f"#!/bin/sh\necho >>'{calls}'\nexec '{shutil.which('git')}' \"$@\"\n")
    shim.chmod(0o700)
    counts = []
    for amount in (1, 300):
        older = git(fixed, "rev-parse", "HEAD~1")
        many = "".join(f"update refs/tags/{amount}-{i} {older}\n" for i in range(amount))
        sp.run(["git", "update-ref", "--stdin"], cwd=fixed, env=env, input=many.encode(),
               check=True)
        calls.write_text("")
        env["PATH"] = f"{shim.parent}{os.pathsep}{usual_path}"
        assert behind.encode() in run(fixed, BIN, "receipt").stdout
        env["PATH"] = usual_path
        counts.append(len(calls.read_text().splitlines()))
    assert counts[0] == counts[1] > 0, counts

    # While HEAD is elsewhere, the local target branch can still hold unpushed work.
    server, away, mate = tmp / "branches.git", tmp / "away", tmp / "away-mate"
    git(tmp, "init", "--bare", "-b", "main", server)
    git(tmp, "clone", server, away)
    git(away, "commit", "--allow-empty", "-m", "first")
    git(away, "push", "-u", "origin", "main")
    git(tmp, "clone", server, mate)
    git(away, "commit", "--allow-empty", "-m", "work")

    def beside(code, status, *args, cwd=away, **expected):
        checks = receipt(code, *args, cwd=cwd, **expected)
        assert checks.get("local_branch", {}).get("status") == status, checks
        return checks.get("local_branch", {}).get("detail")

    on_target = ("--branch", "main")
    beside(1, None, revision="ahead")  # HEAD is on that branch, so unpushed covers it.
    missing = "local branch has commits absent from the target"
    git(away, "switch", "--detach", "origin/main")
    assert beside(1, "WARNING", *on_target, revision="synchronized", unpushed="PASS") == missing
    git(away, "switch", "-c", "review", "origin/main")
    beside(1, "WARNING", target="refs/heads/main", revision="synchronized")
    beside(2, None, "--offline")
    beside(1, None, "--branch", "review", remote_commit="ref not advertised")
    git(away, "switch", "main")
    env["GIT_SEQUENCE_EDITOR"] = "f() { echo break | cat - \"$1\" >todo && cat todo >\"$1\" && rm todo; }; f"
    git(away, "rebase", "-i", "origin/main")
    del env["GIT_SEQUENCE_EDITOR"]
    beside(1, "WARNING", *on_target, revision="synchronized", unpushed="PASS")
    git(away, "rebase", "--abort")
    # A teammate pushes. The branch diverges, but only a fetch can prove it.
    git(mate, "commit", "--allow-empty", "-m", "theirs")
    git(mate, "push", "origin", "main")
    git(away, "switch", "review")
    unclear = "insufficient history for the local branch"
    assert beside(2, "UNKNOWN", object="UNKNOWN") == unclear
    git(away, "fetch", "origin")
    git(away, "switch", "--detach", "origin/main")
    assert beside(1, "WARNING", *on_target, revision="synchronized") == missing
    # An older, equal or absent branch hides no work.
    for revision in ("origin/main~1", "origin/main"):
        git(away, "branch", "-f", "main", revision)
        beside(0, None, *on_target, revision="synchronized")
    git(away, "branch", "-D", "main")
    beside(0, None, *on_target, revision="synchronized")
    git(away, "symbolic-ref", "refs/heads/main", "refs/heads/nowhere")
    assert beside(2, "UNKNOWN", *on_target, revision="synchronized") == "local branch unreadable"
    git(away, "symbolic-ref", "--delete", "refs/heads/main")

    # Any other local branch with the same upstream can hold unpushed work too.
    git(away, "branch", "-D", "review")
    # Without cached refs, Git names no upstream. The advertised commit still counts.
    git(away, "config", "remote.origin.fetch", "+refs/heads/none:refs/remotes/origin/none")
    live = git(away, "rev-parse", "HEAD")
    git(away, "update-ref", "-d", "refs/remotes/origin/main")
    git(away, "switch", "-c", "topic/" + MARKER)

    def upstream(name, *values, remote="origin"):
        run(away, "git", "config", "--unset-all", f"branch.{name}.merge")
        for value in values:
            git(away, "config", "--add", f"branch.{name}.merge", "refs/heads/" + value)
        git(away, "config", f"branch.{name}.remote", remote)

    topic = "topic/" + MARKER
    upstream(topic, "main")
    beside(0, None, revision="synchronized")
    git(away, "commit", "--allow-empty", "-m", "more work")
    beside(1, None, revision="ahead")  # The current branch, covered by unpushed.
    git(away, "switch", "--detach", live)
    another = "another local branch that tracks the target has commits absent from it"
    assert beside(1, "WARNING", *on_target, revision="synchronized", unpushed="PASS") == another
    git(away, "switch", "-c", "clean", live)
    upstream("clean", "main")
    assert beside(1, "WARNING", revision="synchronized") == another
    trace = tmp / "branch-trace"
    trace.unlink(missing_ok=True)
    env["GIT_TRACE2_EVENT"] = str(trace)
    assert run(away, BIN, "receipt").returncode == 1
    few = trace.read_text().count('"event":"start"')
    trace.unlink()
    del env["GIT_TRACE2_EVENT"]
    # Another target, remote or several branches change neither rows nor Git calls.
    for name, remote in (("other", "origin"), ("main", "."), ("main", "school")):
        upstream(topic, name, remote=remote)
        beside(0, None, revision="synchronized")
    upstream(topic, "other", "main")
    beside(1, "WARNING", revision="synchronized")
    upstream(topic, "main")
    for i in range(20):
        git(away, "branch", "--no-track", f"extra-{i}", live + "~1")
        upstream(f"extra-{i}", "main")
    env["GIT_TRACE2_EVENT"] = str(trace)
    assert run(away, BIN, "receipt").returncode == 1
    assert trace.read_text().count('"event":"start"') == few
    trace.unlink()
    del env["GIT_TRACE2_EVENT"]
    # Work grows with the settings, not with branches times settings.
    many = tmp / "many-branches"
    git(tmp, "clone", server, many)
    base = git(many, "rev-parse", "HEAD")
    work = git(many, "commit-tree", base + "^{tree}", "-p", base, "-m", "work")
    names = [f"b{i:05}" for i in range(9000)]
    (many / ".git/packed-refs").write_text("# pack-refs with: peeled fully-peeled sorted \n" + "".join(
        f"{work if name == names[-1] else base} refs/heads/{name}\n" for name in names))
    with (many / ".git/config").open("a") as config:
        for name in reversed(names):
            config.write(f'[branch "{name}"]\nremote=origin\nmerge=refs/heads/main\n')

    def cpu(code, status):
        used = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
        beside(code, status, cwd=many, revision="synchronized")
        return resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - used

    tracking = cpu(1, "WARNING")
    settings = many / ".git/config"
    text = settings.read_text()  # The same work for Git, without any candidate.
    settings.write_text(text.replace("merge=refs/heads/main", "merge=refs/heads/none"))
    control = cpu(0, None)
    assert tracking < 2 * control + 1, (tracking, control)
    # A settings section without its branch, and older branches, hide no work.
    tip = git(away, "rev-parse", topic)
    git(away, "update-ref", "-d", "refs/heads/" + topic)
    beside(0, None, revision="synchronized")
    # Divergence counts. An unreadable tip is not an older one.
    apart = git(away, "commit-tree", live + "^{tree}", "-p", live + "~1", "-m", "apart")
    git(away, "branch", "--no-track", topic, apart)
    assert beside(1, "WARNING", revision="synchronized") == another
    loose = away / ".git/objects" / apart[:2] / apart[2:]
    loose.rename(away / ".git/hidden")
    assert beside(2, "UNKNOWN", revision="synchronized") == "other local branches unreadable"
    # Proven unpushed work wins over the unreadable branch.
    git(away, "branch", "-f", "extra-0", tip)
    beside(1, "WARNING", revision="synchronized")
    (away / ".git/hidden").rename(loose)
    git(away, "branch", "-f", "extra-0", live)
    git(away, "branch", "-f", topic, live)

    # Git skips an unreadable ref. It matters only if that branch tracks the target.
    broken = away / ".git/refs/heads/broken"
    broken.write_text("damaged\n")
    beside(0, None, revision="synchronized")
    upstream("broken", "main")
    assert beside(2, "UNKNOWN", revision="synchronized") == "other local branches unreadable"
    broken.unlink()

    # Cut history cannot tell an older branch from unpushed work.
    shallow = tmp / "away-shallow"
    git(tmp, "clone", "--depth=1", server.as_uri(), shallow)
    git(mate, "commit", "--allow-empty", "-m", "more")
    git(mate, "push", "origin", "main")
    git(shallow, "fetch", "--depth=1", "origin")
    git(shallow, "switch", "--detach", "origin/main")
    assert beside(2, "UNKNOWN", *on_target, cwd=shallow, revision="synchronized") == unclear
    git(shallow, "branch", "-m", "main", "older")
    git(shallow, "config", "branch.older.remote", "origin")
    assert beside(2, "UNKNOWN", *on_target, cwd=shallow, revision="synchronized") == \
        "insufficient history for another local branch"
    # The advertised commit is not here yet, so nothing can be compared.
    git(away, "branch", "-f", topic, tip)
    assert beside(2, "UNKNOWN", object="UNKNOWN") == "insufficient history for another local branch"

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

    # A remote that shares the inspected refs says nothing about a submission.
    bare, own, linked = tmp / "r.git", tmp / "own", tmp / "linked"
    git(tmp, "init", "--bare", "-b", "main", bare)
    git(tmp, "init", "-b", "main", own)
    (own / "sub").mkdir()
    (own / "sub/file").write_text("fixture\n")
    git(own, "add", ".")
    git(own, "commit", "-m", "baseline")
    git(own, "remote", "add", "origin", "../r.git")
    git(own, "push", "-u", "origin", "main")
    git(own, "worktree", "add", "-b", "side", linked)
    git(linked, "push", "origin", "side")
    git(own, "bundle", "create", tmp / "own.bundle", "main")
    (tmp / "alias").symlink_to("own")
    (tmp / "bare-alias").symlink_to("r.git")
    (tmp / "gitfile").write_text(f"gitdir: {own}/.git\n")
    (tmp / "relative-gitfile").write_text("gitdir: own/.git\n")
    # Git prefers the exact bare path over the .git suffix of the inspected clone.
    git(tmp, "clone", "--bare", own, tmp / "pair")
    (tmp / "pair.git").symlink_to("own")

    def origin(url):
        git(own, "config", "remote.origin.url", url)

    for url in ("../r.git", "../r", "../r.git/", bare, f"file://{bare}", f"file://{tmp}/%72.git",
                "../bare-alias", "~/r.git", "../pair"):
        origin(url)
        receipt(0, cwd=own, remote="PASS", revision="synchronized")
    origin("../own.bundle")
    receipt(2, cwd=own, remote="bundle cannot receive pushes", revision="SKIPPED")
    origin("../r.git")
    receipt(0, cwd=own / "sub", remote="PASS", revision="synchronized")
    receipt(0, cwd=tmp / "alias", remote="PASS", revision="synchronized")
    receipt(0, cwd=linked, remote="PASS", revision="synchronized")

    git(own, "commit", "--allow-empty", "-m", "unpushed")
    receipt(1, cwd=own, revision="ahead", unpushed="FAIL")
    same = "remote is the inspected repository"
    for url in (".", "./", ".git", own, f"{own}/", "../own", "../alias", "~/own", linked,
                f"{linked}/.git", own / ".git/worktrees/linked", "../gitfile",
                "../relative-gitfile", f"file://{own}", f"file://{own}/.git",
                f"file://localhost{own}", f"file://{tmp}/%6fwn", f"file://{tmp}/alias"):
        origin(url)
        # Relative URLs start at the top level. Both worktrees are siblings.
        for cwd in (own, own / "sub", linked) if url in (".", "../own", own) else (own,):
            checks = receipt(2, cwd=cwd, remote="UNKNOWN", revision="SKIPPED")
            assert checks["remote"]["detail"] == same
            assert "git remote -v" in checks["remote"]["hint"], checks["remote"]
            assert "remote_commit" not in checks and checks["unpushed"]["status"] == "SKIPPED"
            plain = run(cwd, BIN, "receipt")
            assert plain.returncode == 2 and str(tmp).encode() not in plain.stdout + plain.stderr
            assert b"git remote -v" in plain.stdout, plain.stdout
    receipt(2, "--offline", cwd=own, remote=same)

    # insteadOf can hide either kind of destination behind a hosted URL.
    origin(f"https://example.invalid/{MARKER}")
    for target, code in ((own, 2), (bare, 1)):
        key = f"url.{target}.insteadOf"
        git(own, "config", key, f"https://example.invalid/{MARKER}")
        checks = receipt(code, cwd=own, remote="UNKNOWN" if code == 2 else "PASS")
        assert ("local_remote" in checks) == (code == 1)
        git(own, "config", "--unset", key)

    # The remote can be a copy on this disk or a network share. Only say it is a path.
    on_disk = "local path, may not be the submission server"
    for url in (bare, "../r.git", f"file://{bare}"):
        origin(url)
        receipt(1, cwd=own, remote="PASS", local_remote=on_disk, unpushed="FAIL")
        receipt(2, "--offline", cwd=own, local_remote="SKIPPED")
        assert str(tmp).encode() not in run(own, BIN, "receipt").stdout
    origin("../absent/host:r.git")  # A slash before the colon makes this a path.
    receipt(2, "--offline", cwd=own, local_remote=on_disk)
    git(own, "config", "url.ssh://example.invalid/.insteadOf", f"{tmp}/")
    for url in (bare, "git@example.invalid:r.git", "example.invalid:/srv/r.git",
                "ssh://example.invalid/r.git", "https://example.invalid/r.git"):
        origin(url)
        assert "local_remote" not in receipt(2, "--offline", cwd=own, remote="PASS")
    git(own, "config", "--unset", "url.ssh://example.invalid/.insteadOf")

    # A pushInsteadOf rule separates the addresses. A second remote with the push
    # address, as documented, can be checked.
    origin(f"https://example.invalid/{MARKER}/r.git")
    git(own, "config", f"url.{tmp}/.pushInsteadOf", f"https://example.invalid/{MARKER}/")
    split = receipt(2, cwd=own, remote="multiple or different fetch and push URLs")
    assert split["remote"]["status"] == "UNKNOWN" and "remote_commit" not in split
    assert "second remote" in split["remote"]["hint"]
    git(own, "remote", "add", "handin", git(own, "remote", "get-url", "--push", "origin"))
    pushed = receipt(1, "--remote", "handin", "--branch", "main", cwd=own, remote="PASS",
                     revision="ahead")
    assert "hint" not in pushed["remote"]
    git(own, "remote", "remove", "handin")
    git(own, "config", "--unset", f"url.{tmp}/.pushInsteadOf")

    # Git would resolve a relative URL from the caller's directory outside the
    # worktree. Receipt never describes a worktree from there.
    (tmp / "elsewhere/deep").mkdir(parents=True)
    env.update(GIT_DIR=str(own / ".git"), GIT_WORK_TREE=str(own))
    for url, relative, code in (("../../own", "../own", 2), ("../../r.git", "../r.git", 1)):
        origin(url)
        assert set(receipt(2, cwd=tmp / "elsewhere/deep", repository="UNKNOWN")) == {"repository"}
        origin(relative)
        receipt(code, cwd=own / "sub", remote="UNKNOWN" if code == 2 else "PASS")
    del env["GIT_DIR"], env["GIT_WORK_TREE"]

    # upload-pack ignores a missing work tree, so identity must ignore it too.
    origin(own)
    git(own, "config", "core.worktree", "../../absent")
    receipt(2, cwd=linked, remote=same)
    git(linked, "config", "--unset", "core.worktree")
    git(tmp, "clone", own, tmp / "moved")
    git(tmp / "moved", "config", "core.worktree", "../../absent")
    origin("../moved")
    receipt(0, cwd=own, remote="PASS", revision="synchronized")

    # A relative inherited work tree does not resolve from the remote directory.
    origin(bare)
    env.update(GIT_DIR="../../own/.git", GIT_WORK_TREE="../../own")
    receipt(1, cwd=own / "sub", remote="PASS", revision="ahead")
    del env["GIT_DIR"], env["GIT_WORK_TREE"]

    # upload-pack also drops an inherited common directory.
    env["GIT_COMMON_DIR"] = str(own / ".git")
    receipt(1, cwd=own, remote="PASS", revision="ahead")
    origin(own)
    receipt(2, cwd=own, remote=same)
    del env["GIT_COMMON_DIR"]

    # A new-workdir checkout has its own .git but shares refs and objects.
    workdir = tmp / "workdir"
    (workdir / ".git").mkdir(parents=True)
    for name in ("config", "objects", "refs", "packed-refs"):
        (workdir / ".git" / name).symlink_to(own / ".git" / name)
    shutil.copy(own / ".git/HEAD", workdir / ".git/HEAD")
    git(workdir, "reset", "--hard")
    for url, cwd in ((workdir, own), (own, workdir)):
        origin(url)
        receipt(2, cwd=cwd, remote=same)

    # A gitfile without a target cannot be identified.
    (tmp / "dangling").write_text(f"gitdir: {tmp}/absent\n")
    origin(tmp / "dangling")
    receipt(2, cwd=own, remote="local remote unverified")

    # Damaged tree replies never decide whether a path exists.
    spec = tmp / "tree.rules"
    spec.write_text("jarvis-spec 1\nrequire Makefile\nrequire missing\n")
    wrapper = tmp / "wrapper"
    wrapper.mkdir()
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        "    *\" ls-tree \"*) exec cat \"$TREE_REPLY\" ;;\n"
        "esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (wrapper / "git").chmod(0o700)
    reply = tmp / "reply"
    env["TREE_REPLY"] = str(reply)
    path = env["PATH"]
    (sha256 / "Makefile").write_text("all:\n")
    git(sha256, "add", ".")
    git(sha256, "commit", "-m", "tree")
    git(sha256, "push", "origin", "main")
    for cwd, width in ((peer, 40), (sha256, 64)):
        oid = "a" * width
        good = f"100644 blob {oid}\tMakefile\0"
        damaged = [f"100644 blob {bad}\tMakefile\0" for bad in
                   ("bad", "", "a" * (width - 1), "a" * (width + 1), "a" * (104 - width),
                    "A" * width, "g" * width)]
        damaged += [f"{kind} {oid}\tMakefile\0" for kind in
                    ("100600 blob", "100644 tree", "040000 blob", "100644  blob")]
        damaged += ["garbage-garbage\tMakefile\0", good[:-1], good + "\0",
                    f"100644 blob {oid}\t\0", f"100644 blob {oid}\0",
                    good + f"100644 blob {oid}\tmiss"]
        # The first two rows come from --require and the last two from --spec.
        for data in (None, good, *damaged):
            env["PATH"] = path if data is None else f"{wrapper}{os.pathsep}{path}"
            reply.write_text(data or "")
            proc = run(cwd, BIN, "receipt", "--json", "--require", "Makefile",
                       "--require", "missing", "--spec", spec)
            rows = [c["status"] for c in json.loads(proc.stdout)["checks"]
                    if c["id"] == "required_file"]
            expected = (2, ["UNKNOWN"] * 4) if data in damaged else (1, ["PASS", "FAIL"] * 2)
            assert (proc.returncode, rows) == expected, (data, proc.returncode, rows)
    env["PATH"] = path
    print("ok malformed tree records")

    # A bundle is readable like a repository but can never receive a push.
    bundled, bundle = tmp / "bundled", tmp / (MARKER + ".bundle")
    git(literal, "bundle", "create", bundle, "HEAD", "main")
    git(tmp, "clone", bundle, bundled)
    (bundled / "sub").mkdir()
    refused = "bundle cannot receive pushes"
    for url in (str(bundle), "../" + bundle.name):
        git(bundled, "remote", "set-url", "origin", url)
        for cwd in (bundled, bundled / "sub"):
            checks = receipt(2, cwd=cwd, remote=refused, revision="SKIPPED")
            assert checks["remote"]["status"] == "UNKNOWN" and "remote_commit" not in checks
        receipt(2, "--offline", cwd=bundled, remote=refused)
    plain = run(bundled, BIN, "receipt")
    assert plain.returncode == 2 and MARKER.encode() not in plain.stdout + plain.stderr
    # Explicit variables do not change where a relative bundle starts.
    env.update(GIT_DIR=str(bundled / ".git"), GIT_WORK_TREE=str(bundled))
    git(bundled, "remote", "set-url", "origin", "../" + bundle.name)
    receipt(2, cwd=bundled / "sub", remote=refused, revision="SKIPPED")
    receipt(2, cwd=tmp / "elsewhere/deep", repository="UNKNOWN")
    del env["GIT_DIR"], env["GIT_WORK_TREE"]
    # Git itself cannot read a bundle through file://.
    git(bundled, "remote", "set-url", "origin", bundle.as_uri())
    receipt(2, cwd=bundled, remote_commit="remote unavailable")
    # A gitfile is a regular file that still accepts pushes to its repository.
    pointer = tmp / "pointer"
    pointer.write_text(f"gitdir: {tmp / 'literal.git'}\n")
    git(bundled, "remote", "set-url", "origin", pointer)
    git(bundled, "push", "origin", "main")
    receipt(0, cwd=bundled, remote="origin", revision="synchronized")

    # Gitlinks in the advertised tree are reported, never entered or fetched.
    links = tmp / "links"
    git(tmp, "init", "-b", "main", links)
    (links / "file").write_text("fixture\n")
    git(links, "add", ".")
    git(links, "commit", "-m", "plain")
    git(tmp, "init", "--bare", "-b", "main", tmp / "links.git")
    git(links, "remote", "add", "origin", tmp / "links.git")
    git(links, "push", "-u", "origin", "main")
    plain_commit = git(links, "rev-parse", "HEAD")
    checks = receipt(0, cwd=links, submodule_links="SKIPPED")
    assert checks["submodule_links"]["detail"] == "none in target commit"
    assert "embedded_repos" not in checks
    # A nested gitlink with no .gitmodules and no remote of its own.
    git(links, "update-index", "--add", "--cacheinfo", f"160000,{plain_commit},dir/module")
    git(links, "commit", "-m", "gitlink")
    # The unpushed local gitlink does not describe the advertised commit.
    checks = receipt(1, cwd=links, revision="ahead")
    assert checks["submodule_links"]["detail"] == "none in target commit"
    assert "embedded_repos" not in checks
    git(links, "push", "origin", "main")
    (links / "dir/module").mkdir(parents=True)
    present = "present in target commit; contents not verified"
    checks = receipt(1, cwd=links, submodule_links="SKIPPED", embedded_repos="WARNING")
    assert checks["embedded_repos"]["detail"] == "embedded Git repository; files not in the submission"
    assert checks["submodule_links"]["detail"] == present
    assert checks["submodules"]["detail"] == "not inspected"
    assert present.encode() in run(links, BIN, "receipt").stdout
    for code, args in ((2, ("--offline",)), (1, ("--branch", "absent"))):
        checks = receipt(code, *args, cwd=links, submodule_links="SKIPPED")
        assert checks["submodule_links"]["detail"] == "target tree not listed"
        assert "embedded_repos" not in checks

    # Only a usable entry in the advertised .gitmodules lets a clone fetch a link.
    def declare(text, *paths):
        (links / ".gitmodules").unlink(missing_ok=True)  # Git can refuse a malformed one.
        (links / "modules").write_text(text)
        blob = git(links, "hash-object", "-w", "modules")
        (links / "modules").unlink()
        git(links, "read-tree", plain_commit)
        for path in paths:
            git(links, "update-index", "--add", "--cacheinfo", f"160000,{plain_commit},{path}")
        git(links, "update-index", "--add", "--cacheinfo", f"100644,{blob},.gitmodules")
        git(links, "commit", "--allow-empty", "-m", "declare")
        git(links, "push", "origin", "main")
        git(links, "checkout", "--", ".gitmodules")
        for path in paths:  # As in a clone. A missing directory is a local deletion.
            (links / path).mkdir(parents=True, exist_ok=True)

    def entry(path, url="https://example.invalid/module.git"):
        return f'[submodule "{path}"]\n\tpath = {path}\n\turl = {url}\n'

    def embedded(code, status):
        checks = receipt(code, cwd=links, submodule_links=present)
        assert checks.get("embedded_repos", {}).get("status") == status, checks
        return checks.get("embedded_repos", {}).get("detail")

    module, many = entry("dir/module"), [f"many/{i}" for i in range(20)]
    outside = "".join(entry(path) for path in ("../up", "/root", "a//b", "dir/"))
    ignored_name = entry("root").replace('"root"', '"../root"')
    for text, paths, status in (
            (module, ["dir/module"], None),
            (outside + module, ["dir/module"], None),
            ("".join(map(entry, many)), many, None),
            ("".join(map(entry, many[1:])), many, "WARNING"),
            (module, ["dir/module", "root"], "WARNING"),
            (entry("root"), ["root/module"], "WARNING"),
            ("", ["root"], "WARNING"),
            ('[submodule "root"]\n\tpath = root\n', ["root"], "WARNING"),
            (entry("root", ""), ["root"], "WARNING"),
            (entry("root", "-x"), ["root"], "WARNING"),
            (entry("root") + "\tpath = other\n", ["root"], "WARNING"),
            (entry("root") + "\tupdate\n", ["root"], "WARNING"),
            (ignored_name, ["root"], "WARNING"),
            # Of several names for one path, the last that Git accepts counts.
            (entry("root") + ignored_name, ["root"], None),
            ('[submodule "z"]\n\tpath = root\n' + entry("root"), ["root"], None),
            (entry("root") + '[submodule "a"]\n\tpath = root\n', ["root"], "WARNING")):
        declare(text, *paths)
        embedded(1 if status else 0, status)
    # A declared url can lead only to this machine. Git resolves a relative one from
    # the remote. No push puts a repository at ./ inside this one.
    def leads(code, status, *args):
        checks = receipt(code, *args, cwd=links, submodule_links=present)
        row = checks.get("local_submodules", {})
        assert row.get("status") == status and "embedded_repos" not in checks, checks
        assert row.get("detail") in (None, "submodule url leads to a local path or inside this repository")

    inside = (f"././{MARKER}",)
    beside_remote = (f"../{MARKER}.git", f"./../{MARKER}.git")
    on_machine = (f"/srv/{MARKER}", f"file:///srv/{MARKER}", MARKER, f"dir/{MARKER}:lib",
                  f"C:/{MARKER}", f"d:\\\\{MARKER}")
    hosted = (f"https://example.invalid/{MARKER}", f"git@example.invalid:{MARKER}/lib.git", f"c:{MARKER}/lib")
    server_url = tmp / "links.git"
    stand_in = tmp / "network-git"
    stand_in.mkdir()
    (stand_in / "git").write_text(
        "#!/bin/sh\nfor arg in \"$@\"; do\n"
        f"[ \"$arg\" != ls-remote ] || exec '{shutil.which('git')}' ls-remote '{server_url}' refs/heads/main\n"
        f"done\nexec '{shutil.which('git')}' \"$@\"\n")
    (stand_in / "git").chmod(0o700)
    plain_path = env["PATH"]
    networks = f"https://example.invalid/me/{MARKER}.git", f"git@example.invalid:{MARKER}.git"
    for urls, on_disk_status, network_status in (
            (inside, "WARNING", "WARNING"), (beside_remote, "WARNING", None),
            (on_machine, "WARNING", "WARNING"), (hosted, None, None)):
        for url in urls:
            declare(entry("root", url), "root")
            leads(1 if on_disk_status else 0, on_disk_status)
            env["PATH"] = f"{stand_in}{os.pathsep}{plain_path}"
            for network in networks if url in beside_remote else networks[:1]:
                git(links, "config", "remote.origin.url", network)
                leads(1 if network_status else 0, network_status)
            env["PATH"] = plain_path
            git(links, "config", "remote.origin.url", server_url)
    # Rewriting on this machine does not travel with the submission.
    key = f"url.{tmp}/.insteadOf"
    declare(entry("root", "https://example.invalid/lib"), "root")
    git(links, "config", key, "https://example.invalid/")
    leads(0, None)
    git(links, "config", "--unset", key)
    # Only recorded links count, and one local url among many is enough.
    declare(module + entry("absent", "/srv/lib"), "dir/module")
    leads(0, None)
    declare("".join(map(entry, many[:-1])) + entry(many[-1], "/srv/lib"), *many)
    leads(1, "WARNING")
    declare(entry("root", "/srv/lib"), "root", "undeclared")
    checks = receipt(1, cwd=links, embedded_repos="WARNING", local_submodules="WARNING")
    # The hints describe the advertised commit, also when HEAD has none of this.
    target, wanted = checks["remote_commit"]["detail"], {
        "embedded_repos": "with the remote_commit ID, find mode 160000 with git ls-tree -r --full-tree ID",
        "local_submodules": "with the remote_commit ID, review the urls in git show ID:.gitmodules"}
    git(links, "checkout", "--detach", plain_commit)
    checks = receipt(1, "--remote", "origin", "--branch", "main", cwd=links,
                     embedded_repos="WARNING", local_submodules="WARNING")
    plain = run(links, BIN, "receipt", "--remote", "origin", "--branch", "main").stdout.decode()
    for name, hint in wanted.items():
        assert checks[name]["hint"] == hint and f"  hint: {hint}\n" in plain, checks[name]
        command = hint[hint.index("git "):].replace("ID", target).split()
        shown = git(links, *command[1:])
        assert ("/srv/lib" if name == "local_submodules" else "\tundeclared") in shown, shown
    git(links, "checkout", "main")
    # Local edits to .gitmodules cannot declare what the commit does not.
    (links / ".gitmodules").write_text(entry("root"))
    assert receipt(1, cwd=links, embedded_repos="WARNING")["unstaged"]["status"] == "WARNING"
    unread = ".gitmodules of the target commit unreadable"
    declare("[submodule\n", "root")
    assert embedded(2, "UNKNOWN") == unread
    declare(module, "dir/module")
    blob = git(links, "rev-parse", "HEAD:.gitmodules")
    loose = links / ".git/objects" / blob[:2] / blob[2:]
    loose.rename(links / ".git/hidden")
    assert embedded(2, "UNKNOWN") == unread
    (links / ".git/hidden").rename(loose)
    # Git refuses a .gitmodules recorded as a symbolic link, whatever its text.
    declare(entry("root"), "root")
    blob = git(links, "rev-parse", "HEAD:.gitmodules")
    (links / "tree").write_text(f"120000 blob {blob}\t.gitmodules\n160000 commit {plain_commit}\troot\n")
    with (links / "tree").open("rb") as records:
        tree = sp.run(["git", "mktree", "--missing"], cwd=links, env=env, stdin=records,
                      capture_output=True, check=True).stdout.decode().strip()
    (links / "tree").unlink()
    git(links, "push", "origin", git(links, "commit-tree", tree, "-m", "link") + ":refs/heads/odd")
    receipt(1, "--branch", "odd", cwd=links, embedded_repos="WARNING")

    # A listing far above the 1 MiB reply limit gives the same result as a small
    # commit. Only the recursive listing is synthetic, so no large fixture exists.
    declare(module, "dir/module")
    huge = tmp / "huge"
    huge.mkdir()
    (huge / "list.py").write_text(
        "import os, signal, sys\n"
        "first, last, end = os.environ['HUGE'].split(',')\n"
        "link = f'160000 commit {\"a\" * 40}\\tdir/module\\0'\n"
        "out = sys.stdout\n"
        "out.write(link * int(first))\n"
        "for i in range(160000):\n"
        "    out.write(f'100644 blob {\"b\" * 40}\\tfiles/{i:06}\\0')\n"
        "out.write(link * int(last))\n"
        "if end == 'cut':\n"
        "    out.write(link[:-1])\n"
        "out.flush()\n"
        "if end == 'killed':\n"
        "    os.kill(os.getpid(), signal.SIGKILL)\n"
        "sys.exit(end == 'failed')\n")
    (huge / "git").write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        f"    *\" ls-tree -r \"*) exec '{sys.executable}' '{huge}/list.py' ;;\n"
        "esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (huge / "git").chmod(0o700)
    path = env["PATH"]

    def listed(code, reply):
        env.update(PATH=f"{huge}{os.pathsep}{path}", HUGE=reply)
        checks = receipt(code, cwd=links)
        env["PATH"] = path
        row = checks.get("embedded_repos", {})
        return checks["submodule_links"]["detail"], row.get("status"), row.get("detail")

    absent = "none in target commit"
    assert listed(0, "0,0,complete") == (absent, None, None)
    assert listed(0, "0,1,complete") == (present, None, None)
    # The listing now has one link more than the declarations of the commit.
    undeclared = "embedded Git repository; files not in the submission"
    assert listed(1, "1,1,complete") == (present, "WARNING", undeclared)
    # An interrupted listing proves nothing, whether or not it already held a link.
    unlisted = "target tree not listed"
    for link in "01":
        for end, detail in (("cut", unlisted), ("failed", unlisted),
                            ("killed", "Git process was killed")):
            assert listed(2, f"{link},0,{end}") == (unlisted, "UNKNOWN", detail), (link, end)
    print("ok submodules in a listing of 160,000 files")

    # A missing subtree leaves the answer unknown, never clean.
    declare(module, "dir/module")
    subtree = git(links, "rev-parse", "HEAD:dir")
    (links / ".git/objects" / subtree[:2] / subtree[2:]).unlink()
    report = json.loads(run(links, BIN, "receipt", "--json").stdout)
    rows = [(c["status"], c["detail"]) for c in report["checks"]
            if c["id"] in ("submodule_links", "embedded_repos")]
    assert rows == [(status, "target tree not listed") for status in ("SKIPPED", "UNKNOWN")]
    assert report["exit_code"] == 2

    # An ignore rule hides a needed file from untracked. Say so without naming it.
    ignored = tmp / "ignored"
    git(tmp, "clone", tmp / "literal.git", ignored)
    (ignored / ".gitignore").write_text("core\n")
    git(ignored, "add", ".gitignore")
    git(ignored, "commit", "-m", "ignore")
    git(ignored, "push", "origin", "main")
    (ignored / "src/core").mkdir(parents=True)
    (ignored / "src/core/hidden_source.c").write_text("x\n")
    checks = receipt(0, cwd=ignored, untracked="PASS", ignored_files="SKIPPED")
    assert checks["ignored_files"]["detail"] == "not inspected"
    for args in ((), ("--json",)):
        out = run(ignored, BIN, "receipt", *args)
        assert out.returncode == 0 and b"ignored_files" in out.stdout
        assert b"hidden_source" not in out.stdout + out.stderr

    # Git for macOS composes its arguments. The wrapper does so on any platform.
    accents = tmp / "accents"
    git(tmp, "init", "-b", "main", accents)
    resume, folder, link = "R\u00e9sum\u00e9.md", "D\u00e9j\u00e0", "li\u00e9.md"
    (accents / resume).write_text("fixture\n")
    (accents / folder).mkdir()
    (accents / folder / "file").write_text("fixture\n")
    (accents / link).symlink_to("target")
    native = unicodedata.normalize("NFD", "caf\u00e9.txt")
    (accents / native).write_text("fixture\n")
    git(accents, "add", ".")
    git(accents, "commit", "-m", "accents")
    git(tmp, "clone", "--bare", accents, tmp / "accents.git")
    git(accents, "remote", "add", "origin", tmp / "accents.git")
    # On macOS this name is stored composed. Git decides whether it is present.
    assert git(accents, "ls-tree", "HEAD", "--", native)
    receipt(0, "--require", native, cwd=accents, required_file="PASS")
    composing = tmp / "composing"
    composing.mkdir()
    (composing / "git").write_text(
        f"#!{sys.executable}\n"
        "import os, sys, unicodedata\n"
        "args = [unicodedata.normalize('NFC', os.fsencode(a).decode()) for a in sys.argv[1:]]\n"
        "if 'ls-tree' in args and args[-2] == '--' and 'ALONE_REPLY' in os.environ:\n"
        "    sys.stdout.write(os.environ['ALONE_REPLY'].replace('|', chr(0)))\n"
        "    sys.exit()\n"
        f"os.execv({shutil.which('git')!r}, ['git'] + [a.encode() for a in args])\n")
    (composing / "git").chmod(0o700)
    typed = [unicodedata.normalize("NFD", name) for name in (resume, folder, link, "\u00e9t\u00e9")]
    args = [part for path in ("absent", *typed, resume) for part in ("--require", path)]

    def accented(code, *statuses):
        proc = run(accents, BIN, "receipt", "--json", *args)
        rows = [c for c in json.loads(proc.stdout)["checks"] if c["id"] == "required_file"]
        assert proc.returncode == code and [c["status"] for c in rows] == list(statuses), rows
        # JSON maps each byte of the typed path to one code point.
        assert [c["detail"].encode("latin-1").decode() for c in rows] == args[1::2]

    if sys.platform != "darwin":
        accented(1, "FAIL", "FAIL", "FAIL", "FAIL", "FAIL", "PASS")
    env["PATH"] = f"{composing}{os.pathsep}{path}"
    accented(1, "FAIL", "PASS", "FAIL", "FAIL", "FAIL", "PASS")
    entry = f"100644 blob {'a' * 40}\tother|"
    for damaged in (entry[:-1], entry * 2, "garbage|", "|", entry.replace("a" * 40, "bad")):
        env["ALONE_REPLY"] = damaged
        accented(2, "FAIL", *["UNKNOWN"] * 4, "PASS")
    del env["ALONE_REPLY"]
    env["PATH"] = path
    print("ok accents composed by Git")

    # Index flags. The receipt helper also proves that the index stays identical.
    flags = tmp / "flags"
    git(tmp, "clone", tmp / "literal.git", flags)
    (flags / "nested").mkdir()
    edited = flags / "*.c"
    git(flags, "update-index", "--assume-unchanged", "*.c")
    receipt(2, cwd=flags, worktree="index flags may hide edits, check git ls-files -v :/")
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
    receipt(2, cwd=flags, worktree="index flags may hide edits, check git ls-files -v :/")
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
    receipt(2, cwd=flags, worktree="files outside the sparse checkout, run git status")

    # A submodule pointer belongs to the superproject, even with ignore = all.
    # Its files do not, and none of its filters or hooks can run.
    parent, module, ran = tmp / "parent", tmp / "parent/module", tmp / "SUBMODULE_RAN"
    git(tmp, "init", "-b", "main", parent)
    (parent / ".gitmodules").write_text(
        '[submodule "module"]\n\tpath = module\n\turl = https://example.invalid/module\n\tignore = all\n')
    git(parent, "add", ".gitmodules")
    git(parent, "commit", "-m", "base")
    git(tmp, "clone", "--bare", parent, tmp / "parent.git")
    git(parent, "remote", "add", "origin", tmp / "parent.git")
    git(tmp, "init", "-b", "main", module)
    (module / "file").write_text("one\n")
    (module / ".gitattributes").write_text("* filter=trap\n")
    git(module, "add", ".")
    git(module, "commit", "-m", "base")
    git(module, "remote", "add", "origin", "https://example.invalid/module")
    git(module, "update-ref", "refs/remotes/origin/main", "HEAD")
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

    # The printed command shows a rewind even when Git is told to ignore submodules.
    quiet = tmp / "quiet"
    git(tmp, "init", "-b", "main", quiet)
    git(tmp, "init", "-b", "main", quiet / "module")
    for message in ("base", "advance"):
        git(quiet / "module", "commit", "--allow-empty", "-m", message)
    (quiet / ".gitmodules").write_text(
        '[submodule "module"]\n\tpath = module\n\turl = https://example.invalid/module\n')
    git(quiet, "add", ".gitmodules", "module")
    git(quiet, "commit", "-m", "base")
    git(quiet / "module", "checkout", "HEAD~")
    for setting in ((".gitmodules", "submodule.module.ignore"), (".git/config", "diff.ignoreSubmodules")):
        git(quiet, "config", "-f", *setting, "all")
        hint = receipt(1, cwd=quiet, unstaged="WARNING")["submodule_changes"]["hint"]
        command = hint.removeprefix("Run ").split(" before a commit")[0].split()
        assert command[:2] == ["git", "diff"] and "(rewind)" in git(quiet, *command[1:]), (setting, command)
        git(quiet, "config", "-f", setting[0], "--unset", setting[1])
