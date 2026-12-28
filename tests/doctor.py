"""Read-only diagnostic checks with synthetic Git metadata and isolated state."""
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


def run(*args, code=0):
    # Background maintenance must not outlive setup and change a later byte snapshot.
    argv = ["git", "-c", "maintenance.auto=false", *args[1:]] if args[0] == "git" else args
    proc = sp.run(argv, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (args[1:3], proc.returncode)
    return proc


def files():
    return {p.relative_to(root): (p.lstat().st_mode, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def check(code=0, order=None, **expected):
    before = files()
    proc = run(binary, "doctor", "--json", code=code)
    assert not proc.stderr and b"private-marker" not in proc.stdout
    report = json.loads(proc.stdout)
    assert set(report) == {"schema", "checks", "exit_code"}
    assert report["schema"] == 1 and report["exit_code"] == code
    if order is not None:
        assert [row["id"] for row in report["checks"]] == order, report
    checks = {c["id"]: c["status"] for c in report["checks"]}
    for key, value in expected.items():
        assert checks[key] == value, checks
    assert files() == before
    return {c["id"]: c["detail"] for c in report["checks"]}


with tempfile.TemporaryDirectory(prefix="jarvis-doctor-") as home:
    cwd = root = Path(home).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root.parent), XDG_STATE_HOME=str(root / "state"))
    check(git="PASS", state="SKIPPED", worktree="SKIPPED")
    run(binary, "doctor", "--unknown", code=64)
    run(binary, "doctor", "--help")

    # A repository Git refuses or cannot read is not the same as no repository.
    broken = root / "private-marker-broken"
    nested = broken / "private-marker-nested"
    alias = root / "private-marker-alias"
    run("git", "init", broken)
    nested.mkdir()
    alias.symlink_to(broken)
    unopened = ["git", "worktree", "state", "history", "project_index"]
    config, head = broken / ".git" / "config", broken / ".git" / "HEAD"
    for path, content in ((config, b"[private-marker"), (head, b"private-marker\n"),
                          (config, b"[core]\nrepositoryformatversion = 99\n"),
                          # As written by a newer Git for a feature this one lacks.
                          (config, b"[core]\nrepositoryformatversion = 1\n"
                                   b"[extensions]\nprivate-marker = true\n")):
        original = path.read_bytes()
        path.write_bytes(content)
        for cwd in (broken, nested, broken / ".git"):
            details = check(2, order=unopened, worktree="UNKNOWN")
            assert "git status" in details["worktree"], details
        cwd = nested
        plain = run(binary, "doctor", code=2)
        assert b"private-marker" not in plain.stdout and not plain.stderr
        row = next(line for line in plain.stdout.splitlines() if b" worktree " in line)
        assert len(row) < 80, row
        path.write_bytes(original)
    env["GIT_TEST_ASSUME_DIFFERENT_OWNER"] = "1"
    check(2, order=unopened, worktree="UNKNOWN")
    env.pop("GIT_TEST_ASSUME_DIFFERENT_OWNER")

    # Look exactly as far as Git does: found when healthy, UNKNOWN when broken.
    ceiling = env["GIT_CEILING_DIRECTORIES"]
    original = config.read_bytes()
    for value, cwd, found in (
            (broken, nested, False), (f"{broken}/", nested, False),
            (alias, nested, False), (f"relative:{root}:{broken}", nested, False),
            (f":{broken}", nested, False), ("/", nested, True),
            (f":{alias}", nested, True), (nested, nested, True),
            (broken, broken, True), (str(broken)[:-1], nested, True)):
        env["GIT_CEILING_DIRECTORIES"] = str(value)
        check(1 if found else 0, worktree="PASS" if found else "SKIPPED")
        config.write_bytes(b"[private-marker")
        check(2 if found else 0, worktree="UNKNOWN" if found else "SKIPPED")
        config.write_bytes(original)
    env["GIT_CEILING_DIRECTORIES"] = ceiling

    # A linked worktree whose private Git directory is gone.
    linked = root / "private-marker-linked"
    linked.mkdir()
    (linked / ".git").write_text(f"gitdir: {root}/private-marker-gone\n")
    cwd = linked
    check(2, order=unopened, worktree="UNKNOWN")

    # Git passes over an empty .git directory and keeps looking above it.
    for parent, code, status in ((root / "empty", 0, "SKIPPED"), (nested, 2, "UNKNOWN")):
        (parent / ".git").mkdir(parents=True)
        cwd = parent
        config.write_bytes(b"[private-marker")
        check(code, worktree=status)
        config.write_bytes(original)
    cwd = root
    check(worktree="SKIPPED")

    # A setting can hide a checkout from Git. Other layouts without a worktree stay skipped.
    def row(where, code, status, setting=None):
        global cwd
        cwd = where
        order = ["git", "worktree", "state", "history", "project_index"]
        if "GIT_DIR" in env:
            order.insert(2, "environment")
            code = code or 1
        detail = check(code, order=order, worktree=status)["worktree"]
        if setting:
            assert detail.endswith(f"see git config --show-origin {setting}"), detail
            plain = run(binary, "doctor", code=code)
            assert f"UNKNOWN  worktree         {setting} ".encode() in plain.stdout
            assert b"private-marker" not in plain.stdout and not plain.stderr
        else:
            assert detail == "no accessible worktree, retry in a trusted clone", detail
        # The dashboard follows the same rule. It keeps a worktree that a variable
        # places elsewhere unreadable, although no setting hides a checkout.
        if "GIT_DIR" not in env and "GIT_WORK_TREE" not in env:
            data = json.loads(run(binary, "--json", code=2 if setting else 0).stdout)
            assert data["repository_unreadable"] is bool(setting), data

    def copy(name):
        target = root / f"private-marker-{name}"
        shutil.copytree(source, target)
        return target

    identity = ("-c", "user.name=Sample", "-c", "user.email=a@example.invalid")
    source = root / "private-marker-source"
    run("git", "init", "-q", source)
    (source / "private-marker-file").write_text("private-marker\n")
    run("git", "-C", source, "add", "private-marker-file")
    run("git", "-C", source, *identity, "commit", "-q", "-m", "private-marker")

    for name, value in (("copy", source), ("gone", root / "private-marker-none")):
        copied = copy(name)
        (copied / "private-marker-sub").mkdir()
        run("git", "-C", copied, "config", "core.worktree", str(value))
        for where in (copied, copied / "private-marker-sub"):
            row(where, 2, "UNKNOWN", "core.worktree")
        for where in (copied / ".git", copied / ".git" / "refs"):
            row(where, 0, "SKIPPED")
    flagged = copy("flag")
    (flagged / "private-marker-sub").mkdir()
    run("git", "-C", flagged, "config", "core.bare", "true")
    for where in (flagged, flagged / "private-marker-sub"):
        row(where, 2, "UNKNOWN", "core.bare")
    row(flagged / ".git", 0, "SKIPPED")
    # Both settings: Git only warns and reads the repository as bare.
    run("git", "-C", flagged, "config", "core.worktree", str(source))
    row(flagged, 2, "UNKNOWN", "core.bare")
    separate = root / "private-marker-separate"
    cwd = root
    run("git", "clone", "-q", "--separate-git-dir", root / "private-marker-gitdir",
        source, separate)
    run("git", "-C", separate, "config", "core.bare", "true")
    row(separate, 2, "UNKNOWN", "core.bare")

    cwd = root
    real = root / "private-marker-real.git"
    run("git", "clone", "-q", "--bare", source, real)
    row(real, 0, "SKIPPED")
    row(real / "refs", 0, "SKIPPED")
    layout = root / "private-marker-layout"
    cwd = root
    run("git", "clone", "-q", "--bare", source, layout / ".bare")
    (layout / ".git").write_text("gitdir: ./.bare\n")
    row(layout, 0, "SKIPPED")
    # Inside .bare, j does not open the repository, as before.
    cwd = layout / ".bare"
    check(2, worktree="UNKNOWN")
    # A clone converted to that layout keeps its old index.
    converted = copy("converted")
    (converted / ".git").rename(converted / ".bare")
    (converted / ".git").write_text("gitdir: ./.bare\n")
    run("git", "-C", converted, "config", "core.bare", "true")
    row(converted, 0, "SKIPPED")

    # Linked worktrees and submodules, also from their Git directories.
    linked = root / "private-marker-worktree"
    cwd = root
    run("git", "-C", source, "worktree", "add", "-q", "--detach", linked)
    superproject = copy("super")
    run("git", "-C", superproject, "-c", "protocol.file.allow=always", "submodule", "add",
        "-q", str(source), "module")
    # A detached HEAD has no upstream. The submodule is a healthy clone.
    for where, code in ((linked, 1), (layout / "tree", 1), (superproject / "module", 0)):
        cwd = root
        if where.parent == layout:
            run("git", "-C", layout, "worktree", "add", "-q", "--detach", where)
        cwd = where
        check(code, worktree="PASS")
    for where in (source / ".git" / "worktrees" / linked.name,
                  superproject / ".git" / "modules" / "module"):
        row(where, 0, "SKIPPED")

    # A hook or the user chose the repository or the worktree.
    env["GIT_DIR"] = str(source / ".git")
    env["GIT_WORK_TREE"] = str(source)
    row(root, 0, "SKIPPED")
    del env["GIT_WORK_TREE"]
    env["GIT_DIR"] = str(flagged / ".git")
    row(flagged, 0, "SKIPPED")
    env["GIT_DIR"] = str(root / "private-marker-copy" / ".git")
    row(root / "private-marker-copy", 0, "SKIPPED")
    del env["GIT_DIR"]
    env["GIT_WORK_TREE"] = str(source)
    cwd = superproject
    check(1, order=["git", "worktree", "environment", "state", "history", "project_index"],
          worktree="SKIPPED")
    del env["GIT_WORK_TREE"]
    cwd = root

    shim_dir = root / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "target = os.environ.get('DOCTOR_TARGET')\n"
        "variant = os.environ.get('DOCTOR_VARIANT')\n"
        "if args[-1:] == ['version']:\n"
        "    command = 'version'\n"
        "    reply = b'git version 2.45.1\\n'\n"
        "elif args[-2:] == ['--is-inside-work-tree', '--show-cdup']:\n"
        "    command = 'above'\n"
        "    reply = b'true\\n\\n'\n"
        "elif '--is-inside-work-tree' in args:\n"
        "    command = 'worktree'\n"
        "    reply = b'false\\n' if 'DOCTOR_FALSE' in os.environ else b'true\\n'\n"
        "elif '--show-toplevel' in args:\n"
        "    command = 'toplevel'\n"
        "    reply = os.fsencode(os.path.dirname(os.path.abspath(__file__))) + b'\\n'\n"
        "elif 'diff' in args:\n"
        "    raise SystemExit(int(os.environ.get('DOCTOR_METADATA', '0')))\n"
        "elif 'symbolic-ref' in args:\n"
        "    command = 'head'\n"
        "    reply = b'refs/heads/private-marker\\n'\n"
        "elif 'show-ref' in args:\n"
        "    raise SystemExit(int(os.environ.get('DOCTOR_REF', '125')))\n"
        "elif 'ls-files' in args:\n"
        "    raise SystemExit(0)\n"
        "elif '--is-inside-git-dir' in args:\n"
        "    command = 'outside'\n"
        "    reply = b'false\\nfalse\\n/private-marker\\n'\n"
        "elif '--absolute-git-dir' in args:\n"
        "    command = 'selected'\n"
        "    reply = os.fsencode(os.getcwd()) + b'\\n'\n"
        "elif '--is-shallow-repository' in args:\n"
        "    command = 'clone'\n"
        "    reply = b'false\\n'\n"
        "elif 'config' in args:\n"
        "    raise SystemExit(1)\n"
        "elif args[-2:] == ['remote', '-v']:\n"
        "    command = 'remote'\n"
        "    reply = b'origin\\tprivate-marker (fetch)\\norigin\\tprivate-marker (push)\\n'\n"
        "elif 'get-url' in args:\n"
        "    command = 'push' if '--push' in args else 'fetch'\n"
        "    reply = b'private-marker\\n'\n"
        "elif '@{upstream}' in args:\n"
        "    command = 'upstream'\n"
        "    reply = b'refs/remotes/origin/main\\n'\n"
        "elif args[-2:] == ['--git-path', 'objects']:\n"
        "    command = 'objects'\n"
        "    reply = b'\\n.\\n'\n"
        "else:\n"
        "    raise SystemExit(125)\n"
        "if command == target:\n"
        "    if variant == 'no_lf':\n"
        "        reply = reply[:-1]\n"
        "    elif variant == 'multiline':\n"
        "        reply += b'private-marker-diagnostic\\n'\n"
        "    elif variant == 'nul':\n"
        "        reply = reply[:-1] + b'\\0private-marker-diagnostic\\n'\n"
        "    elif variant == 'empty':\n"
        "        reply = b''\n"
        "    elif variant == 'blank_line':\n"
        "        reply += b'\\n'\n"
        "    elif variant == 'apple':\n"
        "        reply = b'git version 2.45.1 (Apple Git-154)\\n'\n"
        "    elif variant == 'vendor':\n"
        "        reply = b'git version 2.45.1.vendor.7\\n'\n"
        "    elif variant == 'false':\n"
        "        reply = b'false\\n'\n"
        "    elif variant == 'multiple':\n"
        "        reply += reply.replace(b'origin', b'second')\n"
        "    elif variant == 'filtered':\n"
        "        reply = reply.replace(b'(fetch)', b'(fetch) [blob:none]')\n"
        "    elif variant == 'no_url':\n"
        "        reply = b'origin\\t\\n'\n"
        "    elif variant == 'empty_url':\n"
        "        reply = b'origin\\t (fetch)\\norigin\\t (push)\\n'\n"
        "    elif variant == 'push_only':\n"
        "        reply = b'origin\\t\\norigin\\tprivate-marker (push)\\n'\n"
        "    elif variant == 'local':\n"
        "        reply = b'refs/heads/main\\n'\n"
        "    elif variant == 'empty_remote_ref':\n"
        "        reply = b'refs/remotes/\\n'\n"
        "    elif variant == 'elsewhere':\n"
        "        reply = os.fsencode(os.path.dirname(os.path.abspath(__file__))) + b'\\n'\n"
        "    elif variant == 'absent':\n"
        "        raise SystemExit(128)\n"
        "os.write(1, reply)\n"
    )
    shim.chmod(0o700)
    original_path = env["PATH"]
    env["PATH"] = str(shim_dir) + os.pathsep + original_path
    short = ["git", "state", "history", "project_index"]
    worktree_short = ["git", "worktree", "state", "history", "project_index"]
    full = ["git", "worktree", "metadata", "filters", "remotes", "upstream", "state", "history",
            "project_index"]
    for target, order in (("version", short), ("worktree", worktree_short),
                          ("selected", worktree_short), ("upstream", full)):
        env["DOCTOR_TARGET"] = target
        name = {"version": "git", "selected": "worktree"}.get(target, target)
        for variant in ("no_lf", "multiline", "nul", "empty"):
            env["DOCTOR_VARIANT"] = variant
            check(2, order=order, **{name: "UNKNOWN"})
    # The selected repository must be found on the way up.
    env["DOCTOR_TARGET"] = "selected"
    env["DOCTOR_VARIANT"] = "elsewhere"
    check(2, order=worktree_short, worktree="UNKNOWN")
    # Below the top, this could be a submodule folder without its .git.
    env["DOCTOR_TARGET"] = "above"
    for variant in ("no_lf", "multiline", "nul", "empty", "absent"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=full, worktree="UNKNOWN")
    env["DOCTOR_TARGET"] = "objects"
    for variant in ("no_lf", "multiline", "nul", "empty"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=full[:6] + ["objects"] + full[6:], objects="UNKNOWN")
    env["DOCTOR_TARGET"] = "remote"
    for variant in ("no_lf", "multiline", "nul", "blank_line"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=full, remotes="UNKNOWN")

    # Addresses that cannot be read are unknown, several or different ones are known.
    for target in ("fetch", "push"):
        env["DOCTOR_TARGET"] = target
        for variant, code, status in (("no_lf", 2, "UNKNOWN"), ("nul", 2, "UNKNOWN"),
                                      ("empty", 2, "UNKNOWN"), ("absent", 2, "UNKNOWN"),
                                      ("multiline", 1, "WARNING"), ("local", 1, "WARNING")):
            env["DOCTOR_VARIANT"] = variant
            check(code, order=full, remotes=status)

    # Without a worktree path, state may be inside it: never report it as fine.
    env["DOCTOR_TARGET"] = "toplevel"
    for variant in ("no_lf", "multiline", "nul", "empty", "absent"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=full, worktree="PASS", state="UNKNOWN", history="SKIPPED")

    # Complete history adds no row. Anything unclear must not look complete.
    env["DOCTOR_TARGET"] = "clone"
    clone = full[:4] + ["clone"] + full[4:]
    for variant in ("no_lf", "multiline", "nul", "empty", "local", "absent"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=clone, clone="UNKNOWN")

    # Complete command-specific formats retain their established meanings.
    env["DOCTOR_TARGET"] = "version"
    for variant in ("apple", "vendor"):
        env["DOCTOR_VARIANT"] = variant
        check(order=full, git="PASS", worktree="PASS", remotes="PASS", upstream="PASS")
    env["DOCTOR_TARGET"] = "worktree"
    env["DOCTOR_VARIANT"] = "false"
    check(2, order=worktree_short, git="PASS", worktree="UNKNOWN")
    # A false reply is only explained by a complete answer to the next question.
    env["DOCTOR_FALSE"] = "1"
    env["DOCTOR_TARGET"] = "outside"
    for variant in ("no_lf", "nul", "empty", "false", "absent"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=worktree_short, worktree="UNKNOWN")
    del env["DOCTOR_FALSE"]
    env["DOCTOR_TARGET"] = "remote"
    for variant in ("empty", "no_url", "empty_url", "push_only"):
        env["DOCTOR_VARIANT"] = variant
        check(1, order=full, remotes="WARNING")
    env["DOCTOR_VARIANT"] = "filtered"
    check(order=full, remotes="PASS")
    env["DOCTOR_VARIANT"] = "multiple"
    check(1, order=full, remotes="WARNING")
    env["DOCTOR_TARGET"] = "upstream"
    for variant in ("local", "absent"):
        env["DOCTOR_VARIANT"] = variant
        check(1, order=full, upstream="WARNING")
    env["DOCTOR_VARIANT"] = "empty_remote_ref"
    check(2, order=full, upstream="UNKNOWN")
    env.pop("DOCTOR_TARGET")
    env.pop("DOCTOR_VARIANT")

    # A Git error fails and a failed probe or unexpected status is unknown.
    for metadata, ref, code, status in (
            ("1", "125", 2, "UNKNOWN"), ("125", "125", 2, "UNKNOWN"),
            ("128", "0", 1, "FAIL"), ("128", "1", 1, "FAIL"),
            ("128", "2", 0, "PASS"), ("128", "125", 2, "UNKNOWN")):
        env.update(DOCTOR_METADATA=metadata, DOCTOR_REF=ref)
        check(code, order=full, metadata=status)
    env.update(DOCTOR_METADATA="128", DOCTOR_REF="2", DOCTOR_TARGET="head")
    for variant in ("no_lf", "multiline", "nul", "empty"):
        env["DOCTOR_VARIANT"] = variant
        check(2, order=full, metadata="UNKNOWN")
    for name in ("DOCTOR_METADATA", "DOCTOR_REF", "DOCTOR_TARGET", "DOCTOR_VARIANT"):
        env.pop(name)
    env["PATH"] = original_path

    project = root / "private-marker-repo"
    run("git", "init", "-b", "private-marker-branch", project)
    cwd = project
    index = project / ".git" / "index"
    check(1, worktree="PASS", metadata="PASS", filters="PASS", remotes="WARNING",
          upstream="WARNING")
    index.write_bytes(b"private-marker-garbage")
    check(1, metadata="FAIL")
    index.unlink()
    (project / "private-marker-file").write_text("private-marker\n")
    run("git", "add", "private-marker-file")
    check(1, metadata="PASS")
    run("git", "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "private-marker")
    remote = root / "private-marker-remote"
    run("git", "clone", "--bare", ".", remote)
    run("git", "remote", "add", "origin", remote)
    run("git", "fetch", "origin")
    run("git", "branch", "--set-upstream-to=origin/private-marker-branch")
    remote.rename(root / "disconnected")
    check(metadata="PASS", remotes="PASS", upstream="PASS")

    # No fetch updates the cached copy of a branch that a negative refspec excludes.
    for rule in ("^refs/heads/private-marker-branch", "^refs/heads/private-marker-*"):
        run("git", "config", "--add", "remote.origin.fetch", rule)
        details = check(1, remotes="PASS", upstream="WARNING")
        assert "left out by the fetch settings" in details["upstream"], details
        rows = {row["id"]: row for row in json.loads(
            run(binary, "doctor", "--json", code=1).stdout)["checks"]}
        assert "--unset-all" in rows["upstream"]["hint"], rows["upstream"]
        run("git", "config", "--unset-all", "remote.origin.fetch", "^\\^")
    run("git", "config", "--add", "remote.origin.fetch", "^refs/heads/other")
    check(remotes="PASS", upstream="PASS")
    # A branch without a commit has no ref to list, but its settings are readable.
    run("git", "symbolic-ref", "HEAD", "refs/heads/private-marker-new")
    for merge, code, status in (("private-marker-branch", 0, "PASS"), ("other", 1, "WARNING")):
        run("git", "config", "branch.private-marker-new.remote", "origin")
        run("git", "config", "branch.private-marker-new.merge", f"refs/heads/{merge}")
        details = check(code, remotes="PASS", upstream=status)
        assert ("left out" in details["upstream"]) == (merge == "other"), details
    run("git", "symbolic-ref", "HEAD", "refs/heads/private-marker-branch")
    run("git", "config", "--unset-all", "remote.origin.fetch", "^\\^")

    # Git passes over an unusable .git and describes the repository above it.
    nested = project / "private-marker-nested"
    deep = nested / "deep"
    run("git", "init", nested)
    deep.mkdir()
    marker, away = nested / ".git", root / "private-marker-away"
    for cwd in (nested, deep):
        check(1, order=full, worktree="PASS", remotes="WARNING")
        for name in ("HEAD", "objects", "refs"):
            (marker / name).rename(away)
            check(1, order=worktree_short, worktree="FAIL")
            plain = run(binary, "doctor", code=1)
            assert b"FAIL     worktree" in plain.stdout and b".git" in plain.stdout
            assert b"private-marker" not in plain.stdout and not plain.stderr
            env["GIT_DIR"] = str(project / ".git")
            check(1, worktree="PASS", environment="WARNING")
            del env["GIT_DIR"]
            away.rename(marker / name)
        head = (marker / "HEAD").read_bytes()
        (marker / "HEAD").write_bytes(b"private-marker-garbage\n")
        check(1, order=worktree_short, worktree="FAIL")
        (marker / "HEAD").write_bytes(head)
    cwd = marker / "refs"
    (marker / "HEAD").rename(away)
    check(1, order=worktree_short, worktree="FAIL")
    away.rename(marker / "HEAD")
    cwd = deep
    marker.rename(away)
    marker.symlink_to(root / "private-marker-absent")
    check(1, order=worktree_short, worktree="FAIL")
    marker.unlink()

    # Ordinary directories, links and .git files still select their repository.
    check(order=full, worktree="PASS", remotes="PASS")
    marker.mkdir()  # Git ignores an empty directory
    check(order=full, worktree="PASS", remotes="PASS")
    marker.rmdir()
    marker.symlink_to(away)
    check(1, order=full, worktree="PASS", remotes="WARNING")
    marker.unlink()
    marker.write_text(f"gitdir: {away}\n")  # as in a submodule
    check(1, order=full, worktree="PASS", remotes="WARNING")
    marker.unlink()
    linked = project / "private-marker-linked"
    cwd = project
    run("git", "worktree", "add", "-b", "private-marker-side", linked)
    cwd = linked
    check(1, order=full, worktree="PASS", remotes="PASS", upstream="WARNING")
    cwd = project
    run("git", "worktree", "remove", linked)

    # Git lists a remote for any key. Only a URL makes it a destination.
    config = root / "private-marker-config"
    config.write_text("[remote \"origin\"]\n\tprune = true\n")
    env["GIT_CONFIG_GLOBAL"] = str(config)
    check(remotes="PASS", upstream="PASS")
    run("git", "config", "--unset", "remote.origin.url")
    check(1, remotes="WARNING", upstream="PASS")
    plain = run(binary, "doctor", code=1)
    assert b"private-marker" not in plain.stdout and not plain.stderr
    run("git", "config", "remote.origin.url", remote)
    env["GIT_CONFIG_GLOBAL"] = os.devnull

    # Another remote without an address changes nothing, with or without an upstream.
    config.write_text("[remote \"private-marker-global\"]\n\tprune = true\n")
    env["GIT_CONFIG_GLOBAL"] = str(config)
    healthy = "one configured remote, connectivity untested"
    assert check(order=full, remotes="PASS", upstream="PASS")["remotes"] == healthy
    run("git", "checkout", "-q", "-b", "private-marker-topic")
    assert check(1, remotes="PASS", upstream="WARNING")["remotes"] == healthy
    run("git", "checkout", "-q", "--detach")
    assert check(1, remotes="PASS", upstream="WARNING")["remotes"] == healthy
    # Unless the branch follows it. Receipt then refuses, also when Git lists no such remote.
    run("git", "checkout", "-q", "private-marker-topic")
    setting = "branch.private-marker-topic.remote"
    run("git", "config", "branch.private-marker-topic.merge", "refs/heads/private-marker-topic")
    for name in ("private-marker-global", "private-marker-absent"):
        run("git", "config", setting, name)
        details = check(1, order=full, remotes="WARNING", upstream="WARNING")
        assert "upstream remote has no URL" in details["remotes"], details
        assert "--remote NAME" in details["remotes"], details
        assert b"is not configured in this repository" in run(binary, "receipt", code=1).stdout
    # The only remote, never pushed to, and a local upstream or an address keep their rows.
    for name in ("origin", ".", remote):
        run("git", "config", setting, name)
        assert check(1, order=full, remotes="PASS", upstream="WARNING")["remotes"] == healthy
    run("git", "checkout", "-q", "private-marker-branch")
    run("git", "branch", "-D", "private-marker-topic")

    # Receipt compares one address. Doctor names the same cause and next step.
    def refused_addresses():
        details = check(1, order=full, remotes="WARNING", upstream="PASS")
        rows = {}
        for command, code in (("doctor", 1), ("receipt", 2)):
            report = json.loads(run(binary, command, "--json", code=code).stdout)
            rows[command] = {row["id"]: row for row in report["checks"]}
        ours, theirs = rows["doctor"]["remotes"], rows["receipt"]["remote"]
        assert details["remotes"] == theirs["detail"] and ours["hint"] == theirs["hint"], ours
        assert "--remote" in ours["hint"], ours
        plain = run(binary, "doctor", code=1).stdout
        assert b"private-marker" not in plain and b"example" not in plain, plain

    local = project / ".git" / "config"
    ordinary = local.read_bytes()
    push = "remote.origin.pushurl"
    for settings in (((push, "git@private-marker.example.invalid:app.git"),),
                     ((push, remote), (push, "private-marker-second")),
                     (("remote.origin.url", "private-marker-second"),),
                     # The push address equals the first fetch address, not the second.
                     (("remote.origin.url", "private-marker-second"), (push, remote)),
                     (("url.private-marker.example.invalid:.pushInsteadOf", root),)):
        for key, value in settings:
            run("git", "config", "--add", key, value)
        refused_addresses()
        # The same when the upstream selects this remote among several.
        run("git", "remote", "add", "private-marker-second", root / "private-marker-absent")
        refused_addresses()
        run("git", "remote", "remove", "private-marker-second")
        run("git", "checkout", "-q", "--detach")
        check(1, remotes="WARNING", upstream="WARNING")
        run("git", "checkout", "-q", "private-marker-branch")
        local.write_bytes(ordinary)
    # An equal push address leaves one destination.
    run("git", "config", push, remote)
    assert check(order=full, remotes="PASS")["remotes"] == healthy
    local.write_bytes(ordinary)
    # Git lists a remote of the global configuration, but receipt cannot use it.
    run("git", "config", "--unset", "remote.origin.url")
    run("git", "config", "--unset-all", "remote.origin.fetch")
    config.write_text(f"[remote \"origin\"]\n\turl = {remote}\n"
                      "\tfetch = +refs/heads/*:refs/remotes/origin/*\n")
    details = check(1, order=full, remotes="WARNING", upstream="PASS")
    assert "configured in this repository" in details["remotes"], details
    run(binary, "receipt", code=1)
    local.write_bytes(ordinary)
    env["GIT_CONFIG_GLOBAL"] = os.devnull

    # Several remotes are fine while plain receipt follows the upstream.
    alternate = "private-marker-alternate"
    (root / "disconnected").rename(remote)
    run("git", "remote", "add", alternate, root / "private-marker-absent")
    run("git", "checkout", "-b", "private-marker-work", "--track",
        "origin/private-marker-branch")
    details = check(remotes="PASS", upstream="PASS")
    assert "--" not in details["remotes"]
    run(binary, "receipt")
    run(binary, "receipt", "--remote", "origin", code=1)
    for key in ("remote.pushDefault", "branch.private-marker-work.pushRemote"):
        run("git", "config", key, alternate)
        details = check(1, remotes="WARNING", upstream="PASS")
        assert "--remote" in details["remotes"] and "--branch" in details["remotes"]
        run(binary, "receipt", code=2)
        run("git", "config", key, "origin")
        check(remotes="PASS")
        run("git", "config", "--unset", key)
    # One remote gets the same question, without a second warning for one cause.
    run("git", "remote", "remove", alternate)
    work = "branch.private-marker-work"
    current = "refs/heads/private-marker-work"
    config.write_text("[remote]\n\tpushDefault = private-marker-fork\n")
    env["GIT_CONFIG_GLOBAL"] = str(config)
    refused = [()]  # First the global setting alone.
    refused += [("--add", f"{work}.pushRemote", "private-marker-fork"),
                ("--add", f"{work}.merge", "refs/heads/private-marker-x"),
                ("--add", "remote.origin.push", f"{current}:refs/heads/private-marker-submit"),
                ("--add", "push.default", "current")]
    ordinary = local.read_bytes()
    # This Git answers "no upstream" to the first question about it, then names one.
    with tempfile.TemporaryDirectory(prefix="jarvis-doctor-once-") as folder:
        once, asked = Path(folder) / "git", Path(folder) / "asked"
        once.write_text(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"asked = {str(asked)!r}\n"
            "if '@{upstream}' in sys.argv:\n"
            "    first = not os.path.exists(asked)\n"
            "    open(asked, 'a').write('asked\\n')\n"
            "    if first:\n"
            "        raise SystemExit(128)\n"
            f"os.execv({shutil.which('git')!r}, ['git', *sys.argv[1:]])\n")
        once.chmod(0o700)
        path = env["PATH"]
        for setting in (("remote.origin.push", f"{current}:refs/heads/private-marker-submit"),
                        ("push.default", "current"),
                        ("--add", f"{work}.merge", "refs/heads/private-marker-x")):
            run("git", "config", *setting)
            env["PATH"] = folder + os.pathsep + path
            check(1, order=full, remotes="PASS", upstream="WARNING")
            env["PATH"] = path
            assert asked.read_text() == "asked\n", setting
            asked.unlink()
            local.write_bytes(ordinary)
    for setting in refused:
        if setting:
            run("git", "config", *setting)
        details = check(1, order=full, remotes="WARNING", upstream="PASS")
        assert "--remote" in details["remotes"] and "--branch" in details["remotes"]
        assert "several" not in details["remotes"], details
        run(binary, "receipt", code=2)
        run(binary, "receipt", "--remote", "origin", "--branch", "private-marker-branch")
        # The upstream check already covers a branch without one and a detached HEAD.
        run("git", "checkout", "-q", "--detach")
        assert check(1, remotes="PASS", upstream="WARNING")["remotes"] == healthy
        run("git", "checkout", "-q", "private-marker-work")
        run("git", "config", "--unset", f"{work}.remote")
        check(1, remotes="PASS", upstream="WARNING")
        local.write_bytes(ordinary)
        env["GIT_CONFIG_GLOBAL"] = os.devnull
    # Duplicate merge values across global and local configs, separated by another branch.
    config.write_text('[branch "private-marker-work"]\n\tmerge = refs/heads/private-marker-branch\n')
    env["GIT_CONFIG_GLOBAL"] = str(config)
    run("git", "config", "branch.private-marker-middle.remote", "origin")
    run("git", "config", "branch.private-marker-middle.merge", "refs/heads/private-marker-middle")
    details = check(1, order=full, remotes="WARNING", upstream="PASS")
    assert "--remote" in details["remotes"] and "--branch" in details["remotes"]
    run(binary, "receipt", code=2)
    local.write_bytes(ordinary)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    # Settings that leave the target alone.
    for setting in ((f"{work}.pushRemote", "origin"), ("push.default", "simple"),
                    ("remote.origin.push", "refs/heads/private-marker-other:refs/heads/x"),
                    ("branch.private-marker-other.merge", "refs/tags/private-marker")):
        run("git", "config", *setting)
        assert check(order=full, remotes="PASS", upstream="PASS")["remotes"] == healthy
        run(binary, "receipt")
        local.write_bytes(ordinary)
    # Receipt accepts simple remote names only.
    run("git", "remote", "rename", "origin", "private-marker/fork")
    check(1, order=full, remotes="WARNING", upstream="PASS")
    run(binary, "receipt", code=2)
    run("git", "remote", "rename", "private-marker/fork", "origin")
    local.write_bytes(ordinary)
    # Two lines are not a remote name, and a value can be missing.
    for text in ('[branch "private-marker-work"]\n\tpushRemote = "a\\nb"\n',
                 '[branch "private-marker-work"]\n\tpushRemote = ""\n'):
        local.write_bytes(ordinary + text.encode())
        check(2, order=full, remotes="UNKNOWN", upstream="PASS")
        run(binary, "receipt", code=2)
    local.write_bytes(ordinary)
    run("git", "remote", "add", alternate, root / "private-marker-absent")
    # The selected remote needs a URL, whatever the other one has.
    run("git", "config", "--unset", "remote.origin.url")
    details = check(1, remotes="WARNING", upstream="PASS")
    assert "upstream remote has no URL" in details["remotes"], details
    receipt = json.loads(run(binary, "receipt", "--json", code=1).stdout)
    checks = {row["id"]: row for row in receipt["checks"]}
    assert checks["remote"]["status"] == "FAIL"
    assert checks["remote"]["detail"] == "origin has no configured URL"
    assert "local_remote" not in checks and "remote_commit" not in checks
    run("git", "config", "remote.origin.url", remote)
    run("git", "config", "--unset", f"remote.{alternate}.url")
    assert check(remotes="PASS", upstream="PASS")["remotes"] == healthy
    run("git", "config", f"remote.{alternate}.url", root / "private-marker-absent")
    run("git", "branch", "--unset-upstream")
    details = check(1, remotes="WARNING", upstream="WARNING")
    assert "--remote" in details["remotes"] and "--branch" in details["remotes"]
    run("git", "checkout", "--detach")
    check(1, remotes="WARNING", upstream="WARNING")
    run("git", "checkout", "private-marker-branch")
    run("git", "remote", "remove", alternate)
    remote.rename(root / "disconnected")

    # Damage that makes departure and sweep incomplete cannot look healthy.
    original = index.read_bytes()
    index.write_bytes(b"private-marker-garbage")
    check(1, metadata="FAIL", upstream="PASS")
    plain = run(binary, "doctor", code=1)
    assert b"FAIL     metadata" in plain.stdout
    assert b"private-marker" not in plain.stdout and not plain.stderr
    index.write_bytes(original)
    if os.geteuid():  # root ignores file modes
        index.chmod(0)
        run(binary, "departure", code=2)
        assert run(binary, "doctor", code=1).stdout.count(b"FAIL ") == 1
        index.chmod(0o600)
    for name in ("HEAD^{tree}", "HEAD"):
        oid = run("git", "rev-parse", name).stdout.decode().strip()
        lost = project / ".git" / "objects" / oid[:2] / oid[2:]
        lost.rename(root / "lost")
        check(1, metadata="FAIL")
        run(binary, "departure", code=2)
        (root / "lost").rename(lost)
    # A staged change listed first must not hide a missing subtree after it.
    (project / "private-marker-tree").mkdir()
    (project / "private-marker-tree" / "file").write_text("one\n")
    run("git", "add", "private-marker-tree")
    run("git", "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "-m", "private-marker")
    oid = run("git", "rev-parse", "HEAD:private-marker-tree").stdout.decode().strip()
    (project / "a-staged").write_text("one\n")
    (project / "private-marker-tree" / "file").write_text("two\n")
    run("git", "add", ".")
    check(metadata="PASS")
    lost = project / ".git" / "objects" / oid[:2] / oid[2:]
    lost.rename(root / "lost")
    run(binary, "departure", code=2)
    check(1, metadata="FAIL")
    (root / "lost").rename(lost)
    run("git", "reset", "--hard", "HEAD~1")

    # Git skips a damaged cache file with an error and exit 0. Other checks are
    # then UNKNOWN, so doctor must not call the clone healthy.
    objects = project / ".git" / "objects"
    run("git", "repack", "-a", "-d")
    run("git", "commit-graph", "write", "--reachable")
    run("git", "multi-pack-index", "write")
    check(metadata="PASS")
    for cache in (objects / "info" / "commit-graph", objects / "pack" / "multi-pack-index"):
        original = cache.read_bytes()
        cache.chmod(0o600)
        for size in (0, 20, len(original) // 2, len(original) - 1):
            cache.write_bytes(original[:size])
            assert b"error: " in run("git", "status", "--porcelain").stderr
            details = check(2, order=full, metadata="UNKNOWN", upstream="PASS")
            assert details["metadata"] == ("Git printed an error but could continue, "
                                           "see git status")
            run(binary, "departure", code=2)
        plain = run(binary, "doctor", code=2)
        assert b"UNKNOWN  metadata" in plain.stdout and not plain.stderr
        assert b"private-marker" not in plain.stdout and cache.name.encode() not in plain.stdout
        cache.write_bytes(original)
        check(metadata="PASS")
    # A warning that leaves the reply complete is not such an error.
    run("git", "config", "core.fsyncObjectFiles", "true")
    assert b"warning: " in run("git", "status", "--porcelain").stderr
    check(metadata="PASS")
    run("git", "config", "--unset", "core.fsyncObjectFiles")

    # Trees that a partial clone has not fetched are unknown, not damaged.
    source = root / "disconnected"
    run("git", "-C", source, "config", "uploadpack.allowFilter", "true")
    partial = root / "private-marker-partial"
    run("git", "clone", "--no-checkout", "--filter=tree:0", source.as_uri(), partial)
    cwd = partial
    check(2, metadata="UNKNOWN", remotes="PASS", upstream="PASS")
    partial_index = cwd / ".git" / "index"
    partial_index.write_bytes(b"private-marker-garbage")
    check(1, metadata="FAIL")
    partial_index.unlink()
    head = cwd / ".git" / "refs" / "heads" / "private-marker-branch"
    original = head.read_bytes()
    head.write_bytes(b"1" * 40 + b"\n")
    check(1, metadata="FAIL")
    head.write_bytes(original)
    run("git", "read-tree", "HEAD")
    check(metadata="PASS")

    # Expanding a sparse index would write a tree object for the staged file.
    cwd = root
    sparse = root / "private-marker-sparse"
    run("git", "init", "-b", "main", sparse)
    cwd = sparse
    for name in ("in", "out"):
        (sparse / name).mkdir()
        (sparse / name / "file").write_text("one\n")
    run("git", "add", ".")
    run("git", "-c", "user.name=Sample", "-c", "user.email=a@example.invalid",
        "commit", "-m", "private-marker")
    run("git", "sparse-checkout", "set", "--cone", "--sparse-index", "in")
    (sparse / "in/new").touch()
    run("git", "add", "in/new")
    (sparse / "out").mkdir()
    (sparse / "out/file").write_text("two\n")
    objects = sorted((sparse / ".git/objects").rglob("*"))
    check(1, metadata="PASS")
    assert sorted((sparse / ".git/objects").rglob("*")) == objects
    cwd = project

    run("git", "checkout", "--detach")
    check(1, metadata="PASS", upstream="WARNING")
    run("git", "checkout", "private-marker-branch")
    ref = project / ".git" / "refs" / "heads" / "private-marker-branch"
    original = ref.read_bytes()
    ref.write_bytes(b"private-marker\n")
    check(1, metadata="FAIL")
    ref.write_bytes(original)
    check(metadata="PASS")

    run(binary, "pause", "private-marker-note")
    check(history="PASS", state="PASS")

    # Deterministic pause failures, matched against what pause itself does.
    state = root / "state" / "jarvis"
    lock = state / ".lock"
    for mode in (0o644, 0o400):
        lock.chmod(mode)
        details = check(1, state="FAIL", history="PASS")
        assert "in $XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by" in details["state"]
        run(binary, "pause", code=2)
    lock.chmod(0o600)
    alias = root / "lock-alias"
    os.link(lock, alias)
    check(1, state="FAIL", history="PASS")
    lock.unlink()
    lock.symlink_to(alias)
    check(1, state="FAIL", history="PASS")
    lock.unlink()
    lock.mkdir(mode=0o600)
    check(1, state="FAIL", history="PASS")
    lock.rmdir()
    alias.unlink()
    check(state="PASS", history="PASS")

    state_home = env["XDG_STATE_HOME"]
    env["XDG_STATE_HOME"] = str(root / "absent" / "nested")
    check(state="SKIPPED")
    env["XDG_STATE_HOME"] = str(root / "absent" / "..")
    check(1, state="FAIL", history="SKIPPED")
    run(binary, "pause", code=2)
    (root / "absent").rmdir()  # pause creates this component before refusing
    if os.geteuid():  # root ignores directory modes
        readonly = root / "readonly"
        readonly.mkdir(mode=0o500)
        for location in (readonly, readonly / "nested"):
            env["XDG_STATE_HOME"] = str(location)
            check(1, state="FAIL", history="SKIPPED")
            run(binary, "pause", code=2)
        readonly.rmdir()

    for value in (None, "private-marker-relative"):
        saved = env.copy()
        for name in ("HOME", "XDG_STATE_HOME"):
            if value is None:
                env.pop(name)
            else:
                env[name] = value
        details = check(1, state="FAIL", history="SKIPPED")
        assert "absolute" in details["state"] and "HOME" in details["state"]
        run(binary, "pause", code=2)
        env = saved
    env["XDG_STATE_HOME"] = state_home

    # Pause refuses state inside the worktree it saves, before and after that
    # state exists. Other worktrees and directories are unaffected.
    dotfiles = root / "private-marker-dotfiles"
    nested = dotfiles / "nested"
    run("git", "init", dotfiles)
    run("git", "init", nested)
    alias = root / "private-marker-state-alias"
    alias.symlink_to(dotfiles)
    env["XDG_STATE_HOME"] = str(dotfiles / "state")
    for history in ("SKIPPED", "PASS"):
        (dotfiles / "sub").mkdir(exist_ok=True)
        for cwd in (dotfiles, dotfiles / "sub", alias / "sub"):
            details = check(1, worktree="PASS", state="FAIL", history=history)
            assert "inside this worktree" in details["state"]
            assert "XDG_STATE_HOME" in details["state"]
            assert run(binary, "pause", code=2).stderr.count(b"inside the worktree") == 1
        for cwd, code in ((nested, 1), (project, 0), (root, 0)):
            check(code, state="PASS" if history == "PASS" else "SKIPPED", history=history)
        cwd = project
        run(binary, "pause")
    for location in (dotfiles, dotfiles / ".git"):
        env["XDG_STATE_HOME"] = str(location)
        cwd = dotfiles
        check(1, state="FAIL", history="SKIPPED")
        run(binary, "pause", code=2)
    # The default location, in a home directory that is itself a repository.
    saved = env.copy()
    del env["XDG_STATE_HOME"]
    env["HOME"] = str(dotfiles)
    check(1, state="FAIL", history="SKIPPED")
    run(binary, "pause", code=2)
    env = saved
    env["XDG_STATE_HOME"] = state_home
    cwd = project

    # Overrides that make saved-project commands refuse, even when empty.
    assert "environment" not in check()
    for name, value in (("GIT_DIR", str(project / ".git")),
                        ("GIT_CONFIG_COUNT", "0"), ("GIT_CONFIG", ""),
                        ("GIT_CONFIG_KEY_0", "private-marker.key")):
        env[name] = value
        details = check(1, environment="WARNING")
        assert "GIT_DIR" in details["environment"] and "GIT_CONFIG_*" in details["environment"]
        run(binary, "sweep", code=2)
        env.pop(name)

    run("git", "remote", "add", "private-marker-alternate", remote)
    run("git", "config", "filter.private-marker.clean", "touch SHOULD_NOT_RUN")
    unused = "clean/process filters configured, but no file here uses them"
    assert check(order=full, filters="PASS", remotes="PASS")["filters"] == unused
    (project / ".git" / "info" / "attributes").write_text("* filter=private-marker\n")
    check(1, filters="WARNING", remotes="PASS")
    plain = run(binary, "doctor", code=1)
    assert b"private-marker" not in plain.stdout and not plain.stderr
    db = state / "sessions.v1"
    place = "$XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default"
    db.chmod(0o644)
    assert check(1, history="FAIL")["history"] == (
        f"check sessions.v1 is a regular file you own, mode 0600, one link. It is in {place}")
    db.chmod(0o600)
    db.write_bytes(b"private-marker-invalid")
    assert check(1, history="FAIL")["history"] == (
        f"damaged or incompatible. Back up sessions.v1 in {place}. "
        "Then use j forget --all to start over")
    assert os.fsencode(root) not in run(binary, "doctor", code=1).stdout
    state.chmod(0o755)
    check(1, state="FAIL", history="SKIPPED")
    state.chmod(0o700)
    # Say which of the three situations this is, with digits from the reply only.
    def git_detail(expected):
        assert check(1, git="FAIL")["git"] == expected
        plain = run(binary, "doctor", code=1).stdout.decode()
        assert f"FAIL     git              {expected}\n" in plain, plain
        assert "private-marker" not in plain

    none = "no Git found on PATH, install Git 2.45 or newer"
    general = "install Git 2.45 or newer on PATH"
    old = "found Git {}, Git 2.45 or newer must come first on PATH"
    path, env["PATH"] = env["PATH"], str(root)
    git_detail(none)
    helper = root / "git"

    def stand_in(body):
        helper.write_text("#!/bin/sh\n" + body + "\n")
        helper.chmod(0o700)

    stand_in("echo 'git version 2.44.1'")
    git_detail(old.format("2.44.1"))
    # An older Git rejects the options of every other call, but not a plain version.
    rejects = '[ "$*" = version ] || exit 129\n'
    stand_in(rejects + "echo 'git version 2.39.5 (private-marker)'")
    git_detail(old.format("2.39.5"))
    # A supported number does not explain the refusal, nor does an unreadable one.
    for reply in ("echo 'git version 2.45.1'", "echo private-marker", "exit 1",
                  "printf 'git version 2.39.5'"):
        stand_in(rejects + reply)
        git_detail(general)
    # Only exit 129 and 127 say anything about which Git this is.
    broken = "Git cannot start, run git version and check your Git configuration"
    for body in ("exit 1", "exit 69", "echo private-marker >&2; exit 128"):
        stand_in(body)
        git_detail(broken)
    # The installed Git also reads the user configuration to print its version.
    config = root / "private-marker.config"
    config.write_text("[broken\n")
    env["PATH"], env["GIT_CONFIG_GLOBAL"] = path, str(config)
    git_detail(broken)
    home_config = root / ".gitconfig"
    home_config.write_text("[broken\n")
    del env["GIT_CONFIG_GLOBAL"]
    git_detail(broken)
    print("ok doctor offline diagnostics, privacy and unsafe state")
