"""Receipt and departure judge committed symbolic links without following them."""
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
MARKER = "private-target"


def git(cwd, *args, data=None):
    return sp.run(["git", "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  input=data, check=True, capture_output=True, timeout=30).stdout.strip()


def rows(cwd, command, code=None, **extra):
    """Statuses of the outside_links rows of a report."""
    for args in ((command,), (command, "--json")):
        proc = sp.run([binary, *args], cwd=cwd, env=env | extra, capture_output=True, timeout=30)
        assert MARKER.encode() not in proc.stdout + proc.stderr, "target printed"
        assert not proc.stderr and code in (None, proc.returncode), (args, proc.stdout)
    report = json.loads(proc.stdout)
    assert report["exit_code"] == proc.returncode
    return [c["status"] for c in report["checks"] if c["id"] == "outside_links"]


def both(expected, code=None, cwd=None):
    for command in ("receipt", "departure"):
        found = rows(cwd or repo, command, code)
        assert found == expected, (command, found, expected)


def commit(cwd=None):
    git(cwd or repo, "commit", "-qm", "fixture")
    git(cwd or repo, "push", "-q", "origin", "HEAD:main")


def record(*links, cwd=None):
    """Commit links as Git objects, since the system refuses some of them."""
    where = cwd or repo
    git(where, "read-tree", base)
    lines = b""
    for path, target in links:
        blob = git(where, "hash-object", "-w", "--stdin", data=target)
        lines += b"120000 " + blob + b"\t" + path + b"\0"
    git(where, "update-index", "-z", "--index-info", data=lines)
    commit(where)


def judged(target, expected, path=b"link"):
    record((path, target))
    both(expected)


with tempfile.TemporaryDirectory(prefix="jalonne-links-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    server, repo, library = tmp / "server.git", tmp / "work", tmp / MARKER
    git(tmp, "init", "-q", "--bare", "-b", "main", str(server))
    git(server, "config", "uploadpack.allowFilter", "true")
    git(server, "config", "receive.autogc", "false")
    git(tmp, "init", "-q", "-b", "main", str(repo))
    git(repo, "remote", "add", "origin", str(server))
    library.mkdir()
    (library / "ft.c").write_text("int f;\n")
    (repo / "src/deep").mkdir(parents=True)
    (repo / "Makefile").write_text("all:\n")
    (repo / "src/deep/main.c").write_text("int main;\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    git(repo, "push", "-qu", "origin", "main")
    base = git(repo, "rev-parse", "HEAD").decode()
    both([], 0)

    # The reported case, in a real clean worktree.
    (repo / "libft").symlink_to(f"../{MARKER}")
    both([], 1)  # Untracked: the commit is still clean.
    git(repo, "add", ".")
    commit()
    both(["WARNING"], 1)
    # The commit decides, in both directions, not the worktree.
    (repo / "libft").unlink()
    (repo / "libft").symlink_to("src")
    both(["WARNING"], 1)
    git(repo, "add", ".")
    commit()
    both([], 0)
    (repo / "libft").unlink()
    (repo / "libft").symlink_to(f"/{MARKER}")
    both([], 1)
    # Receipt reads the submitted commit, departure the current one.
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "not pushed")
    assert rows(repo, "receipt", 1) == [] and rows(repo, "departure", 1) == ["WARNING"]
    git(repo, "push", "-q", "origin", "main")
    (repo / "libft").unlink()
    git(repo, "rm", "-q", "--cached", "libft")
    git(repo, "commit", "-qm", "removed locally")
    assert rows(repo, "receipt", 1) == ["WARNING"] and rows(repo, "departure", 1) == []
    # So the hint of receipt names the submitted commit, not HEAD or the index.
    proc = sp.run([binary, "receipt", "--json"], cwd=repo, env=env, capture_output=True, timeout=30)
    checks = {c["id"]: c for c in json.loads(proc.stdout)["checks"]}
    hint = "with the remote_commit ID, find mode 120000 with git ls-tree -r --full-tree ID"
    assert checks["outside_links"]["hint"] == hint, checks["outside_links"]
    plain = sp.run([binary, "receipt"], cwd=repo, env=env, capture_output=True, timeout=30).stdout
    assert f"  hint: {hint}\n".encode() in plain, plain
    command = hint[hint.index("git "):].replace("ID", checks["remote_commit"]["detail"]).split()
    assert b"120000 blob" in git(repo, *command[1:]) and b"120000" not in git(repo, "ls-tree", "-r", "HEAD")
    git(repo, "push", "-q", "origin", "main")
    both([], 0)
    print("ok links are judged in the submitted or current commit")

    outside, name = ["WARNING"], MARKER.encode()
    for path, target, expected in (
            (b"link", b"/" + name, outside),
            (b"link", b"..", outside),
            (b"link", b"../work/Makefile", outside),  # Depends on the folder name.
            (b"link", b"src/../../" + name, outside),
            (b"link", b".//./../" + name, outside),
            (b"src/link", b"../../" + name, outside),
            (b"src/deep/link", b"../../../" + name, outside),
            (b"src/deep/link", b"../../..", outside),
            (b"link", b".", []),
            (b"link", b"src/../Makefile", []),
            (b"src/link", b"..", []),
            (b"src/deep/link", b"../../Makefile", []),
            (b"src/deep/link", b"..//.././Makefile", []),
            (b"link", name, []),  # Dangling, but inside.
            # Names that only resemble a parent folder, and odd bytes.
            (b"link", b"...", []), (b"link", b"..a/b", []), (b"link", b"..\n", []),
            (b"link", b" /x", []), (b"link", b"\xff\xfe\n/..", []),
            (b"link", b"\xff/../../" + name, outside),
            (b"a\tb\n\xff/link", b"..", []), (b"a\tb\n\xff/link", b"../..", outside),
            # A checkout stops at the first NUL.
            (b"link", b"src\0/../../..", []), (b"link", b"..\0src", outside),
            (b"link", b"", []),
            (b"link", b"a" * 4095, []), (b"link", b"../" + b"a" * 4092, outside),
            (b"link", b"/" * 4096, ["UNKNOWN"]),
            (b"link", b"x" * (2 * 1024 * 1024), ["UNKNOWN"])):
        judged(target, expected, path)
    # A path of a Windows drive or share, or a climb written with backslashes. Each text
    # is recorded as an object, so no system has to accept it as a real link.
    for path, target, expected in (
            (b"link", b"C:/Users/" + name, outside), (b"link", b"c:\\Users\\" + name, outside),
            (b"src/link", b"Z:\\", outside), (b"link", b"\\\\server\\share\\" + name, outside),
            (b"link", b"\\" + name, outside), (b"link", b"..\\..\\" + name, outside),
            (b"src/deep/link", b"..\\..\\..\\" + name, outside),
            (b"src/deep/link", b"../..\\../" + name, outside),
            (b"link", b"src\\..\\..\\" + name, outside),
            (b"link", b"src\\deep/../../" + name, outside),  # One folder here, two on Windows.
            # Inside on every system, or only similar to such a path.
            (b"src/deep/link", b"..\\..\\Makefile", []), (b"link", b"src\\deep\\main.c", []),
            (b"link", b"C:", []), (b"link", b"C:data", []), (b"link", b"src/C:/data", []),
            (b"link", b"CC:/data", []), (b"link", b"1:/data", []), (b"link", b"..data\\x", []),
            (b"link", b"C\0:/data", [])):
        judged(target, expected, path)
    # A chain is reported through the link that leaves.
    record((b"first", b"second"), (b"second", b"../" + name))
    both(["WARNING"])
    # Certain and missing evidence are both reported, whatever their order.
    for order in (b"ab", b"ba"):
        record((order[:1], b"x" * 5000), (order[1:], b"/" + name))
        both(["UNKNOWN", "WARNING"], 2)
    print("ok targets are judged by their text")

    # `git branch "$name" "$(git rev-parse HEAD)"` with an empty name creates such a ref.
    # Git then warns that the ID is ambiguous, but still reads the commit.
    for links, expected, code in (((), [], 0), (((b"link", b"../" + name),), ["WARNING"], 1)):
        record(*links)
        git(repo, "reset", "-q", "--hard")
        head = git(repo, "rev-parse", "HEAD").decode()
        for kind in ("branch", "tag"):
            git(repo, kind, head)
            both(expected, code)
            git(repo, kind, "-d", head)
    print("ok a ref named after the commit ID changes nothing")

    # Thousands of links need a few Git processes, not one each.
    shim = tmp / "bin"
    shim.mkdir()
    calls = tmp / "calls"
    (shim / "git").write_text('#!/bin/sh\ncase " $* " in *" --batch "*) echo >> "$CALLS" ;; esac\n'
                              'exec "$REAL_GIT" "$@"\n')
    (shim / "git").chmod(0o700)
    counted = dict(PATH=f"{shim}{os.pathsep}{env['PATH']}", CALLS=str(calls),
                   REAL_GIT=shutil.which("git"))
    inside = git(repo, "hash-object", "-w", "--stdin", data=b"../Makefile").decode()
    leaving = git(repo, "hash-object", "-w", "--stdin", data=b"../../" + name).decode()

    def many(count, last):
        git(repo, "read-tree", base)
        git(repo, "update-index", "--index-info", data="".join(
            f"120000 {inside if i < count else last}\tlinks/{i:05}\n"
            for i in range(count + 1)).encode())
        commit()

    many(100, inside)
    calls.write_text("")
    assert rows(repo, "departure", **counted) == []
    assert len(calls.read_text()) == 2, "one process per report"
    many(5000, inside)
    both([])
    many(5000, leaving)
    calls.write_text("")
    assert rows(repo, "receipt", **counted) == ["WARNING"]
    assert len(calls.read_text()) < 200, "too many processes"
    many(20000, inside)
    both(["UNKNOWN"], 2)
    print("ok many links share Git processes")

    # A damaged reply or listing is never clean.
    record((b"link", b"Makefile"))
    warn = '"$REAL_GIT" "$@"; echo >&2 warning:'
    for match, reply in (("--batch", "exit 0"), ("--batch", "exit 1"),
                         ("--batch", f"echo {inside} blob 1; echo x"),
                         ("--batch", "echo $(cat) blob 9; printf Makefile"),
                         ("--batch", "echo $(cat) tree 0; echo"),
                         ("--batch", "echo $(cat) blob 1; echo x; echo extra"),
                         ("--batch", "head -c 2000000 /dev/zero"),
                         ("ls-tree -r -z --full-tree", "exit 1"),
                         ("ls-tree -r -z --full-tree", f"{warn} \"refname 'main' is ambiguous.\""),
                         ("ls-tree -r -z --full-tree", f"{warn} 'unknown'"),
                         ("ls-tree -r -z --full-tree", "printf '120000 blob '"),
                         ("ls-tree -r -z --full-tree", f"printf '120000 blob {inside}\\tlink'"),
                         ("ls-tree -r -z --full-tree", f"printf '120000 blob {inside}\\t\\0'")):
        (shim / "git").write_text(f'#!/bin/sh\ncase "$* " in *"{match} "[!-]*|*"{match} --buffer "*) '
                                  f'{reply}; exit ;; esac\nexec "$REAL_GIT" "$@"\n')
        for command in ("receipt", "departure"):
            assert rows(repo, command, 2, **counted) == ["UNKNOWN"], (match, reply, command)
    print("ok damaged replies stay unknown")

    # A sparse index hides folders, but not from the commit.
    record((b"src/deep/link", b"../../../" + name))
    sparse = tmp / "sparse"
    git(tmp, "clone", "-q", str(server), str(sparse))
    (sparse / "other").mkdir()
    (sparse / "other/file").write_text("x\n")
    git(sparse, "add", ".")
    commit(sparse)
    git(sparse, "sparse-checkout", "set", "--cone", "--sparse-index", "other")
    assert b"040000" in git(sparse, "ls-files", "--sparse", "--stage")
    assert not (sparse / "src").exists()
    both(["WARNING"], 1, sparse)

    # A partial clone without the link text stays unknown and fetches nothing.
    partial = tmp / "partial"
    git(tmp, "clone", "-q", "--filter=blob:none", "--no-checkout", server.as_uri(), str(partial))
    missing = ("rev-list", "--objects", "--missing=print", "HEAD")
    before = git(partial, "--no-lazy-fetch", *missing)
    assert b"\n?" in before
    both(["UNKNOWN"], 2, partial)
    assert git(partial, "--no-lazy-fetch", *missing) == before, "objects were fetched"
    # With only the ordinary files missing, the answer is complete.
    git(partial, "cat-file", "-p", "HEAD:src/deep/link")
    both(["WARNING"], None, partial)
    print("ok sparse and partial clones")

    # Object IDs of the other width.
    wide = tmp / "wide"
    git(tmp, "init", "-q", "--object-format=sha256", str(wide))
    (wide / "in").symlink_to("Makefile")
    git(wide, "add", ".")
    git(wide, "commit", "-qm", "inside")
    assert rows(wide, "departure") == []
    (wide / "out").symlink_to(f"../{MARKER}")
    git(wide, "add", ".")
    git(wide, "commit", "-qm", "outside")
    assert rows(wide, "departure") == ["WARNING"]
    # Without a commit there is nothing to judge.
    empty = tmp / "empty"
    git(tmp, "init", "-q", str(empty))
    both([], 2, empty)

    # A closed standard input must not be confused with the list for Git.
    for closed in ("<&-", "2>&-", "<&- 2>&-"):
        proc = sp.run(["sh", "-c", f'"$0" departure {closed}', binary], cwd=repo, env=env,
                      capture_output=True, timeout=30)
        assert b"WARNING  outside_links" in proc.stdout, (closed, proc.stdout)
        assert b"unreadable" not in proc.stdout, (closed, proc.stdout)
    print("ok object formats, empty repository and closed streams")

    # A sparse partial clone lacks both a harmless link and .gitmodules. The report
    # names the cause and a command that works. Nothing is fetched before it.
    inner = "1" * 40
    git(repo, "fetch", "-q")  # Another clone pushed.
    git(repo, "reset", "-q", "--soft", "origin/main")
    git(repo, "read-tree", base)
    link = git(repo, "hash-object", "-w", "--stdin", data=b"src").decode()
    modules = git(repo, "hash-object", "-w", "--stdin", data=b'[submodule "lib"]\n\tpath = lib\n'
                  b"\turl = https://example.invalid/lib\n").decode()
    git(repo, "update-index", "--index-info", data=(
        f"120000 {link}\tweb/current\n100644 {modules}\t.gitmodules\n"
        f"160000 {inner}\tlib\n").encode())
    commit()

    def sparse_clone(name):
        cwd = tmp / name
        git(tmp, "clone", "-q", "--filter=blob:none", "--no-checkout", server.as_uri(), str(cwd))
        # A checkout before this would fetch the files of the root folder.
        git(cwd, "sparse-checkout", "set", "--no-cone", "/src/")
        git(cwd, "checkout", "-q", "main")
        assert not git(cwd, "status", "--porcelain")
        return cwd

    def details(cwd, command, code, **extra):
        proc = sp.run([binary, command, "--json"], cwd=cwd, env=env | extra,
                      capture_output=True, timeout=30)
        assert proc.returncode == code and not proc.stderr, proc
        return {c["id"]: (c["status"], c["detail"], c.get("hint"))
                for c in json.loads(proc.stdout)["checks"]
                if c["id"] in ("outside_links", "embedded_repos")}

    def sweep(cwd, code):
        plain, raw = (sp.run([binary, "sweep", *args], cwd=cwd, env=env, capture_output=True,
                             timeout=30) for args in ((), ("--json",)))
        assert plain.returncode == raw.returncode == code, (plain, raw)
        return plain.stdout.decode(), json.loads(raw.stdout)["projects"][0]

    def shell(cwd, command):
        sp.run(["sh", "-c", command], cwd=cwd, env=env, check=True, capture_output=True, timeout=30)

    absent = {"outside_links": "symbolic links not fetched by this partial clone",
              "embedded_repos": ".gitmodules not fetched by this partial clone"}
    fetch_links = ("git ls-tree -r --full-tree HEAD | awk '/^120000/{print $3}' | "
                   "git cat-file --batch-check")
    fetch_modules = "git show HEAD:.gitmodules"
    guide = (Path(__file__).resolve().parent.parent / "docs/departure.md").read_text()
    thin = sparse_clone("thin")
    before = git(thin, "--no-lazy-fetch", *missing)
    assert f"?{link}".encode() in before and f"?{modules}".encode() in before
    # Without this option, git fetch can read .gitmodules to look for submodules.
    git(thin, "fetch", "-q", "--no-recurse-submodules")
    for command in ("receipt", "departure"):
        found = details(thin, command, 2)
        assert {k: v[:2] for k, v in found.items()} == {
            k: ("UNKNOWN", text) for k, text in absent.items()}, found
        assert command == "departure" or all("remote_commit ID" in v[2] for v in found.values())
    text = sp.run([binary, "departure"], cwd=thin, env=env, capture_output=True,
                  timeout=30).stdout.decode()
    for command in (fetch_links, fetch_modules):
        assert command in text and command in guide, (command, text)
    sp.run([binary, "pause"], cwd=thin, env=env, check=True, capture_output=True, timeout=30)
    plain, row = sweep(thin, 2)
    assert "embedded repositories unknown (.gitmodules not fetched)" in plain, plain
    assert fetch_modules in plain, plain
    assert row["embedded_repos"] is None and row["reason"] == "query_failed", row
    assert git(thin, "--no-lazy-fetch", *missing) == before, "objects were fetched"

    # Each command settles its own check, also from a subfolder.
    shell(thin / "src", fetch_links)
    for command in ("receipt", "departure"):
        assert details(thin, command, 2).keys() == {"embedded_repos"}
    shell(thin / "src", fetch_modules)
    for command in ("receipt", "departure"):
        assert details(thin, command, 0) == {}
    plain, row = sweep(thin, 0)
    assert "not fetched" not in plain and row["embedded_repos"] is False, plain

    # Damage is not an object left out by the filter, even in a partial clone.
    unread = {"departure": {"outside_links": "symbolic links of the current commit unreadable",
                            "embedded_repos": "index or .gitmodules unavailable"},
              "receipt": {"outside_links": "symbolic links of the target commit unreadable",
                          "embedded_repos": ".gitmodules of the target commit unreadable"}}

    def damaged(cwd, ids):
        for command, expected in unread.items():
            found = details(cwd, command, 2)
            for check in ids:
                assert found[check] == ("UNKNOWN", expected[check], None), (command, found)
        if "embedded_repos" in ids:
            assert "not fetched" not in sweep(cwd, 2)[0]

    def loose(cwd, name):
        return cwd / ".git/objects" / name[:2] / name[2:]

    # The file of a promised object is here, but holds something else.
    for content in (b"", b"damaged"):
        for name in (link, modules):
            path = loose(thin, name)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
        packs = thin / ".git/objects/pack"
        holding = [p for p in packs.glob("*.idx") if any(
            name.encode() in git(thin, "show-index", data=p.read_bytes()) for name in (link, modules))]
        for index in holding:  # Git would read the good copy in the pack.
            for part in packs.glob(index.stem + ".*"):
                part.unlink()
        damaged(thin, unread["departure"])
    for name in (link, modules):
        loose(thin, name).unlink()
    assert details(thin, "departure", 2)["outside_links"][1] == absent["outside_links"]

    # An object made here and then lost was never promised by the server.
    lost_link = git(thin, "hash-object", "-w", "--stdin", data=b"src/deep").decode()
    git(thin, "update-index", "--add", "--cacheinfo", f"120000,{lost_link},web/mine")
    commit(thin)
    loose(thin, lost_link).unlink()
    damaged(thin, ["outside_links"])
    assert details(thin, "departure", 2)["embedded_repos"][1] == absent["embedded_repos"]
    lost = git(thin, "hash-object", "-w", "--stdin", data=b"[core]\n").decode()
    git(thin, "update-index", "--cacheinfo", f"100644,{lost},.gitmodules")
    commit(thin)
    loose(thin, lost).unlink()
    damaged(thin, unread["departure"])
    for command, expected in unread.items():  # A path from the top, not from here.
        assert details(thin / "src", command, 2)["embedded_repos"][1] == expected["embedded_repos"]

    # Without an answer about the server's promise, nothing is claimed.
    git(repo, "push", "-qf", "origin", "HEAD:main")
    fresh = sparse_clone("fresh")
    (shim / "git").write_text('#!/bin/sh\ncase " $* " in *" --missing=allow-promisor "*) exit 1 ;; '
                              'esac\nexec "$REAL_GIT" "$@"\n')
    for command, expected in unread.items():
        found = details(fresh, command, 2, **counted)
        assert {k: v[1] for k, v in found.items()} == expected, found
    # A commit with another certain gap stays unknown for that reason.
    git(repo, "update-index", "--add", "--cacheinfo", "120000," + git(
        repo, "hash-object", "-w", "--stdin", data=b"x" * 5000).decode() + ",web/long")
    commit()
    git(fresh, "pull", "-q")
    git(fresh, "cat-file", "-e", "HEAD:web/long")
    git(fresh, "cat-file", "-p", "HEAD:web/long")
    assert details(fresh, "departure", 2)["outside_links"][1] == unread["departure"]["outside_links"]
    print("ok objects that a partial clone did not fetch are told from damaged ones")
