"""Departure, receipt and pause from a directory that the repository ignores."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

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


def ignored(path):
    row = checks(path, 1, "departure")["directory"]
    assert row["status"] == "WARNING" and "git check-ignore -v ." in row["detail"], row
    plain = j(path, 1, "departure")
    # The caller may stand below the project, so never suggest git init "here".
    assert "git init in its\n         top directory" in plain and "init here" not in plain
    assert "private-" not in plain, plain
    # Like untracked files, this needs review even when the revision matches.
    row = checks(path, 1, "receipt")["directory"]
    assert row["status"] == "WARNING" and "j departure" in row["detail"], row
    assert "private-" not in row["detail"], row
    plain = j(path, 0, "pause")
    assert "Warning  Git ignores this directory" in plain and "j departure" in plain, plain
    assert set(json.loads(j(path, 0, "pause", "--json"))) == {
        "schema", "session", "note_cleared", "project_dropped", "operation",
        "submodule_files", "submodule_no_commit"}
    print("ignored", path.relative_to(repo))


def included(path, code=0):
    assert "directory" not in checks(path, code, "departure")
    assert "directory" not in checks(path, code, "receipt")
    assert "Warning" not in j(path, 0, "pause")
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
