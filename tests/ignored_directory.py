"""Departure, receipt and pause from a directory that the repository ignores."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from fixture_files import same_advice

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def git(*args, cwd=None):
    # Setup writers must finish before the byte-for-byte comparison starts.
    sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=cwd or repo,
           check=True, capture_output=True, timeout=15)


def files():
    return {p.relative_to(repo): p.read_bytes() for p in repo.rglob("*") if p.is_file()}


def j(cwd, code, *args):
    before = files()
    proc = sp.run([binary, *args], env=env, cwd=cwd, capture_output=True, text=True, timeout=30)
    assert files() == before, "inspection changed the fixture"
    assert proc.returncode == code and not proc.stderr, (args, proc)
    return proc.stdout


def checks(cwd, code, *args):
    report = json.loads(j(cwd, code, *args, "--json"))
    assert report["schema"] == 1 and report["exit_code"] == code, report
    return {c["id"]: c for c in report["checks"]}


def folder(name):
    path = repo / name
    path.mkdir(parents=True)
    (path / "main.c").write_text("int main(void) {}\n")
    return path


def ignored(path, name="."):
    row = checks(path, 1, "departure")["directory"]
    assert row["status"] == "WARNING" and row["detail"] == \
        f"files here are not in Git. Run git check-ignore -v {name} to see why", row
    plain = j(path, 1, "departure")
    # The caller may stand below the project, so never suggest git init "here".
    assert "git init in its\n         top directory" in plain and "init here" not in plain
    assert "private-" not in plain, plain
    # The wrapped advice stays one string, with its line break.
    assert "git init in its\ntop directory" in row["hint"] and "private-" not in row["hint"], row
    same_advice(plain, json.loads(j(path, 1, "departure", "--json"))["checks"])
    # Like untracked files, this needs review even when the revision matches.
    row = checks(path, 1, "receipt")["directory"]
    assert row["status"] == "WARNING" and "j departure" in row["detail"], row
    assert "private-" not in row["detail"], row
    plain = j(path, 0, "pause")
    assert "Warning  Git ignores this directory" in plain and "j departure" in plain, plain
    assert paused(path) is True
    print("ignored", path.relative_to(repo))


def paused(path):
    """The answer of pause JSON. The exit code and the other members never depend on it."""
    report = json.loads(j(path, 0, "pause", "--json"))
    assert set(report) == {"schema", "session", "note_cleared", "project_dropped", "operation",
                           "submodule_files", "submodule_no_commit", "changes_reason",
                           "directory_ignored"}, report
    assert report["session"]["root"] == str(repo), report
    return report["directory_ignored"]


def included(path, code=0):
    assert "directory" not in checks(path, code, "departure")
    assert "directory" not in checks(path, code, "receipt")
    assert "Warning" not in j(path, 0, "pause")
    assert paused(path) is False
    print("included", path.relative_to(repo))


with tempfile.TemporaryDirectory(prefix="jalonne-ignored-") as home:
    root = Path(home).resolve()
    repo = root / "repo"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_STATE_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    git("init", "--bare", "-b", "main", root / "remote.git", cwd=root)
    git("init", "-b", "main", repo, cwd=root)
    rules = repo / ".gitignore"
    rules.write_text("private-work/\nopen/*\n!open/kept/\n")
    project = folder("private-work/project [1]*")
    forced = folder("private-work/forced")
    tracked = folder("tracked")
    kept = folder("open/kept")
    git("add", ".")
    git("add", "--force", "private-work/forced/main.c")
    git("commit", "-m", "base")
    git("remote", "add", "origin", root / "remote.git")
    git("push", "-u", "origin", "main")

    ignored(project)
    ignored(folder("private-work/project [1]*/src"))
    local = folder("private-local")
    (repo / ".git/info").mkdir(exist_ok=True)
    (repo / ".git/info/exclude").write_text("private-local\n")
    ignored(local)
    # Git matches a directory against its own rule for everything inside it.
    own = folder("private-own")
    (own / ".gitignore").write_text("*\n")
    ignored(own)

    for path in (repo, tracked, forced, kept, kept.parent):
        included(path)
    (repo / "empty").mkdir()
    included(repo / "empty")
    # The pattern matches the directory, but another rule keeps files visible.
    shown = folder("shown")
    (shown / ".gitignore").write_text("*\n!*.c\n")
    included(shown, 1)
    git("add", "shown/main.c")
    git("commit", "-m", "shown")
    git("push")

    # On a case-sensitive filesystem the check must agree with the worktree scan,
    # which does not trust core.ignoreCase. Git would match both rules here.
    if not (repo / ".GIT").exists():
        with (repo / ".git/info/exclude").open("a") as exclude:
            exclude.write("private-case\nmixed/*\n!mixed/kept/\n")
        git("config", "core.ignoreCase", "true")
        hidden, other = folder("mixed/Kept"), folder("Private-Case")
        assert checks(other, 1, "departure")["untracked"]["detail"] == "1"
        included(other, 1)
        (other / "main.c").unlink()
        ignored(hidden)
        (hidden / "main.c").unlink()
        git("config", "--unset", "core.ignoreCase")

    # A rule file that Git cannot read leaves the answer open.
    if os.geteuid():
        rules.chmod(0)
        for command in ("departure", "receipt"):
            proc = sp.run([binary, command, "--json"], env=env, cwd=tracked,
                          capture_output=True, text=True, timeout=30)
            rows = {c["id"]: c["status"] for c in json.loads(proc.stdout)["checks"]}
            assert proc.returncode == 2 and rows["directory"] == "UNKNOWN", rows
        rules.chmod(0o600)

    # A named check starts from the saved root, wherever the caller stands.
    assert "directory" not in checks(project, 0, "departure", "--project", "repo")

    # Both suggested steps lead to a report about these files.
    git("init", "-b", "main", cwd=project)
    rows = checks(project, 2, "departure")
    assert "directory" not in rows and rows["untracked"]["detail"] == "2", rows
    (repo / ".git/info/exclude").write_text("")
    rows = checks(local, 1, "departure")
    assert "directory" not in rows and rows["untracked"]["detail"] == "1", rows

    # A home or coursework repository can ignore everything and reopen directories.
    def reopened(name, text, exclude=False):
        global repo
        repo = root / name
        git("init", "-b", "main", repo, cwd=root)
        (repo / ".bashrc").write_text("x\n")
        if exclude:
            (repo / ".git/info").mkdir(exist_ok=True)
            (repo / ".git/info/exclude").write_text(text)
        else:
            (repo / ".gitignore").write_text(text)
        git("add", "--force", ".")
        git("commit", "-m", "base")
        git("init", "--bare", "-b", "main", root / f"{name}.git", cwd=root)
        git("remote", "add", "origin", root / f"{name}.git")
        git("push", "-u", "origin", "main")

    ANY = "any-name"
    for number, (everything, again) in enumerate((("*", "!*/"), ("**", "!**/"))):
        for exclude in (False, True):
            reopened(f"home-{number}-{exclude}", f"{everything}\n{again}\n!.bashrc\n", exclude)
            work = folder("private-tp/one/src")
            for path in (work, work.parent, work.parent.parent):
                ignored(path, ANY)
            included(repo)
    # The suggested command names the rule that hides the files.
    found = sp.run(["git", "check-ignore", "-v", ANY], env=env, cwd=work, check=True,
                   capture_output=True, text=True, timeout=15).stdout
    assert found.startswith(".git/info/exclude:1:**\t"), found

    # The rules can be in the project itself, or reopen one directory by its name.
    reopened("own", "!*.keep\n")
    path = folder("private-own")
    (path / ".gitignore").write_text("*\n!*/\n")
    ignored(path, ANY)
    reopened("named", "*\n!/private-tp/\n!.bashrc\n")
    ignored(folder("private-tp"))

    reopened("allowed", "*\n!*/\n!.bashrc\n!*.keep\n")
    (repo / "empty/below").mkdir(parents=True)
    included(repo / "empty")
    objects = repo / "build"
    objects.mkdir()
    for name in ("main.o", "main.d", "libx.a", "libx.so", "main.obj"):
        (objects / name).write_text("")
    included(objects)
    (objects / "program").write_text("")
    ignored(objects, ANY)
    # One visible or tracked file is enough, at any depth.
    mixed = folder("mixed/src")
    (mixed / "a.keep").write_text("")
    included(mixed, 1)
    included(mixed.parent, 1)
    git("add", ".")
    git("commit", "-m", "kept")
    git("push")
    included(mixed)
    included(mixed.parent)
    # A project with its own repository answers for itself.
    own = folder("nested")
    git("init", "-b", "main", cwd=own)
    assert "directory" not in checks(own, 2, "departure")

    # Rules for some names are no such rule.
    for number, text in enumerate(("*.o\n", "*.o\n!*/\n", "*\n!*.*\n!*/\n*.o\n",
                                   "*.o\na*\n!*/\n")):
        reopened(f"objects-{number}", text)
        path = repo / "build"
        path.mkdir()
        (path / "main.o").write_text("")
        (path / ("other.o", "other.o", "program", "a.out")[number]).write_text("")
        included(path)

    # A query that fails leaves the answer open. So does a folder Git cannot read.
    reopened("faults", "*\n!*/\n!.bashrc\n")
    path = folder("private-tp/closed").parent
    if os.geteuid():
        (path / "closed").chmod(0)
        for command in ("departure", "receipt"):
            assert checks(path, 2, command)["directory"]["status"] == "UNKNOWN"
        assert paused(path) is None
        (path / "closed").chmod(0o700)
    ignored(path, ANY)

    # An ordinary directory costs one Git process, a hidden one two more.
    tools, real = root / "tools", shutil.which("git", path=env["PATH"])
    tools.mkdir()
    calls = root / "calls"
    (tools / "git").write_text(f'''#!/bin/sh
printf '%s\\n' "$*" >> "{calls}"
case "$*" in *"${{FAIL:-nothing}}"*) exit 128 ;; esac
exec "{real}" "$@"
''')
    (tools / "git").chmod(0o755)
    plain_env = env
    LISTED, HIDDEN = "--sparse --cached --others", "--others --ignored"

    def asked(cwd, code):
        calls.write_text("")
        rows = checks(cwd, code, "departure")
        lines = calls.read_text().splitlines()
        return rows, [sum(q in line for line in lines)
                      for q in ("check-ignore", LISTED, HIDDEN)]

    env = {**plain_env, "PATH": f"{tools}:{plain_env['PATH']}"}
    assert asked(path, 1)[1] == [1, 1, 1]
    for query in ("check-ignore", LISTED, HIDDEN):
        env["FAIL"] = query
        assert asked(path, 2)[0]["directory"]["status"] == "UNKNOWN", query
        assert paused(path) is None, query
    del env["FAIL"]
    repo = root / "objects-0"
    for path in (repo, repo / "build"):
        assert asked(path, 0)[1] == [1, 0, 0], path
