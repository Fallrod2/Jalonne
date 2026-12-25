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

    edge = "space at edge of path"
    wildcard = "unsupported wildcard, only forbid *.SUFFIX is accepted"
    one_file = "unsupported wildcard, require and executable name one file each"
    component = "empty, . or .. component in path"
    for ending in (b"\n", b"\r\n"):
        prefix = ending.join([b"# sample", b"", b"jarvis-spec 1", b"require private",
                              b"", b"# another comment", b""])
        for last, reason in ((b"require private", "duplicate path, see line 4"),
                             (b"forbid private", "conflicting rules, see line 4"),
                             (b"require private/child", "conflicting rules, see line 4"),
                             (b"require ", "missing operand"),
                             (b"require  private2", edge), (b"require private2 ", edge),
                             (b"executable  private2", edge),
                             (b"require /private2", "leading slash in path"),
                             (b"forbid /private2", "leading slash in path"),
                             (b"forbid /", "leading slash in path"),
                             (b"forbid private2/", "trailing slash in path"),
                             (b"require private2/", "trailing slash in path"),
                             (b"forbid src\\private2", "backslash in path"),
                             (b"forbid *.a\\b", "backslash in path"),
                             (b"require *.private", one_file), (b"forbid **/*.a", wildcard),
                             (b"forbid *.", wildcard), (b"forbid *.a/b", wildcard),
                             (b"forbid private?", wildcard), (b"require a[1].c", one_file),
                             (b"executable bin/*.sh", one_file),
                             (b"require ./private2", component), (b"require ..", component),
                             (b"require ../private", component), (b"forbid a/./b", component),
                             (b"forbid a//b", component), (b"forbid a//", component),
                             (b"require " + b"a" * 4096, "path longer than 4095 bytes"),
                             (b"build private", "unknown rule"),
                             (b"require", "missing operand"),
                             (b"# private\x00", "invalid control byte"),
                             (b"# private\rX", "invalid control byte")):
            invalid(prefix + last, "Invalid spec at line 7: " + reason)
            if last[-1:] != b"X":
                invalid(prefix + last + ending, "Invalid spec at line 7: " + reason)
        invalid(prefix + b"require private" + ending, "Invalid spec at line 7: duplicate path, see line 4")
    # The earlier line is the one that conflicts, not the previous rule.
    invalid(b"jarvis-spec 1\nrequire src\nrequire x\nrequire src/main.c\n",
            "Invalid spec at line 4: conflicting rules, see line 2")
    invalid(b"\n# private\njarvis-spec 2", "Invalid spec at line 3: expected jarvis-spec 1")
    invalid(b"jarvis-spec 1\n" + b"".join(b"require f%d\n" % i for i in range(65)),
            "Invalid spec at line 66: more than 64 rules, split the file")
    invalid(b"# private\n", "Invalid spec: missing jarvis-spec 1 header")
    invalid(b"jarvis-spec 1\n", "Invalid spec: missing rules")
    invalid(b"x" * 65537, "Invalid or unreadable spec")

    # One mark at the start of the file is skipped. Anywhere else it is an ordinary character.
    bom = b"\xef\xbb\xbf"
    for ending in (b"\n", b"\r\n"):
        header = b"jarvis-spec 1" + ending
        comment = b"# reviewed" + ending
        for data in (bom + header, bom + comment + header, bom + ending + header):
            spec.write_bytes(data + b"require private" + ending)
            assert run(binary, "spec", "validate", spec) == b"Valid spec v1 (1 rules)\n"
            line = data.count(b"\n") + 1
            invalid(data + b"build private" + ending, f"Invalid spec at line {line}: unknown rule")
        for data, line in ((bom * 2 + header, 1), (comment + bom + header, 2), (b" " + bom + header, 1),
                           (bom[:2] + header, 1), (bom[1:] + header, 1)):
            invalid(data + b"require private", f"Invalid spec at line {line}: expected jarvis-spec 1")
        invalid(header + bom + b"require private", "Invalid spec at line 2: unknown rule")
        invalid(header + bom + comment, "Invalid spec at line 2: unknown rule")
        invalid(bom + header, "Invalid spec: missing rules")
    invalid(bom, "Invalid spec: missing jarvis-spec 1 header")
    invalid(bom + b"# private\n", "Invalid spec: missing jarvis-spec 1 header")

    # A trailing comment would become part of the name, so the exclusion could
    # never match. Reject it for forbid, where that mistake would report PASS.
    for operand in (b"*.o # objects", b"build # artifacts", b"build  #artifacts", b"build #",
                    b"*.o # see a/b", b"notes #1", b"# build",
                    # No-break spaces (U+00A0, U+202F) look like an ordinary space.
                    b"*.o\xc2\xa0# objects", b"build\xe2\x80\xaf# artifacts",
                    b"#\xc2\xa0build", b"#\xe2\x80\xafbuild", b"#\xc2\xa0"):
        for ending in (b"", b"\n", b"\r\n"):
            invalid(b"jarvis-spec 1\nrequire private\nforbid " + operand + ending,
                    "Invalid spec at line 3: inline comment in forbid rule")
    # Other spaces and zero-width characters look the same and are as easy to paste.
    # Raw bytes keep this independent of Python's own Unicode tables.
    spaces = (b"\xc2\x85", b"\xc2\xa0", b"\xe1\x9a\x80",
              *(b"\xe2\x80" + bytes([c]) for c in range(0x80, 0x8b)),
              b"\xe2\x80\xa8", b"\xe2\x80\xa9", b"\xe2\x80\xaf", b"\xe2\x81\x9f",
              b"\xe3\x80\x80")
    zero_width = (b"\xc2\xad", b"\xd8\x9c", b"\xe1\xa0\x8e",
                  *(b"\xe2\x80" + bytes([c]) for c in range(0x8b, 0x90)),
                  *(b"\xe2\x80" + bytes([c]) for c in range(0xaa, 0xaf)),
                  *(b"\xe2\x81" + bytes([c]) for c in range(0xa0, 0xb0)), b"\xef\xbb\xbf")
    joiners = (b"\xe2\x80\x8c", b"\xe2\x80\x8d")
    assert len(spaces) == 19 and len(zero_width) == 30
    for blank in (*spaces, *zero_width, b" "):
        for operand in (b"build" + blank, blank + b"build", b"*.o" + blank, blank + b"*.o",
                        blank, blank * 2, b"build" + blank + b"\r"):
            invalid(b"jarvis-spec 1\nforbid " + operand + b"\n",
                    "Invalid spec at line 2: space or invisible character at edge of forbid rule")
        for operand in (b"*.o" + blank + b"# objects", b"build" + blank + b"#",
                        b"#" + blank + b"x"):
            invalid(b"jarvis-spec 1\nforbid " + operand + b"\n",
                    "Invalid spec at line 2: inline comment in forbid rule")
        # Inside a name, only spaces and the two joiners have a legitimate use.
        if blank in zero_width and blank not in joiners:
            for operand in (b"a" + blank + b"b", b"*.a" + blank + b"b", b"*." + blank + b"o",
                            b"build" + blank + b"/x", b"a/" + blank + b"b"):
                invalid(b"jarvis-spec 1\nforbid " + operand + b"\n",
                        "Invalid spec at line 2: invisible character in forbid rule")
        else:
            spec.write_bytes(b"jarvis-spec 1\nforbid a" + blank + b"b\nforbid *.a" + blank +
                             b"b\n")
            run(binary, "spec", "validate", spec)
        if blank != b" ":
            # A mistyped requirement stays valid because it reports FAIL below.
            spec.write_bytes(b"jarvis-spec 1\nrequire a" + blank +
                             b"\nexecutable " + blank + b"b\n")
            run(binary, "spec", "validate", spec)
    # Rarer characters that show nothing, or only a gap, are refused inside too.
    for blank in "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\ufff9\U0001bca0\U0001d173":
        for operand in ("a" + blank + "b", "*.o" + blank + "x"):
            invalid(f"jarvis-spec 1\nforbid {operand}\n".encode(),
                    "Invalid spec at line 2: invisible character in forbid rule")
    # A joiner or selector needs a visible character before it.
    for mark in "\u200c\u200d\u180b\ufe0f\U000e0041":
        for operand in ("*." + mark + "o", "a/" + mark + "/b", "a/." + mark + "./b",
                        "a/" + mark + "b", "a\xa0" + mark + "b"):
            invalid(f"jarvis-spec 1\nforbid {operand}\n".encode(),
                    "Invalid spec at line 2: invisible character in forbid rule")
    for operand in ("\ufe0f", "\ufe0fbuild", "\u180b"):
        invalid(f"jarvis-spec 1\nforbid {operand}\n".encode(),
                "Invalid spec at line 2: invisible character in forbid rule")
    invalid(b"jarvis-spec 1\nrequire TP 1\nforbid TP\xc2\xa01\n",
            "Invalid spec at line 3: conflicting rules, see line 2")
    # Neighbouring code points and names sharing their final bytes are ordinary.
    for name in ("\xe0", "\u0160", "\u0420", "\u061b", "\u2010", "\u2027", "\u2030", "\u205e",
                 "\u2070", "\u3001", "\u1681", "\ufefc", "\u5b9f", "\u2764\ufe0f", "\U0001f468",
                 "\U0001f468\u200d\U0001f4bb",
                 "\u0646\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"):
        spec.write_text(f"jarvis-spec 1\nforbid {name}\nforbid *.{name}\nforbid #{name}\n"
                        f"forbid x{name}#1\n", encoding="utf-8")
        run(binary, "spec", "validate", spec)
    # Bytes that are not UTF-8 are never decoded past the end or taken for a space.
    for name in (b"\xa0", b"\xc2", b"\xe2", b"\xe2\x80", b"\xe2 \x80", b"\xe3\x80", b"\xef\xbb"):
        spec.write_bytes(b"jarvis-spec 1\nforbid " + name + b"\nforbid x" + name + b"\n")
        run(binary, "spec", "validate", spec)

    # Without that spacing # is a name byte. Other rules fail safely when nothing matches.
    for rule in (b"forbid a#b", b"forbid *.c#", b"forbid #main.c#", b"forbid a# b",
                 b"forbid a#\xc2\xa0b", b"forbid #\xc3\xa9t\xc3\xa9",
                 b"require notes #1", b"executable run #1"):
        spec.write_bytes(b"jarvis-spec 1\n" + rule + b"\n")
        run(binary, "spec", "validate", spec)

    # Quotes are matched literally, so a quoted exclusion could pass on a committed file.
    for name in (b'"build"', b"'main.o'", b'""', b"''", b'"*.o"'):
        invalid(b"jarvis-spec 1\nforbid " + name,
                "Invalid spec at line 2: quoted name in forbid rule")
    # Unpaired or inner quotes stay part of a name. Requirements are unchanged.
    spec.write_bytes(b"jarvis-spec 1\nforbid \"build\nforbid build'\nforbid \"x'\n"
                     b"forbid a\"b\"c\nforbid '\nforbid *.o\"\n"
                     b"require \"quoted\"\nexecutable 'run'\n")
    run(binary, "spec", "validate", spec)

    # A brace list is one literal name here, so its exclusion would always pass.
    for name in (b"*.{o,a}", b"{build,dist}", b"src/{a,b}.c", b"*.{o, a}", b"x{,.bak}",
                 b"{{a,b}}", b"{a}{b,c}", b"{\xc3\xa9,a}"):
        for ending in (b"", b"\r\n"):
            invalid(b"jarvis-spec 1\nrequire private\nforbid " + name + ending,
                    "Invalid spec at line 3: brace list in forbid rule, "
                    "write one rule per name or suffix")
    # A shell also reads {1..3} as several names.
    for name in (b"tp{1..2}", b"*.{1..3}", b"tp{01..10}/a.o", b"{a..c}", b"ex{-1..+2}",
                 b"f{1..9..2}", b"{{1..2}}", b"a{}{0..1}b"):
        invalid(b"jarvis-spec 1\nrequire private\nforbid " + name,
                "Invalid spec at line 3: brace list in forbid rule, "
                "write one rule per name or suffix")
    # Without that order the characters are part of a name. Requirements fail visibly.
    names = ("{{name}}", "a{b}", "*.c,v", "a, b", "a,{b}", "{a},b", "}a,b{", "{a,b", "*.{o}",
             "{..}", "{1..}", "{..2}", "{a..2}", "{ab..cd}", "{1.2}", "{1...3}", "{1..2..a}",
             "1..2", "{1..2", "{x}..{y}")
    spec.write_text("jarvis-spec 1\n" + "".join(f"forbid {name}\n" for name in names) +
                    "require {a,b}\nexecutable x.{c,d}\n")
    assert run(binary, "spec", "validate", spec) == b"Valid spec v1 (22 rules)\n"

    # An allow rule takes a path, *.SUFFIX or DIR/*.SUFFIX and nothing else.
    allowed = "unsupported wildcard, only allow *.SUFFIX and allow DIR/*.SUFFIX are accepted"
    braces = "brace list in allow rule, write one rule per name or suffix"
    for name, reason in (("*", allowed), ("src/*", allowed), ("**/*.c", allowed), ("*.", allowed),
                         ("src/*.", allowed), ("src/*.c/x", allowed), ("*.c/", allowed),
                         ("*/x.c", allowed), ("*/*.c", allowed), ("src/a*.c", allowed),
                         ("src/*.c*", allowed), ("s?c/*.c", allowed), ("[ab].c", allowed),
                         ("*~", allowed), ("*.{c,h}", braces), ("src/*.{c,h}", braces),
                         ("{a,b}", braces), ("tp{1..2}", braces), ("tp{1..2}/*.c", braces),
                         ("src/", "trailing slash in path"),
                         ("/src", "leading slash in path"), ("/*.c", "leading slash in path"),
                         ("./*.c", component), ("a//*.c", component), ("../*.c", component),
                         (".", component), ("src\\*.c", "backslash in path"), (" src", edge),
                         ("src/*.c ", edge), ("", "missing operand"),
                         ("a" * 4096, "path longer than 4095 bytes")):
        invalid(f"jarvis-spec 1\nrequire private\nallow {name}\n".encode(),
                "Invalid spec at line 3: " + reason)
    invalid(b"jarvis-spec 1\nallow src\nforbid x\nallow src",
            "Invalid spec at line 4: duplicate path, see line 2")
    invalid(b"jarvis-spec 1\nallow a\nrequire b\nforbid b",
            "Invalid spec at line 4: conflicting rules, see line 3")
    # Permission contradicts no other rule, in any order. A wrong name fails visibly later.
    for rules in (("allow src", "require src/main.c", "forbid src/main.o", "forbid *.o"),
                  ("allow *.o", "forbid *.o"), ("allow run", "executable run"),
                  ("allow src", "allow src/*.c", "allow *.c"), ("allow a/b/*.tar.gz",),
                  ('allow "src"', "allow *.c # sources", "allow a\u200bb", "allow {{x}}")):
        for lines in (rules, rules[::-1]):
            spec.write_text("jarvis-spec 1\n" + "\n".join(lines), encoding="utf-8")
            assert run(binary, "spec", "validate", spec) == b"Valid spec v1 (%d rules)\n" % len(lines)
    for count in (64, 65):
        spec.write_text("jarvis-spec 1\n" + "".join(f"allow f{i}\n" for i in range(count)))
        run(binary, "spec", "validate", spec, code=0 if count == 64 else 64)
    assert b"allow DIR/*.ext" in overview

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
    data = spec.read_bytes()
    for start in (bom, bom + b"jarvis-spec 1\r\n"):  # Before a comment and before the header.
        spec.write_bytes(start + (data if start == bom else data.split(b"\r\n", 2)[2]))
        assert receipt("--require", "tests/data.bin") == checks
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
    # A trailing comment on a requirement names a missing file and never passes.
    spec.write_text("jarvis-spec 1\nrequire Makefile # build\nexecutable tests/run.sh # tests\n")
    checks = receipt(code=1)
    assert checks["required_file", "Makefile # build"] == "FAIL"
    assert checks["executable_file", "tests/run.sh # tests"] == "FAIL"
    spec.write_bytes(b"jarvis-spec 1\nrequire Makefile\xc2\xa0\n"
                     b"executable \xe2\x80\x8btests/run.sh\n")
    checks = receipt(code=1)
    # Reports map each original byte to one code point.
    assert checks["required_file", "Makefile\xc2\xa0"] == "FAIL"
    assert checks["executable_file", "\xe2\x80\x8btests/run.sh"] == "FAIL"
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

    # Only committed regular files satisfy rules, even when a link leads to one.
    cwd = tmp / "entries"
    cwd.mkdir()
    run("git", "init", "-b", "main")
    for repo in (cwd / "real", cwd / "vendor"):
        repo.mkdir()
        (repo / "run.sh").write_text("fixture\n")
        (repo / "run.sh").chmod(0o755)
    identity = ("-c", "user.name=Fixture", "-c", "user.email=a@example.invalid")
    run("git", "-C", "vendor", "init", "-b", "main")
    run("git", "-C", "vendor", "add", ".")
    run("git", "-C", "vendor", *identity, "commit", "-m", "module")
    (cwd / "link").symlink_to("real/run.sh")
    (cwd / "dirlink").symlink_to("real")
    run("git", "add", ".")
    run("git", *identity, "commit", "-m", "entries")
    modes = {line.split(b"\t")[1]: line[:6]
             for line in run("git", "ls-tree", "-r", "HEAD").splitlines()}
    assert modes == {b"dirlink": b"120000", b"link": b"120000",
                     b"real/run.sh": b"100755", b"vendor": b"160000"}
    run("git", "clone", "--bare", ".", tmp / "entries.git")
    run("git", "remote", "add", "origin", tmp / "entries.git")
    paths = ("link", "vendor", "dirlink/run.sh")
    # A path below a link is not a committed entry, so forbid does not match it.
    for kind, check_id, expected in (
            ("require", "required_file", ("FAIL", "FAIL", "FAIL")),
            ("executable", "executable_file", ("FAIL", "FAIL", "FAIL")),
            ("forbid", "forbidden_path", ("FAIL", "FAIL", "PASS"))):
        spec.write_text("jarvis-spec 1\n" + "".join(f"{kind} {p}\n" for p in paths))
        wanted = {(check_id, p): status for p, status in zip(paths, expected)}
        local = json.loads(run(binary, "spec", "check", spec, "--json", code=1))
        # The local report also says that the gitlink contents were not read.
        assert {(c["id"], c["detail"]): c["status"] for c in local["checks"][1:]} == {
            **wanted, ("submodules", "not inspected"): "SKIPPED"}, (kind, local)
        remote = receipt(code=1)
        assert {key: remote.get(key) for key in wanted} == wanted, (kind, remote)
    print("ok rules on symlinks, a gitlink and a path below a symlinked directory")

    # Accepted characters that a reader cannot see never hide a committed name.
    cwd = tmp / "lookalikes"
    cwd.mkdir()
    run("git", "init", "-b", "main")
    persian = "\u0646\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"
    coder = "\U0001f468\u200d\U0001f4bb"
    heart = "\u2764\ufe0f"
    (cwd / "build").mkdir()
    for name in ("build/x", "main.o", "TP 1", "nb\xa0sp", persian, coder, heart, "plain\u2764"):
        (cwd / name).touch()
    run("git", "add", ".")
    run("git", "update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",vendor")
    run("git", *identity, "commit", "-m", "lookalikes")

    def forbidden(operand):
        spec.write_text(f"jarvis-spec 1\nforbid {operand}\n", encoding="utf-8")
        proc = sp.run([binary, "spec", "check", spec, "--json"], cwd=cwd, env=env,
                      capture_output=True, timeout=12)
        row = json.loads(proc.stdout)["checks"][1]
        assert row["detail"] == operand.encode().decode("latin-1")
        assert proc.returncode == {"PASS": 0, "FAIL": 1, "UNKNOWN": 2}[row["status"]]
        return row["status"]

    for operand in ("bu\u200cild", "build\u200d/x", "build\ufe0f", "build\U000e0041", "*.o\ufe0f",
                    "ma\u200din.o", "TP\xa01", "TP\u202f1", "TP\u30001", "nb\xa0sp", "nb\u2009sp",
                    persian, persian.replace("\u200c", "\u200d"), coder, heart, "plain" + heart):
        assert forbidden(operand) == "FAIL", ascii(operand)
    for operand in ("vendor\u200c/main.o", "ven\u200ddor/a/b"):
        assert forbidden(operand) == "UNKNOWN", ascii(operand)
    # A match elsewhere is not weakened by a submodule that looks the same.
    run("git", "update-index", "--add", "--cacheinfo",
        "100644," + run("git", "rev-parse", ":main.o").decode().strip() + ",mod/a")
    run("git", "update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",mo\u200dd")
    run("git", *identity, "commit", "-m", "both")
    assert forbidden("mod\u200c/a") == "FAIL"
    # Other names, partial names and longer names stay unrelated.
    for operand in ("bu\u200cil", "u\u200cild", "build\u200cx", "*.\u0646\u200c\u0645", "TP\xa02",
                    "T\xa0P 1", "*.x\xa0o", "vendo\u200d/main.o", "vendor\u200cs/main.o",
                    # Without an unseen character the comparison stays exact.
                    "nb sp", persian.replace("\u200c", ""), "\u2764"):
        assert forbidden(operand) == "PASS", ascii(operand)
    print("ok unseen characters in exclusions are refused or compared by appearance")

    # A byte order mark before #! hides it from the system. No script is started.
    cwd = tmp / "marks"
    cwd.mkdir()
    run("git", "init", "-b", "main")
    run("git", "config", "core.autocrlf", "false")
    returned = "first line ends with a carriage return; the script may not start on Linux or macOS"
    marked = "a UTF-8 byte order mark comes before #!; the script may not start on Linux or macOS"
    both = ("a UTF-8 byte order mark comes before #! and the first line ends with a carriage "
            "return; the script may not start on Linux or macOS")
    line, crlf = b"#!/usr/bin/env python3\n", b"#!/usr/bin/env python3\r\n"
    scripts = {
        "marked": (bom + line + b"print()\n", marked), "both": (bom + crlf, both),
        "later-returns": (bom + line + b"print()\r\n", marked), "no-end": (bom + b"#!", marked),
        "no-newline": (bom + b"#!/bin/sh\r", marked), "shortest-both": (bom + b"#!\r\n", both),
        "returned": (crlf, returned), "plain": (line, None),
        "three-bytes": (bom, None), "no-shebang": (bom + b"print()\n", None),
        "no-shebang-crlf": (bom + b"print()\r\n", None), "hash-only": (bom + b"#\r\n", None),
        "late-shebang": (bom + b"\n" + line, None), "two-marks": (bom * 2 + line, None),
        "one-byte-mark": (bom[:1] + line, None), "two-byte-mark": (bom[:2] + line, None),
        "two-byte-mark-crlf": (bom[:2] + crlf, None), "cut-at-start": (bom[1:] + crlf, None),
        "mark-alone-cut": (bom[:2], None),
    }
    for name, (data, _) in scripts.items():
        (cwd / name).write_bytes(data)
        (cwd / name).chmod(0o755)
    (cwd / "required").write_bytes(bom + crlf)
    run("git", "add", ".")
    run("git", *identity, "commit", "-m", "marks")
    run("git", "clone", "--bare", ".", tmp / "marks.git")
    run("git", "remote", "add", "origin", tmp / "marks.git")
    spec.write_text("jarvis-spec 1\n" + "".join(f"executable {name}\n" for name in scripts) +
                    "require required\n")
    wanted = {name: hint for name, (_, hint) in scripts.items()}
    wanted["required"] = None
    for command in (("spec", "check", spec), ("receipt", "--spec", spec)):
        report = json.loads(run(binary, *command, "--json"))
        rows = [c for c in report["checks"] if c["id"] in ("required_file", "executable_file")]
        assert report["exit_code"] == 0 and {c["status"] for c in rows} == {"PASS"}, report
        assert {c["detail"]: c.get("hint") for c in rows} == wanted, (command, rows)
        # In text, each hint is on the line after its rule.
        lines = run(binary, *command).decode().splitlines()
        found = {}
        for row, after in zip(lines, lines[1:] + [""]):
            words = row.split()
            if len(words) > 2 and words[1] in ("required_file", "executable_file"):
                assert words[0] == "PASS" and words[-1] not in found, row
                found[words[-1]] = (after[len("  hint: "):]
                                    if after.startswith("  hint: ") else None)
        assert found == wanted, (command, found)
    print("ok a byte order mark before #! is named, with a carriage return or alone")
