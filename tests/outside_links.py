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
