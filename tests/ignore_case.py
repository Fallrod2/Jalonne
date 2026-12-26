"""Keep new files visible when core.ignoreCase contradicts the filesystem, and find files
and folders that were renamed by letter case only on a volume that ignores case.

folded_volume() runs on such a volume, as on macOS, and on Linux below a stand-in library.
"""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def git(cwd, *args):
    return sp.run(["git", "-c", "maintenance.auto=false", *args], cwd=cwd, env=env,
                  check=True, capture_output=True, timeout=15).stdout


def inspect(cwd, *args):
    proc = sp.run([binary, *args, "--json"], cwd=cwd, env=env, capture_output=True, timeout=30)
    assert not proc.stderr, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def untracked(cwd, *args):
    code, report = inspect(cwd, *args)
    status = {c["id"]: c["status"] for c in report["checks"]}["untracked"]
    assert code == (status == "WARNING"), report
    return status


def expect(status, count, label):
    """Compare both current-directory scans and the pinned saved-worktree scans."""
    for cwd in repo, repo / "src":
        assert untracked(cwd, "departure") == status, (label, cwd.name)
        assert untracked(cwd, "receipt") == status, (label, cwd.name)
    assert untracked(tmp, "departure", "--project", "repo") == status, label
    code, report = inspect(tmp, "sweep")
    row = report["projects"][0]
    assert code == bool(count) and row["status"] == ("REVIEW" if count else "CLEAN"), (label, row)
    assert row["current"]["untracked"] == count, (label, row)
    print("ok", label)


# Composed, decomposed, and a capital in both forms.
ACUTE, SPLIT = "caf\u00e9.h", "cafe\u0301.h"
CAPITAL, SPLIT_CAPITAL = "caf\u00c9.h", "cafE\u0301.h"


class Volume:
    """Projects on a volume where another letter case opens the same entry.

    Every failure names the case, the command and its whole output, because only CI can
    run this on macOS."""

    def __init__(self, top, extra, native):
        self.top, self.native, self.count = top, native, 0
        self.env = {**env, **extra}
        self.remote = self.repo = self.label = None

    def fail(self, problem, *seen):
        names = sorted(str(p.relative_to(self.repo)) for p in self.repo.rglob("*")
                       if ".git" not in p.relative_to(self.repo).parts)
        raise AssertionError("\n".join([
            f"case: {self.label}", f"problem: {problem}", f"platform: {platform.platform()}",
            f"names on disk: {names!a}", *(f"seen: {s!a}" for s in seen)]))

    def run(self, cwd, *args, code=0):
        proc = sp.run([str(a) for a in args], cwd=cwd, env=self.env, capture_output=True,
                      timeout=60)
        if code is not None and proc.returncode != code:
            self.fail(f"exit {proc.returncode} instead of {code} from {args}",
                      proc.stdout, proc.stderr)
        return proc

    def git(self, *args, cwd=None, code=0):
        return self.run(cwd or self.repo, "git", "-c", "maintenance.auto=false",
                        "-c", "core.quotePath=false", *args, code=code).stdout.decode()

    def project(self, label, files=(), links=()):
        """Commit, push and pause a new project. files adds {path: text} entries that may
        not fit together in one folder here, links adds submodules."""
        self.count += 1
        self.label = label
        here = self.top / f"p{self.count}"
        here.mkdir()
        self.env["XDG_STATE_HOME"] = str(here / "state")
        source, self.remote, self.repo = here / "source", here / "remote.git", here / "repo"
        self.git("init", "-q", "-b", "main", source, cwd=here)
        kept, self.repo = self.repo, source
        (source / "src" / "deep").mkdir(parents=True)
        for path in ("main.c", "Stack.h", "src/Queue.h", "src/deep/Node.h", ACUTE):
            (source / path).write_text(f"text of {path}\n", encoding="utf-8")
        (source / "Link").symlink_to("main.c")
        self.git("add", ".")
        for path, url in links:
            self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", url, path)
        for path, text in dict(files).items():
            (here / "blob").write_text(text)
            blob = self.git("hash-object", "-w", here / "blob").strip()
            self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
        self.git("commit", "-q", "-m", "base")
        self.git("clone", "-q", "--bare", source, self.remote)
        self.repo = kept
        self.git("-c", "protocol.file.allow=always", "clone", "-q", "--recurse-submodules",
                 self.remote, self.repo, cwd=here)
        if self.git("config", "--type=bool", "core.ignoreCase", code=None) != "true\n":
            self.fail("git clone did not find a volume that ignores case")
        self.run(self.repo, binary, "pause")

    def rename(self, old, new):
        """Rename as Finder and mv do, and make sure that the volume took the new name."""
        os.rename(self.repo / old, self.repo / new)
        if Path(new).name not in os.listdir((self.repo / new).parent):
            self.fail(f"the volume did not store the new name {new!a}")

    def report(self, command, cwd=None):
        proc = self.run(cwd or self.repo, binary, *command, "--json", code=None)
        if proc.stderr or proc.returncode not in (0, 1, 2):
            self.fail(f"j {command} exits {proc.returncode}", proc.stdout, proc.stderr)
        return proc.returncode, json.loads(proc.stdout), proc.stdout

    def expect(self, status, code=None, others=None, everywhere=False, hidden=()):
        """Compare the letter_case check of both reports and the sweep row. status None
        means no such check. others maps other check IDs of departure to their status."""
        places = [self.repo] + ([self.repo / "src"] if everywhere else [])
        runs = [(("departure",), cwd) for cwd in places] + [(("receipt",), cwd) for cwd in places]
        if everywhere:
            runs.append((("departure", "--project", "repo"), self.top))
        for command, cwd in runs:
            exits, report, raw = self.report(command, cwd)
            found = [c["status"] for c in report["checks"] if c["id"] == "letter_case"]
            if found != ([status] if status else []):
                self.fail(f"letter_case is {found} instead of {status} in j {command}", raw)
            if code is not None and exits != code:
                self.fail(f"exit {exits} instead of {code} from j {command}", raw)
            for name, wanted in (others or {}).items() if command[0] == "departure" else ():
                state = next((c["status"] for c in report["checks"] if c["id"] == name), None)
                if state != wanted:
                    self.fail(f"{name} is {state} instead of {wanted} in j {command}", raw)
            for name in hidden:
                if json.dumps(name)[1:-1].encode() in raw:
                    self.fail(f"j {command} prints a name", raw)
        exits, report, raw = self.report(("sweep",), self.top)
        row = report["projects"][0]
        wanted = {None: "absent", "WARNING": True, "UNKNOWN": None}[status]
        if row.get("letter_case_renamed", "absent") != wanted:
            self.fail(f"letter_case_renamed is not {wanted}", raw)
        if status and row["status"] == "CLEAN" or code == 0 and row["status"] != "CLEAN":
            self.fail(f"sweep says {row['status']}", raw)
        if status == "WARNING" and code == 1 and (row["status"] != "REVIEW" or exits != 1):
            self.fail(f"sweep says {row['status']} and exits {exits}", raw)

    def silent(self):
        """Git must report nothing, or this case does not test what it says."""
        status = self.git("status", "--porcelain", "-uall")
        if status:
            self.fail("Git reports the rename itself", status)

    def settle(self, *steps, tree):
        """Follow the printed advice. Everything must be on the server afterwards."""
        for old, new in steps:
            self.git("mv", old, new)
        self.expect(None, 1, {"staged": "WARNING", "modified": "PASS", "untracked": "PASS"})
        self.git("commit", "-q", "-m", "new name")
        self.git("push", "-q")
        self.run(self.repo, binary, "pause")
        self.expect(None, 0)
        for path, text in tree.items():
            if self.git("show", f"main:{path}", cwd=self.remote) != text:
                self.fail(f"the server has another {path}")
        names = self.git("ls-tree", "-r", "--name-only", "-z", "main", cwd=self.remote)
        if set(tree) - set(names.split("\0")) or names.count("\0") != 6:
            self.fail("the server has other names", names)

    def ok(self):
        print("ok", "volume:" if self.native else "stand-in:", self.label, flush=True)


def folded_volume(top, extra, native):
    v = Volume(top, extra, native)

    v.project("a healthy clone gives no alert")
    v.expect(None, 0, everywhere=True)
    v.ok()

    v.label = "a new file is counted once"
    (v.repo / "new.c").touch()
    v.expect(None, 1, {"untracked": "WARNING"})
    v.ok()

    v.project("a file renamed by letter case")
    v.rename("Stack.h", "stack.h")
    v.silent()
    v.expect("WARNING", 1, {"staged": "PASS", "modified": "PASS", "untracked": "PASS"},
             everywhere=True, hidden=["Stack.h", "stack.h"])
    listed = v.git("-c", "core.ignoreCase=false", "status", "--porcelain", "-uall")
    if listed != "?? stack.h\n":
        v.fail("the printed command does not list the new name", listed)
    text = v.run(v.repo, binary, "departure", code=1).stdout.decode()
    for words in ("git -c core.ignoreCase=false status -uall", "git mv OLD NEW", "git mv OLD TMP"):
        if words not in text:
            v.fail(f"departure does not print {words}", text)
    row = v.run(v.repo, binary, "sweep", code=1).stdout.decode()
    if "renamed by letter case only" not in row:
        v.fail("sweep does not say why", row)
    resumed = v.run(v.repo, binary, "resume", "--json").stdout
    if json.loads(resumed)["current"]["untracked"] != 0:
        v.fail("resume counts the rename as a new file", resumed)
    v.settle(("Stack.h", "stack.h"), tree={"stack.h": "text of Stack.h\n"})
    v.ok()

    v.project("a file renamed by letter case inside a folder")
    v.rename("src/deep/Node.h", "src/deep/node.h")
    v.silent()
    v.expect("WARNING", 1, {"untracked": "PASS"}, everywhere=True)
    v.settle(("src/deep/Node.h", "src/deep/node.h"),
             tree={"src/deep/node.h": "text of src/deep/Node.h\n"})
    v.ok()

    v.project("a folder renamed by letter case")
    v.rename("src", "Src")
    v.expect("WARNING", 1, {"untracked": "PASS", "modified": "PASS"})
    listed = v.git("-c", "core.ignoreCase=false", "status", "--porcelain", "-uall")
    if listed != "?? Src/Queue.h\n?? Src/deep/Node.h\n":
        v.fail("the printed command does not list the new names", listed)
    v.settle(("src", "tmp-name"), ("tmp-name", "Src"),
             tree={"Src/Queue.h": "text of src/Queue.h\n",
                   "Src/deep/Node.h": "text of src/deep/Node.h\n"})
    v.ok()

    v.project("a folder and a file in it renamed by letter case")
    v.rename("src/deep", "src/Deep")
    v.rename("src/Deep/Node.h", "src/Deep/node.h")
    v.expect("WARNING", 1)
    v.git("mv", "src/deep", "src/tmp-name")
    v.git("mv", "src/tmp-name", "src/Deep")
    v.expect("WARNING")
    v.settle(("src/Deep/Node.h", "src/Deep/node.h"),
             tree={"src/Deep/node.h": "text of src/deep/Node.h\n"})
    v.ok()

    v.project("a symbolic link renamed by letter case")
    v.rename("Link", "link")
    v.expect("WARNING", 1, {"untracked": "PASS"})
    v.settle(("Link", "link"), tree={"link": "main.c"})
    v.ok()

    v.project("an edited file renamed by letter case")
    v.rename("Stack.h", "stack.h")
    (v.repo / "stack.h").write_text("an edit that is longer\n")
    v.expect("WARNING", 1, {"modified": "WARNING", "untracked": "PASS"})
    v.git("mv", "Stack.h", "stack.h")
    v.expect(None, 1, {"modified": "WARNING", "staged": "WARNING"})
    if (v.repo / "stack.h").read_text() != "an edit that is longer\n":
        v.fail("git mv lost the edit")
    v.ok()

    # Git on Linux reports the other stored form as a new file. macOS Git composes it.
    v.project("an accent stored in decomposed form is no rename")
    os.rename(v.repo / ACUTE, v.repo / SPLIT)
    v.expect(None, 0 if native else None, {"modified": "PASS"})
    v.ok()
    for name in CAPITAL, SPLIT_CAPITAL:
        v.project(f"an accented letter renamed by letter case, {name!a}")
        os.rename(v.repo / ACUTE, v.repo / name)
        v.expect("WARNING", 1)
        v.ok()

    v.project("two committed names that share one entry keep their single alert", files={
        "Makefile": "all:\n", "makefile": "other text\n",
        "src/Rules": "same\n", "src/rules": "same\n"})
    v.expect(None, 1, {"modified": "WARNING", "untracked": "PASS"})
    v.ok()

    v.project("a file moved into a renamed folder does not hide the rename")
    v.rename("src", "Src")
    v.git("mv", "Stack.h", "Src/Stack.h")
    v.git("commit", "-q", "-m", "move")
    v.git("push", "-q")
    v.silent()
    v.expect("WARNING", 1, {"modified": "PASS", "untracked": "PASS"})
    v.settle(("src", "tmp-name"), ("tmp-name", "Src"),
             tree={"Src/Queue.h": "text of src/Queue.h\n", "Src/Stack.h": "text of Stack.h\n"})
    v.ok()

    v.project("a folder kept by an ignored file when a pull renames it")
    (v.repo / ".git" / "info").mkdir(exist_ok=True)
    (v.repo / ".git" / "info" / "exclude").write_text("*.o\n")
    (v.repo / "src" / "old.o").touch()
    v.git("mv", "src", "tmp-name")
    v.git("mv", "tmp-name", "Src")
    v.git("commit", "-q", "-m", "a teammate renames the folder")
    v.git("push", "-q")
    v.git("reset", "-q", "--hard", "HEAD~1")
    os.rename(v.repo / "Src", v.repo / "tmp-name")
    os.rename(v.repo / "tmp-name", v.repo / "src")
    v.expect(None, others={"modified": "PASS", "untracked": "PASS"})
    v.git("merge", "-q", "--ff-only", "origin/main")
    v.run(v.repo, binary, "pause")
    if "src" not in os.listdir(v.repo):
        v.fail("the merge renamed the folder on disk, so this case tests nothing")
    v.expect("WARNING", 1)
    text = v.run(v.repo, binary, "departure", code=1).stdout.decode()
    if "If Git has the right name, as after a pull, rename yours back" not in text:
        v.fail("departure does not say that Git may have the right name", text)
    os.rename(v.repo / "src", v.repo / "tmp-name")
    os.rename(v.repo / "tmp-name", v.repo / "Src")
    v.expect(None, 0)
    v.ok()

    v.project("a deleted file and a folder replaced by a link are no rename")
    (v.repo / "Stack.h").unlink()
    v.expect(None, 1, {"modified": "WARNING"})
    os.rename(v.repo / "src", v.top / f"moved{v.count}")
    (v.repo / "src").symlink_to(v.top / f"moved{v.count}")
    v.expect(None, 1, {"modified": "WARNING"})
    v.ok()

    module = v.remote
    v.project("a submodule folder", links=[("Dep", module)])
    v.expect(None)
    v.rename("Dep", "dep")
    v.expect("WARNING", others={"modified": "PASS", "untracked": "PASS"})
    v.ok()

    v.project("a sparse checkout")
    v.git("sparse-checkout", "set", "--cone", "src/deep")
    v.expect(None, 0)
    v.git("sparse-checkout", "set", "--cone", "--sparse-index", "none")
    v.expect(None, 0)
    v.rename("Stack.h", "stack.h")
    v.expect("WARNING", 1)
    os.rename(v.repo / "stack.h", v.repo / "Stack.h")
    (v.repo / ".git" / "info").mkdir(exist_ok=True)
    (v.repo / ".git" / "info" / "exclude").write_text("*.o\n")
    (v.repo / "Src" / "deep").mkdir(parents=True)
    v.expect(None, 0)  # No tracked file can be there under another name.
    (v.repo / "Src" / "deep" / "old.o").touch()
    v.expect("UNKNOWN", 2)
    v.ok()

    v.project("index flags")
    v.git("update-index", "--skip-worktree", "Stack.h")
    v.expect(None, 0)
    v.rename("Stack.h", "stack.h")
    v.expect("WARNING", 1)
    v.git("update-index", "--no-skip-worktree", "--assume-unchanged", "Stack.h")
    v.expect(None, 2, {"modified": "UNKNOWN"})  # Already incomplete, whatever the names.
    v.ok()

    if os.geteuid():
        v.project("a tracked folder that Git ignores and nobody can list")
        (v.repo / ".git" / "info").mkdir(exist_ok=True)
        (v.repo / ".git" / "info" / "exclude").write_text("deep/\n")
        v.expect(None, 0)
        (v.repo / "src" / "deep").chmod(0o300)
        try:
            v.expect("UNKNOWN", 2)
        finally:
            (v.repo / "src" / "deep").chmod(0o700)
        v.ok()

    v.project("a folder below the depth limit", files={"d/" * 65 + "a.c": "deep\n"})
    v.expect("UNKNOWN", 2)
    v.ok()


def stand_in(top):
    """The environment of the stand-in library, or None where it cannot be used."""
    library, source = top / "casefold.so", Path(__file__).resolve().with_name("casefold.c")
    compiler = shutil.which("cc")
    if not sys.platform.startswith("linux") or not compiler:
        return None
    built = sp.run([compiler, "-shared", "-fPIC", "-o", library, source, "-ldl"],
                   capture_output=True, timeout=60)
    if built.returncode:
        return None
    # A sanitized j accepts this library before its own only when told so.
    options = os.environ.get("ASAN_OPTIONS")
    return {"LD_PRELOAD": str(library), "CASEFOLD_ROOT": str(top),
            "ASAN_OPTIONS": f"{options + ':' if options else ''}verify_asan_link_order=0"}


with tempfile.TemporaryDirectory(prefix="jarvis-case-") as directory:
    tmp = Path(directory).resolve()
    config = tmp / "gitconfig"
    config.touch()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=str(config),
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    source, remote, repo = tmp / "source", tmp / "remote.git", tmp / "repo"
    git(tmp, "init", "-b", "main", source)
    (source / "src").mkdir()
    (source / "notes.c").write_text("base\n")
    (source / "src" / "main.c").write_text("base\n")
    git(source, "add", ".")
    git(source, "commit", "-m", "base")
    git(tmp, "clone", "--bare", source, remote)
    # A gitfile lets the last Linux case give .git a second name.
    git(tmp, "clone", "--separate-git-dir", tmp / "metadata", remote, repo)
    sp.run([binary, "pause"], cwd=repo, env=env, check=True, capture_output=True, timeout=15)
    expect("PASS", 0, "clean checkout")

    if (repo / ".GIT").exists():
        # Default macOS volumes: another spelling opens the same tracked file.
        assert git(repo, "config", "--type=bool", "core.ignoreCase") == b"true\n"
        volume = tmp / "volume"
        volume.mkdir()
        folded_volume(volume, {}, True)
        sys.exit()

    (repo / "Notes.c").write_text("draft\n")
    (repo / "src" / "Main.c").write_text("draft\n")
    expect("WARNING", 2, "default setting")
    git(tmp, "config", "--file", config, "core.ignoreCase", "true")
    assert not git(repo, "status", "--porcelain")
    expect("WARNING", 2, "global core.ignoreCase")
    git(repo, "config", "core.ignoreCase", "true")
    expect("WARNING", 2, "repository core.ignoreCase")

    # Git trusts cached directories only once their timestamps are in the past.
    git(repo, "config", "core.untrackedCache", "true")
    git(repo, "config", "status.showUntrackedFiles", "all")
    time.sleep(1.1)
    for _ in range(2):
        git(repo, "status")
    expect("WARNING", 2, "untracked cache written under core.ignoreCase")

    # Another entry named .GIT is not evidence of a case-insensitive filesystem.
    # It is itself a new file.
    (repo / ".GIT").write_bytes((repo / ".git").read_bytes())
    expect("WARNING", 3, "separate .GIT file")
    (repo / ".GIT").unlink()
    (repo / ".GIT").symlink_to(".git")
    expect("WARNING", 3, "symbolic link named .GIT")
    (repo / ".GIT").unlink()

    # Two names for one marker reproduce the probe result of a case-insensitive
    # volume, where Git's setting must stay in effect.
    os.link(repo / ".git", repo / ".GIT")
    expect("PASS", 0, "setting kept when .GIT names the .git entry")

    volume = tmp / "volume"
    volume.mkdir()
    extra = stand_in(volume)
    if extra:
        folded_volume(volume, extra, False)
    else:
        print("skipped renames by letter case: no stand-in library here")
