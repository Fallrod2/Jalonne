"""Hints for required files and exclusions. Synthetic repositories and local remotes only."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
MARKER = "FAKE_PRIVATE_MARKER"
CASE = "this revision has the path with different letter case"
IGNORED = "in the working tree, but ignored by Git and not in this revision"
UNCOMMITTED = "in the working tree, but not in this revision"
DIRECTORY = "this revision has a directory with this name; require a file inside it"
LINK = "this revision has a symbolic link with this name, not a regular file"
MODULE = "this revision has a submodule with this name, not a regular file"
MODE = "this revision has the file without the executable bit"
LISTING = "add --show-paths to list the matching names"
REMOTE_LISTING = ("run j spec check FILE --show-paths to list the matching names; "
                  "add --commit with the remote_commit ID if it is not HEAD")
MATCH = "this revision has a match in different letter case"
ENDING = "write *.SUFFIX to cover every file with this ending"
LINK_ABOVE = "this revision has a symbolic link at a parent of this path, not a folder"
MODULE_ABOVE = "this revision has a submodule at a parent of this path, not a folder"
DEEPER = "this revision has this path only in a subfolder; paths start at the repository root"
EXTENSION = "this revision has this name with an added extension"
ACCENTS = "this revision has the path with its accented letters stored in another form"
MATCH_ACCENTS = "this revision has a match with its accented letters stored in another form"
# Reasons that come from the commit alone.
COMMITTED = (CASE, DIRECTORY, LINK, MODULE, MODE, LINK_ABOVE, MODULE_ABOVE, LISTING)
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(*args, cwd=None, extra=None):
    return sp.run(args, cwd=cwd or repo, env={**env, **(extra or {})}, capture_output=True,
                  timeout=30)


def git(*args, cwd=None):
    proc = run("git", "-c", "maintenance.auto=false", *args, cwd=cwd)
    assert proc.returncode == 0, (args, proc.stderr)
    return proc.stdout.decode().strip()


def advertised(found):
    """The same rows in a receipt, where a failed exclusion names another command."""
    return [(*row[:3], REMOTE_LISTING if row[3] == LISTING else row[3]) for row in found]


def rows(*args, code, **options):
    """Return (id, status, path, hint) for each rule and check the plain report."""
    proc = run(BIN, *args, "--json", **options)
    assert proc.returncode == code and not proc.stderr, (args, proc.returncode, proc.stdout)
    report = json.loads(proc.stdout)
    assert report["schema"] == 1 and report["exit_code"] == code
    found = [(c["id"], c["status"], c["detail"], c.get("hint")) for c in report["checks"]
             if c["id"] in ("required_file", "executable_file", "forbidden_path")]
    # A failed comparison names its next step, and modified submodules a command, as
    # do embedded repositories. No other check has a hint.
    hinted = [c for c in report["checks"] if "hint" in c]
    others = [c["id"] for c in hinted if c["status"] == "FAIL" and
              c["id"] in ("remote_commit", "revision") or
              c["id"] in ("submodule_changes", "embedded_repos")]
    assert len(hinted) == len(others) + sum(bool(c[3]) for c in found), hinted
    plain = run(BIN, *args, **options)
    assert plain.returncode == code
    hints = [line[8:] for line in plain.stdout.decode().splitlines() if line.startswith("  hint: ")]
    assert hints == [c["hint"] for c in hinted]
    assert MARKER.encode() not in proc.stdout + plain.stdout + plain.stderr
    return found


def without_hints(found):
    return [c[:3] for c in found]


with tempfile.TemporaryDirectory(prefix="jalonne-missing-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(tmp), XDG_STATE_HOME=str(tmp / "state"),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    repo = tmp / "work"
    git("init", "-q", "-b", "main", repo, cwd=tmp)

    def put(name, text=MARKER):
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)

    # Case variants live in other directories, so any file system can hold them.
    for name in ("makefile", "Src/main.c", "plain.sh", "notes.md", "module/file"):
        put(name)
    (repo / "Readme").symlink_to("makefile")
    (repo / "turned").symlink_to("makefile")
    put(".gitignore", "*.pdf\nout/\n")
    git("add", ".")
    module = git("hash-object", "-w", "makefile")
    git("rm", "-q", "--cached", "module/file")
    # README is a regular file beside the symlink Readme, on disk only as a blob.
    git("update-index", "--add", "--cacheinfo", f"100644,{module},README")
    git("update-index", "--add", "--cacheinfo", f"100644,{module},Case/a")
    git("update-index", "--add", "--cacheinfo", f"120000,{module},case/a")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},module")
    git("update-index", "--add", "--cacheinfo", f"120000,{module},link.sh")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},linked")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},sub")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},deep/er/sub")
    git("update-index", "--add", "--cacheinfo", f"120000,{module},deep/er/link")
    git("commit", "-qm", "fixture")
    git("clone", "-q", "--bare", repo, tmp / "remote.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "remote.git")

    for name in ("report.pdf", "out/log", "NOTES", "docs/deep/plan.txt", "staged.c", "folder/x"):
        put(name)
    (repo / "NOTES").chmod(0)  # Presence is enough. The contents are never needed.
    git("add", "staged.c")
    (repo / "turned").unlink()  # A symlink in the revision, a file here.
    put("turned")
    (repo / "pointer").symlink_to("NOTES")
    (repo / "alias").symlink_to("docs")
    git("init", "-q", repo / "nested")
    put("nested/inner")
    git("init", "-q", repo / "module")  # Otherwise Git cannot see the file at all.
    # Without a commit there, receipt could not compare the submodule.
    git("commit", "-q", "--allow-empty", "-m", "module", cwd=repo / "module")

    expected = {
        "Makefile": CASE, "src/main.c": CASE, "SRC/MAIN.C": CASE,
        "report.pdf": IGNORED, "out/log": IGNORED,
        "NOTES": UNCOMMITTED, "docs/deep/plan.txt": UNCOMMITTED, "staged.c": UNCOMMITTED,
        "absent.c": None, "docs/absent": None,
        # Not regular files, or files that a commit here could not add.
        "folder": None, "pointer": None, "alias/deep/plan.txt": None, "nested/inner": None,
        "module/file": MODULE_ABOVE,
        # The exact name is there as another kind of entry.
        "Readme": LINK, "case/a": LINK, "Src": DIRECTORY, "turned": LINK, "sub": MODULE,
    }
    spec = tmp / "hand.rules"
    spec.write_text("jarvis-spec 1\n" + "".join(f"require {name}\n" for name in expected) +
                    "executable plain.sh\nexecutable PLAIN.sh\nexecutable run.sh\n"
                    "executable Case\nexecutable link.sh\nexecutable linked\n"
                    "forbid *.md\nforbid *.o\n")
    put("run.sh")
    rules = [("required_file", "FAIL", name, hint) for name, hint in expected.items()] + [
        ("executable_file", "FAIL", "plain.sh", MODE),
        ("executable_file", "FAIL", "PLAIN.sh", CASE),
        ("executable_file", "FAIL", "run.sh", UNCOMMITTED),
        ("executable_file", "FAIL", "Case", DIRECTORY),
        ("executable_file", "FAIL", "link.sh", LINK),
        ("executable_file", "FAIL", "linked", MODULE),
        ("forbidden_path", "FAIL", "*.md", LISTING), ("forbidden_path", "PASS", "*.o", None)]
    index = (repo / ".git/index").read_bytes()
    local = ("spec", "check", spec)
    assert rows(*local, code=1) == rules
    assert rows(*local, code=1, cwd=repo / "docs/deep") == rules
    required = [part for name in expected for part in ("--require", name)]
    receipt = ("receipt", *required)
    assert rows(*receipt, code=1) == rules[:len(expected)]
    assert rows(*receipt, code=1, cwd=repo / "docs/deep") == rules[:len(expected)]
    assert rows("receipt", "--spec", spec, code=1) == advertised(rules)
    assert (repo / ".git/index").read_bytes() == index
    print("ok letter case, ignored and uncommitted reasons")

    # A parent is a link or a submodule. A mere prefix of its name is not one. These
    # conflict with rules above for the parents themselves, so they have their own list.
    parents = {
        "turned/a": LINK_ABOVE, "Readme/deep/a": LINK_ABOVE, "deep/er/link/a/b": LINK_ABOVE,
        "sub/a/b": MODULE_ABOVE, "deep/er/sub/a": MODULE_ABOVE, "linked/a.c": MODULE_ABOVE,
        "sub0/a": None, "su/a": None, "turne/a": None, "deep/er/su": None,
    }
    nested = tmp / "nested.rules"
    nested.write_text("jarvis-spec 1\n" + "".join(f"require {n}\n" for n in parents) +
                      "executable module/file\n")
    above = [("required_file", "FAIL", name, hint) for name, hint in parents.items()]
    whole = above + [("executable_file", "FAIL", "module/file", MODULE_ABOVE)]
    assert rows("spec", "check", nested, code=1) == whole
    assert rows("receipt", "--spec", nested, code=1) == whole
    options = [part for name in parents for part in ("--require", name)]
    assert rows("receipt", *options, code=1) == above
    assert rows("spec", "check", nested, code=1, cwd=tmp / "remote.git",
                extra=dict(GIT_DIR=".")) == whole
    print("ok a submodule or a symbolic link above the path")

    # One folder too many. A passing exclusion and a mere suffix of a name get nothing.
    root = repo
    repo = tmp / "deeper"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    for name in ("project/Makefile", "project/src/main.c", "a/b/run.sh", "a/xnotes",
                 "both/Case.c", "case.c", "a/staged.c"):
        put(name)
    (repo / "a/alias").symlink_to("xnotes")
    git("add", ".")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},a/module")
    git("commit", "-qm", "deeper")
    git("clone", "-q", "--bare", repo, tmp / "deeper.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "deeper.git")
    put("staged.c")
    git("add", "staged.c")
    deeper = {
        "Makefile": DEEPER, "src/main.c": DEEPER, "run.sh": DEEPER, "b/run.sh": DEEPER,
        # Existing hints come first, those about the working tree included.
        "Case.c": CASE, "staged.c": UNCOMMITTED,
        "absent.c": None, "notes": None, "akefile": None, "rc/main.c": None,
        "makefile": None, "alias": None, "module": None,
    }
    nested = tmp / "deeper.rules"
    nested.write_text("jarvis-spec 1\n" + "".join(f"require {n}\n" for n in deeper) +
                      "executable a/xnotes\nexecutable xnotes\nforbid *.o\nforbid kept\n")
    found = [("required_file", "FAIL", name, hint) for name, hint in deeper.items()]
    whole = found + [("executable_file", "FAIL", "a/xnotes", MODE),
                     ("executable_file", "FAIL", "xnotes", DEEPER),
                     ("forbidden_path", "PASS", "*.o", None),
                     ("forbidden_path", "PASS", "kept", None)]
    assert rows("spec", "check", nested, code=1) == whole
    assert rows("receipt", "--spec", nested, code=1) == whole
    options = [part for name in deeper for part in ("--require", name)]
    assert rows("receipt", *options, code=1) == found
    # A parent that is a link wins over a file of the same path in a subfolder.
    git("update-index", "--add", "--cacheinfo", f"120000,{module},sub2")
    git("update-index", "--add", "--cacheinfo", f"100644,{module},x/sub2/file")
    git("commit", "-qm", "both")
    nested.write_text("jarvis-spec 1\nrequire sub2/file\n")
    assert rows("spec", "check", nested, code=1) == [
        ("required_file", "FAIL", "sub2/file", LINK_ABOVE)]
    repo = root
    print("ok a required file that is only in a subfolder")

    # Added extensions explain only the same folder and a single additional suffix.
    repo = tmp / "extensions"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    for name in ("README.txt", "Makefile.txt", "Runner.txt", "src/main.c.txt", "Multi.txt.bak",
                 "Empty.", "Folder.txt/file", "elsewhere/Other.txt",
                 "Priority.txt", "deeper/Priority", "case", "Case.txt",
                 "Staged.txt", "Exact.txt"):
        put(name)
    (repo / "Alias.txt").symlink_to("README.txt")
    (repo / "Exact").mkdir()
    put("Exact/file")
    git("add", ".")
    git("commit", "-qm", "extensions")
    git("clone", "-q", "--bare", repo, tmp / "extensions.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "extensions.git")
    put("Staged")
    git("add", "Staged")
    extension_paths = {
        "README": EXTENSION, "Makefile": EXTENSION, "src/main.c": EXTENSION,
        "Multi": None, "Multi.txt": EXTENSION, "Empty": None, "Folder": None,
        "Other": None, "Alias": None, "Priority": DEEPER, "Case": CASE,
        "Staged": UNCOMMITTED, "Exact": DIRECTORY,
    }
    extension_spec = tmp / "extension.rules"
    extension_spec.write_text("jarvis-spec 1\n" +
                              "".join(f"require {n}\n" for n in extension_paths) +
                              "executable Runner\n")
    extension_rows = [("required_file", "FAIL", name, hint)
                      for name, hint in extension_paths.items()]
    extension_all = extension_rows + [("executable_file", "FAIL", "Runner", EXTENSION)]
    assert rows("spec", "check", extension_spec, code=1) == extension_all
    assert rows("receipt", "--spec", extension_spec, code=1) == extension_all
    options = [part for name in extension_paths for part in ("--require", name)]
    assert rows("receipt", *options, code=1) == extension_rows
    repo = root
    print("ok an added extension hints only for a regular file in the same folder")

    # A mode that Git does not compare can look executable here with a clean status.
    git("config", "core.fileMode", "false")
    (repo / "plain.sh").chmod(0o755)
    assert "plain.sh" not in git("status", "--short")
    assert rows(*local, code=1) == rules
    assert rows("receipt", "--spec", spec, code=1) == advertised(rules)
    git("config", "--unset", "core.fileMode")
    # Naming a file below makes ls-tree open the directory instead of listing it.
    assert rows("receipt", "--require", "Src", "--require", "Src/main.c", code=1) == [
        ("required_file", "FAIL", "Src", DIRECTORY),
        ("required_file", "PASS", "Src/main.c", None)]

    # A lookup that fails removes reasons only. It never changes a result.
    wrapper = tmp / "wrapper"
    wrapper.mkdir()
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        "case \" $* \" in *\" $BROKEN \"*)\n"
        f"    if [ -n \"$MOVE\" ]; then '{shutil.which('git')}' update-ref HEAD \"$MOVE\"\n"
        "    elif [ -n \"$REPLY\" ]; then printf \"$REPLY\"; exit 0; else exit 9; fi ;;\n"
        "esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (wrapper / "git").chmod(0o700)
    path = f"{wrapper}{os.pathsep}{env['PATH']}"
    extra = dict(PATH=path, BROKEN="-r -t",
                 REPLY=f"100644 blob {'a' * 40}\\tREADME.txt\\0broken")
    assert rows("spec", "check", extension_spec, code=2, cwd=tmp / "extensions",
                extra=extra) == [(*c[:1], "UNKNOWN", c[2], None) for c in extension_all]
    assert rows("receipt", "--require", "README", code=2, cwd=tmp / "extensions",
                extra=extra) == [("required_file", "FAIL", "README", None)]
    from_commit = [(*c[:3], c[3] if c[3] in COMMITTED else None) for c in rules]
    broken = dict(PATH=path, REPLY="")
    for command in ("ls-files -z -t", "rev-parse --show-toplevel --absolute-git-dir"):
        extra = dict(broken, BROKEN=command)
        assert rows(*local, code=1, extra=extra) == from_commit
        assert rows(*receipt, code=1, extra=extra) == from_commit[:len(expected)]
    # When the ignore lookup fails, an ignored file is not called uncommitted. Only
    # the staged file keeps its reason, which the first lookup proved.
    extra = dict(broken, BROKEN="--ignored")
    found = rows(*local, code=1, extra=extra)
    assert without_hints(found) == without_hints(rules)
    staged_only = [(*c[:3], c[3] if c[3] in COMMITTED or c[2] == "staged.c" else None)
                   for c in rules]
    assert found == staged_only
    for reply in ("another\\0", "report.pdf", "report.pdf\\0NOTES", "\\0"):
        extra["REPLY"] = reply
        assert rows(*local, code=1, extra=extra) == staged_only, reply
    # One malformed record discards the whole first reply.
    extra = dict(broken, BROKEN="ls-files -z -t")
    for reply in ("H NOTES", "? NOTES\\0H", "H NOTES\\0NOTES\\0", "H NOTES\\0x staged.c\\0",
                  "H NOTES\\0? \\0", "H NOTES\\0\\0"):
        extra["REPLY"] = reply
        assert rows(*local, code=1, extra=extra) == from_commit, reply
    # Another spelling, a second record or an unusual state gives no reason.
    for reply in ("H notes\\0", "H NOTES\\0? NOTES\\0", "M NOTES\\0", "S NOTES\\0",
                  "H NOTES/x\\0", "H NOTES\\0H NOTES/x\\0"):
        extra["REPLY"] = reply
        assert rows(*local, code=1, extra=extra) == from_commit, reply
    # --require proves absence by path. Without a whole listing, only hints from other
    # entries are lost there. The same listing shows submodules: the report is incomplete.
    no_case = [(*c[:3], None if c[3] in (CASE, MODULE_ABOVE) else c[3])
               for c in rules[:len(expected)]]
    for reply in ("", "garbage\\0", f"100644 blob {'a' * 40}\\tMAKEFILE"):
        extra = dict(PATH=path, BROKEN="-r -t", REPLY=reply)
        found = rows(*receipt, code=2, extra=extra)
        assert found == no_case, [pair for pair in zip(found, no_case) if pair[0] != pair[1]]
        assert all(c[1] == "UNKNOWN" and not c[3] for c in rows(*local, code=2, extra=extra))
    # A cut reply about the paths themselves proves nothing, not even their kind.
    extra = dict(PATH=path, BROKEN="ls-tree -z", REPLY=f"040000 tree {'a' * 40}\\tSrc")
    assert rows("receipt", "--require", "Src", code=2, extra=extra) == [
        ("required_file", "UNKNOWN", "Src", None)]
    # Inherited repository paths could describe another working tree.
    extra = dict(GIT_DIR=str(repo / ".git"), GIT_WORK_TREE=str(repo))
    assert rows(*local, code=1, extra=extra) == from_commit
    # A bare repository has to be named.
    assert rows(*local, code=1, cwd=tmp / "remote.git", extra=dict(GIT_DIR=".")) == from_commit
    # The hint of the last rule does not reach the row that follows it.
    spec.write_text("jarvis-spec 1\nrequire NOTES\n")
    other = git("commit-tree", "-m", "other", "HEAD^{tree}")
    extra = dict(PATH=path, BROKEN="--ignored", REPLY="", MOVE=other)
    proc = run(BIN, *local, "--json", extra=extra)
    rule, *others = json.loads(proc.stdout)["checks"][1:]
    assert proc.returncode == 2 and rule["hint"] == UNCOMMITTED
    assert others[0]["id"] == "snapshot" and not any("hint" in c for c in others)
    # The same few processes explain one file and the largest list, and each name
    # gets the reason that it gets alone. git runs from a wrapper that logs it.
    log = tmp / "calls"
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        f"echo \"$*\" >> '{log}'\n"
        "case \" $* \" in *\" $STALL \"*) exec sleep 30 ;; esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")

    def calls(*args, code=1, **extra):
        log.write_text("")
        proc = run(BIN, *args, "--json", extra={"PATH": path, "STALL": "none", **extra})
        assert proc.returncode == code, (args, proc)
        found = [(c["detail"], c.get("hint")) for c in json.loads(proc.stdout)["checks"]
                 if c["id"] in ("required_file", "executable_file")]
        return found, log.read_text().splitlines()

    spaced = {"many/with space.c": UNCOMMITTED, "many/\u00e9t\u00e9.c": UNCOMMITTED,
              "many/with space.pdf": IGNORED, "many/\u00e9t\u00e9.pdf": IGNORED}
    for name in spaced:
        put(name)
    names = {**{n: h for n, h in expected.items() if h or n in ("nested/inner", "folder")},
             **spaced}
    for i in range(64 - len(names)):
        name = f"many/file{i}" + (".pdf" if i % 3 == 0 else ".c")
        put(name)
        names[name] = IGNORED if i % 3 == 0 else UNCOMMITTED
        if i % 3 == 1:
            git("add", name)
    assert len(names) == 64

    def printed(name):
        return name.encode().decode("latin-1")

    def check_list(chosen):
        spec.write_text("jarvis-spec 1\n" + "".join(f"require {n}\n" for n in chosen),
                        encoding="utf-8")
        found, used = calls(*local)
        assert found == [(printed(n), names[n]) for n in chosen], found
        return used

    singles = [n for n in names if not n.startswith("many/file")] + [
        "many/file0.pdf", "many/file1.c"]
    counts = {n: len(check_list([n])) for n in singles}
    assert len(check_list(list(names))) == max(counts.values()), counts
    ascii_names = [n for n in names if n.isascii()]
    one = calls("receipt", "--require", "many/file0.pdf")[1]
    found, many = calls("receipt", *(part for n in ascii_names for part in ("--require", n)))
    assert found == [(n, names[n]) for n in ascii_names]
    # Whether the paths exist in the commit, and whether they are small enough for a
    # Git LFS pointer, is asked for 16 of them at a time.
    explain = [[c for c in used if " ls-files -z " in c and "many/" in c] for used in (one, many)]
    assert [len(x) for x in explain] == [2, 2], explain
    assert len(many) == len(one) + 2 * ((len(ascii_names) - 1) // 16)

    # After a stalled call no other lookup starts, in either set of paths.
    both = ("receipt", "--require", "report.pdf", "--require", "NOTES", "--spec", spec)
    spec.write_text("jarvis-spec 1\nrequire NOTES\nrequire report.pdf\n")
    for stalled, code in (("ls-files -z -t", 1), ("--ignored", 1), ("-r -t", 2)):
        found, used = calls(*both, code=code, JALONNE_GIT_TIMEOUT="3", STALL=stalled)
        assert len(found) == 4 and not any(hint for _, hint in found), found
        first = next(i for i, c in enumerate(used) if stalled in c)
        assert not [c for c in used[first + 1:] if " ls-files -z " in c and "NOTES" in c], used
    print("ok constant number of processes and one stalled lookup")
    print("ok failed lookups and inherited paths leave results unchanged")

    # Looking up a name would expand a sparse index, and Git then writes tree
    # objects. Only the reason that the listing itself proves remains.
    repo = tmp / "sparse"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    put("in/file")
    put("out/file")
    git("add", ".")
    git("commit", "-qm", "base")
    git("sparse-checkout", "set", "--cone", "--sparse-index", "in")
    put("in/new")
    git("add", "in/new")
    put("out/new")
    spec.write_text("jarvis-spec 1\nrequire in/new\nrequire out/new\nrequire IN/file\n")
    objects = sorted((repo / ".git/objects").rglob("*"))
    assert [c[2:] for c in rows(*local, code=1)] == [
        ("in/new", None), ("out/new", None), ("IN/file", CASE)]
    assert sorted((repo / ".git/objects").rglob("*")) == objects
    print("ok no lookup in a sparse index")

    # An exclusion passes on another letter case. Both reports keep PASS and exit 0.
    repo = tmp / "exclusions"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    for name in ("Build/a", "MAIN.O", "src/deep/Debug/x", "TP One", "\u00c9t\u00e9", "MOD/file"):
        put(name)
    git("add", ".")
    git("commit", "-qm", "exclusions")
    git("clone", "-q", "--bare", repo, tmp / "exclusions.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "exclusions.git")

    def exclusions(expected, code, *args, **options):
        spec.write_text("jarvis-spec 1\n" + "".join(f"forbid {n}\n" for n in expected),
                        encoding="utf-8")
        wanted = [("forbidden_path", status, name.encode().decode("latin-1"), hint)
                  for name, (status, hint) in expected.items()]
        assert rows(*local, *args, code=code, **options) == wanted
        return wanted

    near, clear = ("PASS", MATCH), ("PASS", None)
    passing = {
        "build": near, "BUILD/A": near, "*.o": near, "*.oNE": clear, "src/deep/debug": near,
        "SRC/deep/Debug/x": near, "tp\u00a0one": near, "*.N.O": clear,
        # Nested names, parts of names and letters outside ASCII are unrelated.
        "debug": clear, "buil": clear, "build/b": clear, "*.c": clear, "\u00e9t\u00e9": clear,
    }
    wanted = exclusions(passing, 0)
    assert rows("receipt", "--spec", spec, code=0) == wanted
    # Without evidence there is no hint, even where a similar name is listed.
    skipped = [(c[0], "SKIPPED", c[2], None) for c in wanted]
    assert rows("receipt", "--spec", spec, "--tag", "absent", code=1) == skipped
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        "case \" $* \" in *' -r -t '*)"
        f" printf '100644 blob {'a' * 40}\\tMAIN.O\\0''100644 blob'; exit 0 ;; esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    lost = [(c[0], "UNKNOWN", c[2], None) for c in wanted]
    assert rows(*local, code=2, extra=dict(PATH=path)) == lost
    # A rule that names only a suffix is a literal path. A file, not a folder or a
    # submodule, has to end with it. The hints above take priority.
    repo = tmp / "endings"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    for name in ("main.o", "lib.tar.gz", "kept.d/a", ".LOG", "x.log", "x.obj", "prod.env", "lib/.env",
                 "caf\u00e9.\u00e9x"):
        put(name)
    (repo / "run.lnk").symlink_to("main.o")
    git("add", ".")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},dep.mod")
    git("commit", "-qm", "endings")
    git("clone", "-q", "--bare", repo, tmp / "endings.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "endings.git")
    end, clear = ("PASS", ENDING), ("PASS", None)
    wanted = exclusions({
        ".o": end, ".tar.gz": end, ".lnk": end, ".\u00e9x": end,
        ".obj": end, ".Obj": clear, ".log": ("PASS", MATCH), ".env": ("PASS", "this revision has this name in "
                                                  "a subfolder; paths start at the repository "
                                                  "root"),
        ".d": clear, ".mod": clear, ".a": clear, "o": clear, ".tar": clear,
        "lib/.o": clear, "x/.gz": clear,
    }, 0)
    # The receipt also warns about the gitlink without .gitmodules, hence exit 1.
    assert rows("receipt", "--spec", spec, code=1) == wanted
    assert rows("receipt", "--spec", spec, "--tag", "absent", code=1) == [
        (c[0], "SKIPPED", c[2], None) for c in wanted]
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        f"case \" $* \" in *' -r -t '*) '{shutil.which('git')}' \"$@\"; exit 1 ;; esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    assert rows(*local, code=2, extra=dict(PATH=path)) == [
        (c[0], "UNKNOWN", c[2], None) for c in wanted]
    print("ok an exclusion that names only a suffix")

    repo = tmp / "exclusions"
    git("remote", "-v")
    git("update-index", "--add", "--cacheinfo", f"160000,{'a' * 40},mod")
    git("commit", "-qm", "submodule")
    exclusions({"mod/File": ("UNKNOWN", None), "Build": ("FAIL", LISTING), "build": near}, 2)
    print("ok passing exclusions mention another letter case")

    # An accented letter has two spellings that look the same. Commit both without any
    # file, since a file system can turn one into the other.
    repo = tmp / "accents"
    git("init", "-q", "-b", "main", repo, cwd=tmp)
    acute, grave = "e\u0301", "e\u0300"  # The decomposed forms of U+00E9 and U+00E8.
    blob = sp.run(["git", "-C", repo, "hash-object", "-w", "--stdin"], input=b"", env=env,
                  capture_output=True, check=True, timeout=30).stdout.decode().strip()
    entries = {f"r{acute}sum{acute}.md": 100644, "th\u00e8se.txt": 100755,
               f"No{acute}l/a.txt": 100644, f"Di{acute}/b": 100644,
               f"notes-{acute}.bak": 100644,
               f"x.sav{acute}": 100644, f"li{acute}.txt": 120000,
               "both-\u00e9.C": 100644, f"both-{acute}.c": 100644,
               f"own-{acute}.c": 100644, "own-\u00e9.c": 100644,
               "deep/viet-e\u0302\u0301.c": 100644}
    # Git for macOS composes its arguments but not its input.
    sp.run(["git", "-C", repo, "update-index", "-z", "--index-info"], env=env, check=True,
           input="".join(f"{mode} {blob}\t{name}\0" for name, mode in entries.items()).encode(),
           capture_output=True, timeout=30)
    git("commit", "-qm", "accents")
    git("clone", "-q", "--bare", repo, tmp / "accents.git", cwd=tmp)
    git("remote", "add", "origin", tmp / "accents.git")
    required = {
        "r\u00e9sum\u00e9.md": ACCENTS, f"r\u00e9sum{acute}.md": ACCENTS,  # One letter differs.
        f"th{grave}se.txt": ACCENTS, "No\u00e9l/a.txt": ACCENTS,
        # Another letter, a different accent, letter case too, a link or another name.
        "resume.md": None, f"r{grave}sum{acute}.md": None, "R\u00e9sum\u00e9.md": None,
        "li\u00e9.txt": None, "\u00e9": None,
        # Letter case is named first. Letters that j find does not know give no hint.
        "both-\u00e9.c": CASE, "deep/viet-\u1ebf.c": None,
    }
    spec.write_text("jarvis-spec 1\n" + "".join(f"require {n}\n" for n in required) +
                    "executable own-\u00e9.c\nexecutable th\u00e8se.txt\n"
                    f"forbid notes-\u00e9.bak\nforbid *.sav\u00e9\nforbid Di\u00e9\n"
                    f"forbid notes-{grave}.bak\nforbid *.av\u00e9\nforbid x.sav{acute}\n"
                    "forbid BOTH-\u00e9.C\n", encoding="utf-8")

    def printed_rows(kind, found):
        return [(kind, "FAIL", printed(name), hint) for name, hint in found.items()]

    expected = printed_rows("required_file", required) + [
        ("executable_file", "FAIL", printed("own-\u00e9.c"), MODE),
        ("executable_file", "PASS", printed("th\u00e8se.txt"), None),
        ("forbidden_path", "PASS", printed("notes-\u00e9.bak"), MATCH_ACCENTS),
        ("forbidden_path", "PASS", printed("*.sav\u00e9"), MATCH_ACCENTS),
        ("forbidden_path", "PASS", printed("Di\u00e9"), MATCH_ACCENTS),
        ("forbidden_path", "PASS", printed(f"notes-{grave}.bak"), None),
        ("forbidden_path", "PASS", printed("*.av\u00e9"), None),
        ("forbidden_path", "FAIL", printed(f"x.sav{acute}"), LISTING),
        ("forbidden_path", "PASS", printed("BOTH-\u00e9.C"), MATCH)]
    assert rows(*local, code=1) == expected
    assert rows("receipt", "--spec", spec, code=1) == advertised(expected)
    # Git for macOS composes its arguments, so a decomposed name can pass there.
    alone = {n: h for n, h in required.items() if sys.platform != "darwin" or
             "\u0301" not in n and "\u0300" not in n}
    options = [part for name in alone for part in ("--require", name)]
    assert rows("receipt", *options, code=1) == printed_rows("required_file", alone)
    # The names are listed, but the listing has no proper end.
    (wrapper / "git").write_text(
        "#!/bin/sh\n"
        f"case \" $* \" in *' -r -t '*) '{shutil.which('git')}' \"$@\"; exit 1 ;; esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    extra = dict(PATH=path)
    assert rows(*local, code=2, extra=extra) == [(c[0], "UNKNOWN", c[2], None) for c in expected]
    assert rows("receipt", *options, code=2, extra=extra) == [
        (*c[:3], None) for c in printed_rows("required_file", alone)]
    print("ok names that differ only by the form of their accented letters")
