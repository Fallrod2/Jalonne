"""Check committed files offline. All Git data and identities are disposable."""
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


def run(*args, code=0, cwd=None):
    proc = sp.run(args, cwd=cwd or repo, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[0], args[1], proc.returncode)
    if code == 64:
        assert not proc.stdout and proc.stderr and b"private" not in proc.stderr
    return proc.stdout


def git(*args):
    return run("git", *args).strip().decode()


def check(*args, code=0, cwd=None, gitlink=False):
    result = json.loads(run(binary, "spec", "check", spec, "--json", *args, code=code, cwd=cwd))
    assert result["schema"] == 1 and result["scope"] == "local_commit"
    assert result["source"] == ("explicit" if "--commit" in args else "HEAD")
    assert result["exit_code"] == code
    checks = result["checks"]
    if gitlink:
        assert checks.pop() == dict(id="submodules", status="SKIPPED", detail="not inspected")
    assert checks[0]["id"] == "commit"
    rules = [c for c in checks[1:] if c["id"] != "tree_listing"]
    assert [c["line"] for c in rules] == [4, 5, 6, 7]
    assert [c["detail"] for c in rules] == ["Makefile", "test runner", "build", "*.o"]
    return checks


def unknown(*args, cwd=None, detail="local commit unavailable"):
    rows = check(*args, code=2, cwd=cwd)
    assert all(c["status"] == "UNKNOWN" for c in rows)
    assert rows[0]["detail"] == detail


def submodule_rules(fmt):
    """A gitlink hides its files, so rules below it cannot prove an absence."""
    global repo
    module = tmp / (fmt + "-module")
    project = tmp / (fmt + "-project")
    for repo in (module, project):
        repo.mkdir()
        git("init", "-q", "-b", "main", "--object-format=" + fmt)
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "maintenance.auto", "false")
    (module / "main.o").touch()
    repo = module
    git("add", ".")
    commit()
    repo = project
    (repo / "vendored").touch()
    git("add", ".")
    remote = dict(env, GIT_ALLOW_PROTOCOL="file")
    sp.run(["git", "submodule", "--quiet", "add", str(module), "libs/vendor"],
           cwd=repo, env=remote, check=True, capture_output=True, timeout=15)
    # Another machine can fetch it, so only the rules decide the exit code.
    git("config", "-f", ".gitmodules", "submodule.libs/vendor.url", "https://example.invalid/vendor.git")
    git("add", ".gitmodules")
    commit()
    git("init", "-q", "--bare", "--object-format=" + fmt, str(tmp / (fmt + "-origin.git")))
    git("remote", "add", "origin", str(tmp / (fmt + "-origin.git")))
    sp.run(["git", "push", "-q", "origin", "main"],
           cwd=repo, env=remote, check=True, capture_output=True, timeout=15)
    below = [("forbid libs/vendor/main.o", "UNKNOWN"), ("forbid libs/vendor/a/b", "UNKNOWN")]
    # The gitlink and its parent are listed entries. Similar names are unrelated.
    # Requirements keep describing files tracked by this commit.
    others = [("forbid libs", "FAIL"), ("forbid libs/vendor", "FAIL"),
              ("forbid libs/vendor2/main.o", "PASS"), ("forbid libs/vend", "PASS"),
              ("forbid vendor/main.o", "PASS"), ("forbid vendored/main.o", "PASS"),
              ("forbid *.o", "PASS"), ("require vendored", "PASS"),
              ("require libs/vendor/main.o", "FAIL"), ("executable libs/vendor/main.o", "FAIL")]
    for rule, status in below + others:
        spec.write_text("jarvis-spec 1\n" + rule + "\n")
        code = {"PASS": 0, "FAIL": 1, "UNKNOWN": 2}[status]
        for args in (("spec", "check", spec, "--json"), ("receipt", "--json", "--spec", spec)):
            proc = sp.run([binary, *args], cwd=repo, env=remote, capture_output=True, timeout=15)
            report = json.loads(proc.stdout)
            row, = [c for c in report["checks"] if c["detail"] == rule.split(" ", 1)[1]]
            assert (row["status"], proc.returncode, report["exit_code"]) == (status, code, code), (
                rule, args[0], row, proc.returncode)
    # One unknown rule never hides the results of the others.
    spec.write_text("jarvis-spec 1\nforbid libs/vendor/main.o\nforbid libs/vendor\n"
                    "require vendored\n")
    rows = json.loads(run(binary, "spec", "check", spec, "--json", code=2))["checks"]
    assert [c["status"] for c in rows] == ["PASS", "UNKNOWN", "FAIL", "PASS", "SKIPPED"]


def commit():
    git("commit", "-qm", "fixture")
    return git("rev-parse", "HEAD")


LISTED_CASE = "this revision has a listed name in different letter case"
LISTED_ACCENTS = ("this revision has a listed name with its accented letters stored "
                  "in another form")
SHOW = "add --show-paths to list these names"
SHOW_RECEIPT = ("run j spec check FILE --show-paths to list these names; "
                "add --commit with the remote_commit ID if it is not HEAD")


def allow_rules(fmt):
    """Every committed name that no rule lists fails. Nothing is written to a worktree, so
    the names do not depend on the filesystem."""
    global repo
    repo = tmp / ("allow-" + fmt)
    repo.mkdir()
    git("init", "-q", "-b", "main", "--object-format=" + fmt)
    link = "1" * (40 if fmt == "sha1" else 64)

    def tree(names):
        """Commit empty entries. A name can come with its mode."""
        lines = ["blob", "mark :1", "data 0", "", "commit refs/heads/main",
                 "committer Fixture <fixture@example.invalid> 1700000000 +0000", "data 0",
                 "deleteall"]
        for name in names:
            mode, name = name if isinstance(name, tuple) else ("100644", name)
            lines.append(f"M {mode} {link if mode == '160000' else ':1'} {name}")
        sp.run(["git", "fast-import", "--quiet", "--force"], cwd=repo, env=env, check=True,
               input=("\n".join(lines) + "\n").encode(), capture_output=True, timeout=60)

    def rules(*lines):
        spec.write_text("jarvis-spec 1\n" + "\n".join(lines) + "\n", encoding="utf-8")

    def report(*args):
        proc = sp.run([binary, "spec", "check", spec, "--json", *args], cwd=repo, env=env,
                      capture_output=True, timeout=15)
        data = json.loads(proc.stdout)
        assert data["exit_code"] == proc.returncode
        return data

    def row(data):
        found, = [c for c in data["checks"] if c["id"] == "unlisted_files"]
        assert "line" not in found
        return found

    def unlisted(*expected, reason=None, plain=None):
        """The names that fail, in Git tree order, and the reason in the hint.

        plain is report() when the caller already has it for this commit and spec."""
        base, data = row(plain or report()), row(report("--show-paths"))
        encoded = [n.encode().decode("latin-1") for n in expected]
        if not expected:
            assert base == data == {"id": "unlisted_files", "status": "PASS",
                                    "detail": "every committed file is listed"}, data
            return
        count = len(expected)
        assert base == {"id": "unlisted_files", "status": "FAIL",
                        "detail": f"{count} committed file{'s' * (count > 1)} not listed",
                        "hint": f"{reason}; {SHOW}" if reason else SHOW}, (expected, base)
        assert (data["matches"], data["match_count"]) == (encoded[:10], count), data
        assert data.get("hint") == reason

    # Four fictional instructions, and a part of a larger repository. The variants that
    # break the instruction have the names that must be reported.
    for lines, respected, broken in (
            (("allow Makefile", "allow *.c"), ("Makefile", "main.c", "run.log/a.c"),
             ("src/x.o", "src/.main.c.swp", "main.c~", "#main.c#", "X.O")),
            (("require Makefile", "allow src/*.c", "allow src/*.h"),
             ("Makefile", "src/lex.c", "src/lex.h"),
             ("notes.txt", "notes.docx", "extra.c", "lexer", "src/sub/a.c", "src/lexer")),
            (("allow Makefile", "allow *.c"), ("Makefile", "solver/solver.c", "solver.c"),
             ("a.out", "solver2", "bin/solver", "libx.so.1")),
            (("require AUTHORS", "require ex00/hello.c", "require ex01/sum.c", "allow absent"),
             ("AUTHORS", "ex00/hello.c", "ex01/sum.c"), ("ex02/x.c", "ex00/old.c", "ex1/sum.c")),
            (("require labs/tp3/Makefile", "allow labs/tp3/*.c", "allow labs/tp2", "allow notes"),
             ("labs/tp3/Makefile", "labs/tp3/main.c", "labs/tp2/a.o", "notes/b/c"),
             ("labs/tp3/a.o", "labs/tp4/main.c", "main.c"))):
        rules(*lines)
        tree(respected)
        seen = report()
        assert seen["exit_code"] == 0
        unlisted(plain=seen)
        for name in broken:
            tree([*respected, name])
            seen = report()
            assert seen["exit_code"] == 1, name
            unlisted(name, plain=seen)

    # A path covers whole components. A suffix judges the last one, and also a hidden name.
    names = ["a.c", "src/.c", "src/a.c", "src/d.c/prog", "src/s/a.c", "src2/a.c", "src.c"]
    for line, expected in (
            ("allow src", ["a.c", "src.c", "src2/a.c"]),
            ("allow src/a.c", ["a.c", "src.c", "src/.c", "src/d.c/prog", "src/s/a.c", "src2/a.c"]),
            ("allow src/d.c", ["a.c", "src.c", "src/.c", "src/a.c", "src/s/a.c", "src2/a.c"]),
            ("allow src/d", ["a.c", "src.c", "src/.c", "src/a.c", "src/d.c/prog", "src/s/a.c",
                             "src2/a.c"]),
            ("allow *.c", ["src/d.c/prog"]),
            ("allow src/*.c", ["a.c", "src.c", "src/d.c/prog", "src/s/a.c", "src2/a.c"]),
            ("allow src/s/*.c", ["a.c", "src.c", "src/.c", "src/a.c", "src/d.c/prog", "src2/a.c"])):
        tree(names)
        rules(line)
        unlisted(*expected)
    # Links and submodules count by their own name. A suffix never lists a submodule,
    # whose files are unread. A path inside it does not list it either.
    tree([("120000", "l.c"), ("120000", "l"), ("160000", "m.c"), ("160000", "lib/m"),
          ("100755", "run"), ".gitignore", ".gitattributes", "hand.rules"])
    rules("allow *.c", "executable run")
    unlisted(".gitattributes", ".gitignore", "hand.rules", "l", "lib/m", "m.c")
    rules("allow l", "allow m.c", "allow lib", "allow run", "allow .gitignore",
          "allow .gitattributes", "allow hand.rules")
    unlisted("l.c")
    rules("allow lib/m/x", "allow m.c", "allow l", "allow l.c", "allow run", "allow hand.rules",
          "allow *.gitignore", "allow *.gitattributes", "require lib/m/x")
    unlisted("lib/m")

    # Names that differ only by letter case or by the form of an accent are not listed.
    for lines, name, reason in (
            (("allow src",), "Src/a", LISTED_CASE), (("allow src/*.c",), "SRC/a.c", LISTED_CASE),
            (("allow src/*.c",), "src/a.C", LISTED_CASE), (("allow *.c",), "x/A.C", LISTED_CASE),
            (("allow x", "require Makefile"), "makefile", LISTED_CASE),
            (("allow \u00e9t\u00e9",), "e\u0301te\u0301/a", LISTED_ACCENTS),
            (("allow e\u0301/*.c",), "\u00e9/a.c", LISTED_ACCENTS),
            (("allow a/*.\u00e9",), "a/x.e\u0301", LISTED_ACCENTS),
            (("allow *.\u00e9",), "a/x.e\u0301", LISTED_ACCENTS),
            (("allow e",), "e\u0301/a", None), (("allow \u00e9",), "e\u0301t/a", None),
            (("allow src",), "Src2/a", None), (("allow src/*.c",), "Src/s/a.c", None),
            (("allow a/b",), "A", None), (("allow a\u200b",), "a", None),
            (('allow "a"',), "a", None)):
        tree([name])
        rules(*lines)
        unlisted(name, reason=reason)
        plain = run(binary, "spec", "check", spec, code=1).decode()
        assert f"  hint: {reason + '; ' if reason else ''}{SHOW}\n" in plain, plain
        assert "  unlisted " not in plain, plain

    # A forbidden name fails even if it is allowed, in either order.
    tree(["a.o", "b.c"])
    for lines in (("allow *.o", "allow b.c", "forbid *.o"), ("forbid *.o", "allow b.c", "allow *.o")):
        rules(*lines)
        assert [c["status"] for c in report()["checks"] if c["id"] == "forbidden_path"] == ["FAIL"]
        unlisted()
    # Without a file nothing is unlisted. Only require asks for one.
    tree([])
    rules("allow a")
    assert [c["id"] for c in report()["checks"]] == ["commit", "unlisted_files"]
    unlisted()

    # Bounded and escaped names, as for an exclusion, in plain text too.
    tree([f"f{i:02}" for i in range(12)] + ['"a \\"q\\"\\033"', "/".join(["z" * 200] * 21)])
    plain = run(binary, "spec", "check", spec, "--show-paths", code=1).decode()
    assert "FAIL     unlisted_files   14 committed files not listed\n" \
           '  unlisted a \\"q\\"\\x1b\n  unlisted f00\n' in plain, plain
    assert plain.count("  unlisted ") == 10 and "  4 more not shown\n" in plain, plain
    assert "zzz" not in plain and "hint:" not in plain, plain

    # The advertised commit counts, not the local one.
    tree(["a", "Extra"])
    origin = tmp / f"allow-{fmt}.git"
    git("init", "-q", "--bare", "--object-format=" + fmt, str(origin))
    git("remote", "add", "origin", str(origin))
    saved = dict(env)
    env["GIT_ALLOW_PROTOCOL"] = "file"
    git("push", "-q", "-u", "origin", "main")
    pushed = git("rev-parse", "HEAD")
    tree(["a"])
    unlisted()
    rules("allow a", "allow extra")
    for args, status, detail, hint in (
            ((), "FAIL", "1 committed file not listed", f"{LISTED_CASE}; {SHOW_RECEIPT}"),
            (("--tag", "absent"), "SKIPPED", "not inspected", None),
            (("--offline",), "UNKNOWN", "not verified", None),
            (("--require", "Extra"), "FAIL", "1 committed file not listed",
             f"{LISTED_CASE}; {SHOW_RECEIPT}")):
        proc = sp.run([binary, "receipt", "--spec", spec, "--json", *args], cwd=repo, env=env,
                      capture_output=True, timeout=15)
        found = row(json.loads(proc.stdout))
        assert (found["status"], found["detail"], found.get("hint")) == (status, detail, hint), found
        assert proc.returncode == (2 if status == "UNKNOWN" else 1), proc
    assert row(report("--commit", pushed))["status"] == "FAIL"
    env.clear()
    env.update(saved)
    print("ok only listed files, by path and by suffix", fmt)

    # 30,000 names against 64 rules. The time grows with the number of names only.
    many = [f"d{i // 300:03}/{'part.' * 4}{i:05}.c" for i in range(30000)]
    tree([*many, "late"])
    rules(*(f"allow x{i}/*.c" for i in range(63)), "allow *.h")
    unlisted(*many, "late")
    rules(*(f"allow x{i}" for i in range(63)), "allow *.c")
    unlisted("late")
    # The same for exclusions that name only a suffix: 63 end no name, one ends them all.
    rules(*(f"forbid .x{i}" for i in range(63)), "forbid .c")
    hints = [c.get("hint") for c in report()["checks"] if c["id"] == "forbidden_path"]
    assert hints == [None] * 63 + ["write *.SUFFIX to cover every file with this ending"]

    # Nothing passes before Git ends well after a complete record. A stand-in also counts
    # the Git processes: allow rules need none of their own.
    tree(["a", "b"])
    tools = tmp / ("allow-tools-" + fmt)
    tools.mkdir()
    (tools / "git").write_text(f"#!{sys.executable}\n" + '''
import os, subprocess as sp, sys
real, mode = os.environ["REAL_GIT"], os.environ["MODE"]
with open(os.environ["CALLS"], "a") as calls:
    calls.write("call\\n")
if "ls-tree" not in sys.argv or mode == "whole":
    os.execv(real, ["git", *sys.argv[1:]])
reply = sp.run([real, *sys.argv[1:]], stdout=sp.PIPE).stdout
cut = {"record": reply[:reply.index(b"\\0") + 1], "byte": reply[:-1], "fail": reply, "empty": b""}
os.write(1, cut[mode])
sys.exit(mode != "byte")
''')
    (tools / "git").chmod(0o700)
    calls = tmp / "calls"
    env.update(REAL_GIT=shutil.which("git"), PATH=f"{tools}{os.pathsep}{env['PATH']}",
               CALLS=str(calls), MODE="whole")

    def count(*lines):
        rules(*lines)
        calls.write_text("")
        data = report()
        return len(calls.read_text().splitlines()), data

    before, data = count("forbid x")
    assert "unlisted_files" not in [c["id"] for c in data["checks"]]
    assert count("forbid x", "allow a", "allow b")[0] == before
    assert count("allow a")[0] == before
    for lines in (("allow a", "allow b"), ("allow a",), ("allow c",)):
        rules(*lines)
        for env["MODE"] in ("record", "byte", "fail", "empty"):
            data = report("--show-paths")
            assert data["exit_code"] == 2
            assert row(data) == {"id": "unlisted_files", "status": "UNKNOWN",
                                 "detail": "not verified"}, data
            assert data["checks"][-1]["id"] == "tree_listing"
    env.clear()
    env.update(saved)
    print("ok 30,000 names, no extra Git process, UNKNOWN after a cut or failed listing", fmt)


def nested(outer, fmt):
    """Git passes over a damaged .git. The commit of the repository above is no evidence."""
    def create(path, *options):
        path.mkdir(parents=True)
        run("git", "init", "-q", "-b", "main", "--object-format=" + fmt, *options, cwd=path)
        (path / "sub").mkdir()
        for name in ("Makefile", "test runner", "sub/kept", path.name):
            (path / name).touch(0o755)
        run("git", "add", ".", cwd=path)
        run("git", *identity, "commit", "-qm", "fixture", cwd=path)

    def head(path):
        return run("git", "rev-parse", "HEAD", cwd=path).strip().decode()

    def healthy(path, expected=None):
        # From a subdirectory, and from the repository itself.
        commit = expected or head(path)
        options = {"gitlink": commit == above}  # The outer project has a submodule.
        for cwd in (path, path / "sub"):
            rows = check(cwd=cwd, **options)
            assert all(c["status"] == "PASS" for c in rows)
            assert rows[0]["detail"] == commit
            assert check("--commit", commit, cwd=cwd, **options) == rows

    def damaged(*directories):
        for cwd in directories:
            # Git itself succeeds here, with the outer commit.
            assert head(cwd) == above
            unknown(cwd=cwd)
            unknown("--commit", above, cwd=cwd)
            for args in ((), ("--commit", above)):
                plain = run(binary, "spec", "check", spec, *args, code=2, cwd=cwd)
                assert b"UNKNOWN" in plain and b"PASS" not in plain and above.encode() not in plain

    identity = ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "-c", "maintenance.auto=false")
    create(outer)
    inner, module, linked = outer / "inner", outer / "module", outer / "linked"
    separate, newline = outer / "separate", outer / "new\nline"
    create(inner)
    create(module)
    run("git", "submodule", "--quiet", "add", "./module", "module", cwd=outer)
    run("git", "submodule", "--quiet", "absorbgitdirs", cwd=outer)
    assert (module / ".git").is_file()
    run("git", *identity, "commit", "-qm", "submodule", cwd=outer)
    run("git", "worktree", "add", "-q", "--detach", linked, cwd=inner)
    create(separate, "--separate-git-dir=" + str(outer.with_name(outer.name + "-store")))
    create(newline)
    above = head(outer)
    assert above not in map(head, (inner, module, linked, separate, newline))
    for path in (outer, inner, module, linked, separate, newline):
        healthy(path)
    marker, away = inner / ".git", outer.with_name(outer.name + "-away")
    # The search can also start inside the repository, as in a bare one.
    assert check(cwd=marker / "refs") == check(cwd=inner)
    for name in ("HEAD", "objects"):
        (marker / name).rename(away)
        damaged(inner, inner / "sub")
        away.rename(marker / name)
        healthy(inner)
    # Damage or repair during the check, just before one Git command.
    shim = outer.with_name(outer.name + "-shim") / "git"
    shim.parent.mkdir()
    path = env["PATH"]
    for source, target, command in ((marker / "HEAD", away, "HEAD^{commit}"),
                                    (away, marker / "HEAD", "--absolute-git-dir")):
        shim.write_text(f"#!{sys.executable}\nimport os, sys\n"
                        f"if {command!r} in sys.argv and os.path.exists({str(source)!r}):\n"
                        f"    os.rename({str(source)!r}, {str(target)!r})\n"
                        f"os.execv({shutil.which('git')!r}, sys.argv)\n")
        shim.chmod(0o700)
        env["PATH"] = f"{shim.parent}{os.pathsep}{path}"
        report = json.loads(run(binary, "spec", "check", spec, "--json", code=2, cwd=inner))
        env["PATH"] = path
        assert target.exists() and report["checks"][-1]["status"] == "UNKNOWN"
    healthy(inner)
    marker.rename(away)
    marker.symlink_to("absent")
    damaged(inner)
    # An explicit choice is not a search.
    env["GIT_DIR"] = str(outer / ".git")
    healthy(inner, above)
    del env["GIT_DIR"]
    marker.unlink()
    # Without .git, or with an empty one, this is a directory of the outer project.
    healthy(inner, above)
    marker.mkdir()
    healthy(inner, above)
    marker.rmdir()
    away.rename(marker)
    healthy(inner)
    print("ok damaged nested .git is UNKNOWN, healthy layouts are unchanged", fmt)


with tempfile.TemporaryDirectory(prefix="jalonne-local-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="", GIT_CEILING_DIRECTORIES=str(tmp),
               LC_ALL="C", XDG_STATE_HOME=str(tmp / "state"))
    spec = tmp / "private.rules"
    repo = tmp / "empty"
    repo.mkdir()
    assert b"offline" in run(binary, "spec", "check", "--help")
    assert b"spec check" in run(binary, "spec", "--help")
    spec.write_text("jarvis-spec 1\nrequire private/../leak\n")
    run(binary, "spec", "check", spec, "--json", code=64)
    spec.write_bytes(b"# reviewed\r\njarvis-spec 1\r\n\r\nrequire Makefile\r\n"
                     b"executable test runner\nforbid build\nforbid *.o")
    for args in [(), ("--json",), (spec, spec), ("--unknown", spec), (spec, "--json", "--json"),
                 (spec, "--commit"), (spec, "--commit", "a" * 40, "--commit", "a" * 40)]:
        run(binary, "spec", "check", *args, code=64)
    for oid in ("", "main", "HEAD~1", "f" * 39, "A" * 40, "a" * 65, "--json"):
        run(binary, "spec", "check", spec, "--commit", oid, code=64)
    unknown(detail="Git worktree unavailable")
    unknown("--commit", "a" * 40, detail="Git worktree unavailable")
    stub = tmp / "stub"
    stub.mkdir()
    (stub / "git").write_text("#!/bin/sh\necho private >&2\nexit 129\n")
    (stub / "git").chmod(0o755)
    path = env["PATH"]
    env["PATH"] = str(stub) + os.pathsep + path
    unknown(detail="Git 2.45 or newer required")
    env["PATH"] = path
    # Each message names the problem and the form, never the rejected value.
    oid_form = "--commit needs a full lowercase commit ID of 40 or 64 hexadecimal digits"
    unknown_option = "unknown option; write ./NAME for a FILE that starts with -"
    for args, message in [
            *(((spec, "--commit", *value), oid_form)
              for value in ((), ("",), ("private",), ("a" * 7,), ("A" * 40,), ("--json",))),
            ((spec, "--commit", "a" * 40, "--commit", "b" * 40), "--commit can be used only once"),
            ((spec, "--json", "--json"), "--json can be used only once"),
            ((spec, "private"), "use only one FILE"), (("",), "FILE is empty"),
            ((), "FILE is missing"), (("--json",), "FILE is missing"),
            *(((spec, f"--commit={value}"), "--commit needs a space before its value, not =")
              for value in ("a" * 40, "private", "")),
            ((spec, "--private"), unknown_option), (("-private",), unknown_option),
            ((spec, "--commits=private"), unknown_option), ((spec, "--json=private"), unknown_option),
            ((spec, "--help"), "use --help alone")]:
        proc = sp.run((binary, "spec", "check", *args), cwd=repo, env=env, capture_output=True)
        assert proc.returncode == 64 and not proc.stdout, args
        expected = f"Invalid arguments: {message}. See j spec check --help.\n"
        assert proc.stderr.decode() == expected, (args, proc.stderr)
    for fmt in ("sha1", "sha256"):
        nested(tmp / (fmt + "-outer"), fmt)
        repo = tmp / fmt
        repo.mkdir()
        git("init", "-q", "-b", "main", "--object-format=" + fmt)
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "maintenance.auto", "false")
        unknown()
        sub = repo / "sub"
        sub.mkdir()
        runner = repo / "test runner"
        runner.write_text("#!/bin/sh\ntouch UNEXPECTED\n")
        runner.chmod(0o755)
        (sub / "private.o").touch()
        (repo / "build").mkdir()
        (repo / "build" / "hidden").touch()
        git("add", ".")
        git("update-index", "--chmod=+x", "test runner")
        first = commit()
        (repo / "Makefile").touch()
        git("add", "Makefile")
        git("rm", "-qr", "build", "sub/private.o")
        before = (repo / ".git/index").read_bytes()
        rows = check(code=1)
        assert rows[0]["detail"] == first
        assert [c["status"] for c in rows[1:]] == ["FAIL", "PASS", "FAIL", "FAIL"]
        plain = run(binary, "spec", "check", spec, code=1)
        assert b"Local checklist" in plain and b"line 4" in plain and b"private.o" not in plain
        assert (repo / ".git/index").read_bytes() == before
        second = commit()
        sub.mkdir(exist_ok=True)
        runner.unlink()
        (sub / "new.o").touch()
        git("config", "filter.unused.clean", "false")
        (repo / ".gitattributes").write_text("* filter=unused\n")
        tip = check(cwd=sub)
        assert all(c["status"] == "PASS" for c in tip) and tip[0]["detail"] == second
        assert check("--commit", first, code=1, cwd=sub) == rows
        assert check("--commit", second) == tip
        if fmt == "sha256":
            unknown("--commit", second[:40])
        git("tag", "-a", "sample", "-m", "annotated")
        for oid in ("f" * len(first), git("rev-parse", "HEAD:Makefile"),
                    git("rev-parse", "HEAD^{tree}"), git("rev-parse", "sample")):
            unknown("--commit", oid)
        git("switch", "--detach", "-q")
        assert check() == tip
        assert not (repo / "UNEXPECTED").exists() and not (tmp / "state").exists()
        # A gitlink needs no checked-out submodule. Its contents are never read.
        git("update-index", "--add", "--cacheinfo", "160000," + second + ",deps/vendor")
        linked = commit()
        rows = check(gitlink=True)
        assert rows[0]["detail"] == linked and all(c["status"] == "PASS" for c in rows)
        assert check("--commit", second) == tip
        plain = run(binary, "spec", "check", spec)
        assert b"SKIPPED  submodules       not inspected\n" in plain
        # Remove a loose tree from the disposable repository. Never infer absence.
        tree = git("rev-parse", "HEAD^{tree}")
        (repo / ".git/objects" / tree[:2] / tree[2:]).unlink()
        missing = check(code=2)
        assert missing[0]["status"] == "PASS"
        assert all(c["status"] == "UNKNOWN" for c in missing[1:])
        assert missing[-1] == {"id": "tree_listing", "status": "UNKNOWN",
                               "detail": "Git tree listing incomplete"}
        print("ok offline local rules, pinned commit, missing tree and unchanged index", fmt)
    for fmt in ("sha1", "sha256"):
        submodule_rules(fmt)
        print("ok rules below a submodule stay unknown", fmt)
        allow_rules(fmt)

    # The listing of a commit can be larger than the buffer of 1 MiB for Git replies.
    # Only Git objects are created: a tree per folder and no file on disk.
    repo = tmp / "large"
    repo.mkdir()
    git("init", "-q", "-b", "main")

    def large(names, message):
        """Commit empty files without a checkout and return the size of the listing."""
        stream = "blob\nmark :1\ndata 0\n\ncommit refs/heads/main\n" \
            "committer Fixture <fixture@example.invalid> 1700000000 +0000\n" \
            f"data {len(message)}\n{message}\ndeleteall\n"
        stream += "".join(f"M 100644 :1 {name}\n" for name in names)
        sp.run(["git", "fast-import", "--quiet", "--force"], cwd=repo, env=env,
               input=stream.encode(), check=True, capture_output=True, timeout=60)
        return len(run("git", "ls-tree", "-r", "-t", "-z", "HEAD"))

    modules = [f"node_modules/pkg{i // 100:03}/lib/component-{i:05}-implementation.js"
               for i in range(12000)]
    assert large(["a", "zz/Late.O", *modules], "modules") > 1024 * 1024
    spec.write_text("jarvis-spec 1\nrequire a\nforbid node_modules\nforbid *.o\nrequire zz/late.O\n"
                    "forbid *.js\nexecutable zz/Late.O\n")
    case = "this revision has the path with different letter case"
    listing = "add --show-paths to list the matching names"
    remote_listing = ("run j spec check FILE --show-paths to list the matching names; "
                      "add --commit with the remote_commit ID if it is not HEAD")
    expected = [
        ("required_file", "PASS", "a", None), ("forbidden_path", "FAIL", "node_modules", listing),
        ("forbidden_path", "PASS", "*.o", "this revision has a match in different letter case"),
        ("required_file", "FAIL", "zz/late.O", case),
        ("forbidden_path", "FAIL", "*.js", listing),
        ("executable_file", "FAIL", "zz/Late.O",
         "this revision has the file without the executable bit")]

    def verdicts(report, *ids):
        return [(c["id"], c["status"], c["detail"], c.get("hint")) for c in report["checks"]
                if c["id"] in ("required_file", "executable_file", "forbidden_path", *ids)]

    def local(*args, code):
        report = json.loads(run(binary, "spec", "check", spec, "--json", *args, code=code))
        assert report["exit_code"] == code
        return report

    assert verdicts(local(code=1), "tree_listing") == expected
    shown = {c["detail"]: c for c in local("--show-paths", code=1)["checks"]}
    assert shown["node_modules"]["matches"] == ["node_modules"]
    assert shown["node_modules"]["match_count"] == 1
    assert shown["*.js"]["matches"] == modules[:10] and shown["*.js"]["match_count"] == 12000
    assert shown["zz/late.O"]["observed"] == "absent"
    env["GIT_ALLOW_PROTOCOL"] = "file"  # Receipt needs a local bare remote.
    git("clone", "-q", "--bare", ".", str(tmp / "large.git"))
    git("remote", "add", "origin", str(tmp / "large.git"))
    git("read-tree", "HEAD")  # Every file is then deleted, which only adds a warning.
    receipt = json.loads(run(binary, "receipt", "--require", "a", "--require", "zz/late.O",
                             "--spec", spec, "--json", code=1))
    remote = [(*row[:3], remote_listing if row[3] == listing else row[3]) for row in expected]
    assert verdicts(receipt, "tree_listing") == [remote[0], remote[3], *remote], receipt
    print("ok rules in a commit with more than 1 MiB of tree records")

    # Nothing is published before Git ends well after a complete record, however much
    # it listed. A record can arrive in two reads.
    tools = tmp / "tools"
    tools.mkdir()
    (tools / "git").write_text(f"#!{sys.executable}\n" + '''
import os, signal, subprocess as sp, sys, time
real, mode = os.environ["REAL_GIT"], os.environ["MODE"]
if "-t" not in sys.argv:
    os.execv(real, ["git", *sys.argv[1:]])
reply = sp.run([real, *sys.argv[1:]], stdout=sp.PIPE).stdout
def write(data):
    while data:
        data = data[os.write(1, data):]
if mode == "split":
    middle = reply.index(b"zz/Late.O")
    write(reply[:middle + 4])
    time.sleep(0.3)
    write(reply[middle + 4:])
elif mode == "cut":
    write(reply[:-1])
elif mode == "malformed":
    write(reply + b"100644 blob bad\\tz\\0")
else:
    write(reply)
    if mode == "fail":
        raise SystemExit(1)
    if mode == "stall":
        time.sleep(30)
    if mode == "kill":
        os.kill(os.getpid(), signal.SIGKILL)
''')
    (tools / "git").chmod(0o700)
    saved = dict(env)
    env.update(REAL_GIT=shutil.which("git"), PATH=f"{tools}{os.pathsep}{env['PATH']}",
               MODE="split")
    assert verdicts(local(code=1), "tree_listing") == expected
    for mode in ("cut", "malformed", "fail", "kill", "stall"):
        env["MODE"] = mode
        if mode == "stall":
            env["JALONNE_GIT_TIMEOUT"] = "2"
        rows = verdicts(local("--show-paths", code=2), "tree_listing")
        assert [c[1:] for c in rows[:-1]] == [("UNKNOWN", c[2], None) for c in expected], mode
        assert rows[-1][:2] == ("tree_listing", "UNKNOWN"), mode
    env.clear()
    env.update(saved)
    print("ok a large listing without a proper end leaves every rule unknown")

    # Both sides of the former limit of 1 MiB give the same results.
    spec.write_text("jarvis-spec 1\nrequire a\nforbid zzz\nforbid pad\n")
    names = ["a", *(f"pad/{i:05}-{'x' * 180}" for i in range(4296))]
    room = 1024 * 1024 - large(names, "limit") - len(f"100644 blob {'a' * 40}\t\0")
    assert 0 < room < 250, room
    for extra in range(2):
        assert large([*names, "z" * (room + extra)], "limit") == 1024 * 1024 + extra
        assert verdicts(local(code=1), "tree_listing") == [
            ("required_file", "PASS", "a", None), ("forbidden_path", "PASS", "zzz", None),
            ("forbidden_path", "FAIL", "pad", listing)]
    print("ok the former limit of 1 MiB changes nothing")

    # A name full of dots offers a suffix many places to start. Only one can match.
    large(["." * 4000 + f"z{i:03}" for i in range(100)] + ["....e\u0301x"], "dots")
    spec.write_text("jarvis-spec 1\n" + "".join(f"forbid *{'.' * (1000 - i)}x\n" for i in range(60)) +
                    "forbid *...\u00e9x\n", encoding="utf-8")
    hints = [c.get("hint") for c in local(code=0)["checks"][1:]]
    assert hints == [None] * 60 + [
        "this revision has a match with its accented letters stored in another form"], hints
    print("ok suffix hints stay quick for names full of dots")

    # An excluded name that is only in a subfolder keeps PASS and gives a hint.
    deeper = "this revision has this name in a subfolder; paths start at the repository root"
    case = "this revision has a match in different letter case"
    accents = "this revision has a match with its accented letters stored in another form"
    large(["lib/build/z", "app/src/gen/x", "bin/solver", "lib/rebuild", "a/b/late", "LATE",
           "deep/th\u00e8se", "the\u0300se", "sub/TP 1", "x/y.o", "top", "sub/top"], "deeper")
    hints = {"build": deeper, "src/gen": deeper, "solver": deeper, "build/z": deeper,
             "gen/x": deeper, "late": case, "th\u00e8se": accents, "TP\u00a01": deeper,
             # Longer names, partial paths, another case and a suffix rule add nothing.
             "uild": None, "ild/z": None, "Solver": None, "rc/gen": None, "lib/solver": None,
             "z/lib/build": None, "*.build": None, "absent": None}
    spec.write_text("jarvis-spec 1\n" + "".join(f"forbid {n}\n" for n in hints), encoding="utf-8")
    expected = [("forbidden_path", "PASS", n.encode().decode("latin-1"), hint)
                for n, hint in hints.items()]
    assert verdicts(local(code=0)) == expected, verdicts(local(code=0))
    assert verdicts(local("--show-paths", code=0)) == expected
    plain = run(binary, "spec", "check", spec).decode()
    assert plain.count(f"  hint: {deeper}\n") == 6, plain
    assert "app/" not in plain and "lib/build/z" not in plain, plain
    git("push", "-q", "--force", str(tmp / "large.git"), "main")
    git("read-tree", "HEAD")
    receipt = json.loads(run(binary, "receipt", "--spec", spec, "--json", code=1))
    assert verdicts(receipt) == expected, receipt
    # A match at the root fails, and a name below a submodule stays unknown.
    git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",vendor")
    git("update-index", "--add", "--cacheinfo",
        "100644," + git("rev-parse", "HEAD:top") + ",sub/vendor/x")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "vendor")
    spec.write_text("jarvis-spec 1\nforbid top\nforbid vendor/x\n")
    assert [row[1::2] for row in verdicts(local(code=2))] == [("FAIL", listing), ("UNKNOWN", None)]
    print("ok an excluded name in a subfolder gives a hint and still passes")

    # Only --show-paths names entries behind a failure. Default output never does.
    repo = tmp / "paths"
    repo.mkdir()
    git("init", "-q", "-b", "main")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "maintenance.auto", "false")
    (repo / "Makefile").symlink_to("run.sh")
    (repo / "run.sh").touch()
    for folder in ("folder", "build"):
        (repo / folder).mkdir()
        (repo / folder / "private").touch()
    odd = 'a "q"\\\n\x1b\u00e9.o'
    (repo / odd).touch()
    for n in range(11):
        (repo / f"m{n:02}.o").touch()
    git("add", ".")
    blob = git("hash-object", "-w", "run.sh")
    long_name = "/".join(["z" * 200] * 21) + "/long.o"
    git("update-index", "--add", "--cacheinfo", "100644," + blob + "," + long_name)
    git("update-index", "--add", "--cacheinfo", "100644," + blob + "," + long_name[:-1] + "big")
    git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",vendor")
    commit()
    spec.write_text("jarvis-spec 1\nrequire Makefile\nrequire folder\nrequire vendor\n"
                    "require missing\nexecutable run.sh\nforbid build\n"
                    "forbid *.o\nforbid absent\nforbid *.big\n")
    command = (binary, "spec", "check", spec)
    plain = run(*command, code=1)
    shown = run(*command, "--show-paths", code=1)
    base = json.loads(run(*command, "--json", code=1))
    full = json.loads(run(*command, "--json", "--show-paths", code=1))
    assert b"private" not in shown and b"\x1b" not in shown
    # Without the option, each failed exclusion names it, and no entry.
    hint = f"  hint: {listing}\n".encode()
    assert plain.count(hint) == 3 and hint not in shown and b"m00.o" not in plain, plain
    assert [c["detail"] for c in base["checks"] if c.get("hint") == listing] == [
        "build", "*.o", "*.big"], base
    assert b"".join(x for x in shown.splitlines(True)
                    if not x.startswith(b"  ") or x.startswith(b"  hint: ")) == plain.replace(hint, b"")
    assert b"  found symlink\n" in shown and b"  found mode 100644\n" in shown
    assert b'  match a \\"q\\"\\\\\\x0a\\x1b\\xc3\\xa9.o\n' in shown, shown
    assert b"  match m08.o\n  3 more not shown\n" in shown, shown
    # A name over the byte limit is counted and never printed.
    assert b"*.big\n  1 more not shown\n" in shown and b"z" * 200 not in shown, shown
    rows = [r for r in full["checks"] if "line" in r]
    assert [r.pop("observed", None) for r in rows] == [
        "symlink", "directory", "submodule", "absent", "mode 100644", None, None, None, None]
    assert [r.pop("match_count", None) for r in rows] == [None] * 5 + [1, 13, None, 1]
    listed = [r.pop("matches", None) for r in rows]
    encoded = odd.encode().decode("latin-1")
    assert listed == [None] * 5 + [
        ["build"], [encoded] + [f"m{n:02}.o" for n in range(9)], None, []]
    for row in base["checks"]:
        if row.get("hint") == listing:
            del row["hint"]
    assert full == base
    run(*command, "--show-paths", "--show-paths", code=64)
    assert b"--show-paths" in run(binary, "spec", "check", "--help")
    assert b"--show-paths" in run(binary, "spec", "--help")
    # Incomplete evidence names nothing.
    tree = git("rev-parse", "HEAD^{tree}")
    (repo / ".git/objects" / tree[:2] / tree[2:]).unlink()
    assert run(*command, "--show-paths", code=2) == run(*command, code=2)
    print("ok opt-in failing paths, bounded and escaped")
