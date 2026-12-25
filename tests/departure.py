"""Departure checks with isolated Git configuration and a disposable remote."""
import errno
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unicodedata

from fixture_files import contents, empty_template, same_advice

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def git(*args):
    # Fixture writers must finish before the byte-for-byte comparison starts.
    # Limit this setting to setup commands so the binary sees normal Git defaults.
    done = sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=repo,
                  check=True, capture_output=True, timeout=15)
    if "--bare" in args:  # A push starts maintenance in the server too.
        sp.run(["git", "--git-dir", args[-1], "config", "receive.autogc", "false"],
               env=env, cwd=repo, check=True, capture_output=True, timeout=15)
    return done.stdout


def files():
    return contents(root)


def check(code, cwd=None, locked=None, mode=0, **expected):
    before = files()
    if locked:
        locked.chmod(mode)
    try:
        proc = sp.run([binary, "departure", "--json"], env=env, cwd=cwd or repo,
                      capture_output=True, timeout=15)
        plain = sp.run([binary, "departure"], env=env, cwd=cwd or repo,
                       capture_output=True, timeout=15)
    finally:
        if locked:
            locked.chmod(0o700)
    after = files()
    if after != before:
        # Distinguish metadata churn from worktree writes without logging paths or bytes.
        changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
        metadata = sum(p.split("/")[:2] == ["repo", ".git"] for p in changed)
        raise AssertionError(f"changed files in Git metadata {metadata}, elsewhere {len(changed) - metadata}")
    assert b"private-marker" not in proc.stdout and not proc.stderr
    report = json.loads(proc.stdout)
    assert proc.returncode == plain.returncode == report["exit_code"] == code, report
    same_advice(plain.stdout.decode(), report["checks"])
    checks = {c["id"]: c["status"] for c in report["checks"]}
    assert checks["live_remote"] == "SKIPPED"
    for key, state in expected.items():
        assert checks.get(key) == state, report
    print("departure", expected)
    return {c["id"]: c["detail"] for c in report["checks"]}


def stop(*args, cwd=None):
    """Run a Git command expected to leave its operation unfinished."""
    proc = sp.run(["git", "-c", "maintenance.auto=false", *args], env=env, cwd=cwd or repo,
                  stdin=sp.DEVNULL, capture_output=True, timeout=15)
    assert proc.returncode, args


def side_commit(cwd, parent="HEAD"):
    # A tree-identical commit without a branch keeps every other check clean.
    return sp.run(["git", "commit-tree", "HEAD^{tree}", "-p", parent, "-m", "private-marker"],
                  env=env, cwd=cwd, check=True, capture_output=True, timeout=15).stdout.decode().strip()


def operations():
    """Unfinished work with an index and worktree that both match HEAD."""
    side = side_commit(repo)
    merge = ("merge", "--autostash", "--no-commit", "--no-ff", "-s", "ours", side)
    assert check(0, operation="PASS")["operation"] == "none"
    trace = root / "events"
    sp.run([binary, "departure"], env={**env, "GIT_TRACE2_EVENT": str(trace)}, cwd=repo,
           check=True, capture_output=True, timeout=15)
    # Only the stash lookup asks about a ref while no operation state exists.
    names = [event["name"] for event in map(json.loads, trace.read_text().splitlines())
             if event["event"] == "cmd_name"]
    assert names.count("show-ref") == 1, names
    marker.write_text("draft\n")
    git(*merge)
    assert marker.read_text() == "base\n"
    detail = check(1, operation="WARNING", modified="PASS", stash="PASS")["operation"]
    assert detail == "unfinished merge, edits held in autostash"
    git("merge", "--abort")
    assert marker.read_text() == "draft\n"
    git("restore", "private-marker")

    stop("cherry-pick", side, side_commit(repo, side))
    assert "unfinished cherry-pick," in check(1, operation="WARNING", staged="PASS")["operation"]
    git("reset")
    # The queued pick remains after CHERRY_PICK_HEAD is gone.
    assert "cherry-pick or revert," in check(1, operation="WARNING")["operation"]
    git("cherry-pick", "--quit")
    git("revert", "--no-commit", side)
    assert "unfinished revert," in check(1, operation="WARNING", staged="PASS")["operation"]
    git("revert", "--quit")

    patch = root / "patch"
    patch.write_text("From: Fixture <test@example.invalid>\nSubject: patch\n\n---\n"
                     "--- a/private-marker\n+++ b/private-marker\n"
                     "@@ -1 +1 @@\n-absent\n+changed\n")
    stop("am", patch)
    assert "unfinished am," in check(1, operation="WARNING", modified="PASS")["operation"]
    git("am", "--abort")

    marker.write_text("draft\n")
    stop("rebase", "--autostash", "--root", "--exec", "false")
    detail = check(2, operation="WARNING", current_branch="UNKNOWN", stash="PASS")["operation"]
    assert detail == "unfinished rebase, edits held in autostash"
    git("rebase", "--abort")
    assert marker.read_text() == "draft\n"
    git("restore", "private-marker")

    # The apply backend keeps the same state in another directory.
    git("switch", "--detach")
    marker.write_text("other\n")
    git("commit", "-am", "other")
    other = side_commit(repo)
    git("switch", "--detach", "main")
    marker.write_text("local\n")
    git("commit", "-am", "local")
    marker.write_text("draft\n")
    stop("rebase", "--apply", "--autostash", other)
    assert (repo / ".git/rebase-apply").is_dir()
    detail = check(2, operation="WARNING", stash="PASS")["operation"]
    assert detail == "unfinished rebase, edits held in autostash"
    git("rebase", "--abort")
    git("restore", "private-marker")
    git("switch", "main")

    # Present but unreadable state is incomplete evidence, not a clean result.
    for name in ("CHERRY_PICK_HEAD", "rebase-apply"):
        damaged = repo / ".git" / name
        damaged.touch()
        check(2, operation="UNKNOWN")
        damaged.unlink()

    # Each linked worktree owns its operation state.
    linked = root / "linked"
    git("worktree", "add", "--detach", linked)
    (linked / "private-marker").write_text("draft\n")
    git("-C", linked, *merge)
    (linked / "nested").mkdir()
    for cwd in (linked, linked / "nested"):
        detail = check(2, cwd=cwd, operation="WARNING", modified="PASS")["operation"]
        assert detail == "unfinished merge, edits held in autostash"
    check(1, operation="PASS", worktrees="WARNING")
    git("-C", linked, "merge", "--abort")
    git(*merge)
    check(2, cwd=linked, operation="PASS")
    check(1, operation="WARNING")
    git("merge", "--abort")
    git("worktree", "remove", "--force", linked)

    # Reftable keeps these refs out of the Git directory.
    tables = root / "tables"
    git("init", "--ref-format=reftable", "-b", "main", tables)
    (tables / "private-marker").write_text("base\n")
    git("-C", tables, "add", ".")
    git("-C", tables, "commit", "-m", "base")
    check(2, cwd=tables, operation="PASS", stash="PASS")
    side = side_commit(tables)
    stop("cherry-pick", side, cwd=tables)
    assert not (tables / ".git/CHERRY_PICK_HEAD").exists()
    assert "unfinished cherry-pick," in check(2, cwd=tables, operation="WARNING")["operation"]
    check(0, operation="PASS", stash="PASS")


with tempfile.TemporaryDirectory(prefix="jarvis-departure-") as home:
    root = Path(home).resolve()
    repo = root / "repo"
    repo.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_CEILING_DIRECTORIES=str(root.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    env["GIT_TEMPLATE_DIR"] = empty_template(root)
    check(2, repository="UNKNOWN")
    git("init", "-b", "main")
    check(2, current_branch="UNKNOWN")
    marker = repo / "private-marker"
    marker.write_text("base\n")
    tracked = repo / "private-marker-tracked"
    tracked.mkdir()
    (tracked / "file").write_text("base\n")
    git("add", ".")
    git("commit", "-m", "base")
    check(2, current_branch="UNKNOWN")
    git("clone", "--bare", ".", root / "remote.git")
    git("remote", "add", "origin", root / "remote.git")
    git("fetch", "origin")
    git("branch", "--set-upstream-to=origin/main")
    (root / "remote.git").rename(root / "disconnected.git")
    check(0, current_branch="PASS", other_branches="PASS", stash="PASS", worktrees="PASS")
    plain = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True, timeout=15)
    assert plain.returncode == 0 and b"cached refs may be stale" in plain.stdout

    def check_tags(code, state, total, outside, other):
        check(code, current_branch="PASS", other_branches="PASS", tags=state)
        text = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True, timeout=15)
        assert text.returncode == code and b"private-marker" not in text.stdout
        assert (f"{total} total, {outside} outside cached remote branches, "
                f"{other} without a commit").encode() in text.stdout, text.stdout
        assert (b"Cannot tell if a tag was pushed" in text.stdout) == bool(total)

    check_tags(0, "PASS", 0, 0, 0)
    git("tag", "private-marker-cached")
    git("tag", "-a", "-m", "private-marker", "private-marker-cached-annotated")
    check_tags(0, "PASS", 2, 0, 0)
    git("commit", "--allow-empty", "-m", "tagged only")
    git("tag", "private-marker-light")
    git("reset", "--hard", "HEAD~")
    check_tags(1, "WARNING", 3, 1, 0)
    git("tag", "-a", "-m", "private-marker", "private-marker-annotated", "private-marker-light")
    git("tag", "-a", "-m", "private-marker", "private-marker-nested", "private-marker-annotated")
    check_tags(1, "WARNING", 5, 3, 0)
    # Any cached remote branch counts, not only an upstream.
    git("update-ref", "refs/remotes/origin/side", "private-marker-light")
    check_tags(0, "PASS", 5, 0, 0)
    git("update-ref", "-d", "refs/remotes/origin/side")
    git("tag", "-d", "private-marker-light", "private-marker-annotated", "private-marker-nested")
    git("tag", "private-marker-blob", "HEAD:private-marker")
    git("tag", "-a", "-m", "private-marker", "private-marker-tree", "HEAD^{tree}")
    # Neither can be compared with a branch, but nothing is wrong with them.
    check_tags(1, "WARNING", 4, 0, 2)
    git("tag", "-d", "private-marker-blob", "private-marker-tree")
    # More commits behind one tag than fit in a bounded reply.
    sp.run(["git", "fast-import", "--quiet"], env=env, cwd=repo, check=True, timeout=30,
           input=b"".join(b"commit refs/tags/private-marker-long\ncommitter F <f@example.invalid> "
                          b"%d +0000\ndata 1\nx\n" % (1700000000 + i) for i in range(26000)))
    check_tags(1, "WARNING", 3, 1, 0)
    git("tag", "-d", "private-marker-long")
    # Git omits a tag it cannot read, with or without a warning.
    git("tag", "private-marker/one")
    folder = repo / ".git/refs/tags/private-marker"
    if os.geteuid():
        folder.chmod(0)
        try:
            check(2, tags="UNKNOWN", other_branches="PASS")
        finally:
            folder.chmod(0o700)
    (folder / "one").rename(folder / "o..e")
    check(2, tags="UNKNOWN", other_branches="PASS")
    (folder / "o..e").unlink()
    folder.rmdir()
    # A pruned default branch leaves a dangling symbolic ref. It holds no evidence.
    git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/gone")
    check_tags(0, "PASS", 2, 0, 0)
    git("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    broken = repo / ".git" / "refs" / "tags" / "private-marker-broken"
    for content in ("malformed\n", "1" * 40 + "\n"):
        broken.write_text(content)
        check(2, tags="UNKNOWN")
    broken.unlink()
    git("tag", "-d", "private-marker-cached", "private-marker-cached-annotated")
    usage = sp.run([binary, "departure", "--push"], env=env, cwd=repo,
                   capture_output=True, timeout=15)
    assert usage.returncode == 64 and not usage.stdout

    # Git exits 0 after skipping a directory it cannot read. Root reads them all.
    if os.geteuid():
        hidden = repo / "private-marker-hidden"
        hidden.mkdir()
        (hidden / "work").touch()
        check(1, untracked="WARNING")
        check(2, locked=hidden, untracked="UNKNOWN", conflicts="PASS")
        (hidden / "work").unlink()
        hidden.rmdir()
        (tracked / "file").write_text("draft\n")
        check(1, modified="WARNING", untracked="PASS")
        # Listing without search permission leaves only a "path: error" line.
        for mode in (0, 0o400):
            check(2, locked=tracked, mode=mode, modified="UNKNOWN")
        git("checkout", "--", ".")

    # These diagnostics do not mean that Git missed anything.
    (repo / ".gitattributes").write_text("!private-marker text\n* eol=crlf bad=%\n%x y\n")
    (repo / ".gitignore").symlink_to("private-marker")
    git("config", "core.safecrlf", "warn")
    env["GIT_TRACE"] = "1"
    noisy = sp.run(["git", "status", "--porcelain"], env=env, cwd=repo,
                   capture_output=True, check=True, timeout=15).stderr
    assert b"Negative patterns" in noisy and os.strerror(errno.ELOOP).encode() in noisy and b"trace:" in noisy
    marker.write_text("BASE\n")
    check(1, modified="WARNING", untracked="WARNING")
    del env["GIT_TRACE"]
    git("config", "--unset", "core.safecrlf")
    (repo / ".gitattributes").unlink()
    (repo / ".gitignore").unlink()
    git("checkout", "--", ".")

    # Neither do these warnings about settings, ambiguous names and tracing.
    def warned(text, undo=(), **extra):
        previous = dict(env)
        env.update(extra)
        err = sp.run(["git", "status", "--porcelain"], env=dict(env, LC_ALL="C"), cwd=repo,
                     capture_output=True, check=True, timeout=15).stderr
        assert text in err, text
        check(1, staged="PASS", modified="WARNING", untracked="PASS")
        env.clear()
        env.update(previous)
        if undo:
            git(*undo)

    marker.write_text("draft\n")
    for key, value, text in (
            ("core.fsyncObjectFiles", "true", b"is deprecated"),
            ("core.fsync", "future", b"core.fsync component"),
            ("core.fsyncMethod", "future", b"core.fsyncMethod value"),
            ("diff.submodule", "future", b"diff.submodule"),
            ("diff.dirstat", "future", b"diff.dirstat")):
        git("config", key, value)
        warned(text, ("config", "--unset", key))
    git("update-ref", "refs/tags/HEAD", "HEAD")  # Recent Git refuses git tag HEAD.
    warned(b"is ambiguous", ("update-ref", "-d", "refs/tags/HEAD"))
    warned(b"for tracing", GIT_TRACE=str(repo / "missing/trace"))
    warned(b"unknown trace value", GIT_TRACE="future")
    # Git 2.45 can ignore a relative entry silently.
    trusted = root / "trusted"
    trusted.write_text("[safe]\n\tdirectory = relative\n\tdirectory = *\n")
    warned(b"", GIT_CONFIG_GLOBAL=str(trusted), GIT_TEST_ASSUME_DIFFERENT_OWNER="1")
    git("config", "core.sparseCheckout", "true")
    git("config", "core.sparseCheckoutCone", "true")
    sparse = repo / ".git/info/sparse-checkout"
    for patterns, text in (("!private-marker-tracked/file\n", b"unrecognized pattern"),
                           ("!/private-marker-tracked/\n", b"unrecognized negative pattern"),
                           ("!/*/\n/a/\n!/a/*/\n/a/\n", b"is repeated")):
        git("checkout", "--", "private-marker")
        sparse.write_text("/*\n" + patterns)
        git("read-tree", "-mu", "HEAD")
        # Git reads the patterns only to compare contents, so keep the size.
        marker.write_text("BASE\n")
        warned(text)
    sparse.write_text("/*\n")
    git("read-tree", "-mu", "HEAD")
    git("config", "--unset", "core.sparseCheckout")
    git("config", "--unset", "core.sparseCheckoutCone")
    git("checkout", "--", ".")

    # Git follows links in .git/info, so a loop there hides attributes.
    attributes = repo / ".git/info/attributes"
    attributes.symlink_to("attributes")
    check(2, modified="UNKNOWN")
    attributes.unlink()

    # An invented parent must not make an unpushed commit look published.
    git("commit", "--allow-empty", "-m", "unpushed")
    ahead = check(1, current_branch="WARNING")["current_branch"]
    assert ahead == "ahead of cached upstream"
    grafts = repo / ".git/info/grafts"
    commits = sp.run(["git", "rev-parse", "origin/main", "HEAD"], env=env, cwd=repo,
                     capture_output=True, check=True, timeout=15).stdout.split()
    # Swap both commits. A loop would leave the result to their dates.
    grafts.write_bytes(b" ".join(commits) + b"\n" + commits[1] + b"\n")
    assert check(1, current_branch="WARNING")["current_branch"] == ahead
    env["GIT_GRAFT_FILE"] = str(grafts)
    assert check(1, current_branch="WARNING")["current_branch"] == ahead
    del env["GIT_GRAFT_FILE"]
    grafts.unlink()
    git("reset", "--hard", "origin/main")

    operations()

    # Git exits 0 after omitting evidence it cannot read. Never call that clean.
    heads = repo / ".git/refs/heads"
    (heads / "leftover.lock").touch()
    check(0, other_branches="PASS")
    (heads / "leftover.lock").unlink()
    git("branch", "private-marker/one", "--track", "origin/main")
    loose = heads / "private-marker/one"
    tip = loose.read_bytes()
    check(0, other_branches="PASS")
    for damaged in (b"", b"0" * 40 + b"\n", b"ref: refs/heads/private-marker/none\n"):
        loose.write_bytes(damaged)
        check(2, current_branch="PASS", other_branches="UNKNOWN", worktrees="PASS")
    loose.write_bytes(tip)
    if os.geteuid():
        loose.parent.chmod(0)
        try:
            check(2, current_branch="PASS", other_branches="UNKNOWN", worktrees="PASS")
        finally:
            loose.parent.chmod(0o700)
    # A linked branch file is one entry. A linked directory is never followed,
    # as nested links could expand without end.
    link = heads / "private-marker/link"
    link.symlink_to("one")
    git("branch", "--set-upstream-to=origin/main", "private-marker/link")
    check(0, other_branches="PASS")
    link.unlink()
    link.symlink_to(root / "outside")
    (root / "outside").mkdir()
    check(2, other_branches="UNKNOWN")
    chain = [root / "outside", *(root / f"outside-{i}" for i in range(79))]
    for i, (source, target) in enumerate(zip(chain, chain[1:])):
        target.mkdir()
        # Git stops at the kernel link limit before the expanding part.
        for name in ("a",) if i < 42 else ("a", "b"):
            (source / name).symlink_to(target)
    check(2, other_branches="UNKNOWN")
    link.unlink()
    git("config", "--remove-section", "branch.private-marker/link")
    # Empty directories are harmless up to the depth limit.
    deep = heads.joinpath(*["d"] * 64)
    deep.mkdir(parents=True)
    check(0, other_branches="PASS")
    (deep / "d").mkdir()
    check(2, other_branches="UNKNOWN")
    (heads / "d").rename(root / "deep")
    # Git on macOS lists the composed spelling of a decomposed file name.
    # Elsewhere both sides use the stored bytes and this is a plain match.
    decomposed = unicodedata.normalize("NFD", "private-marker-\u00e9/\u00e9t\u00e9")
    git("branch", decomposed, "--track", "origin/main")
    stored = heads / decomposed
    composed = heads / unicodedata.normalize("NFC", decomposed)
    if sys.platform == "darwin":
        # Git may have stored the composed form. Recreate both levels decomposed.
        composed.unlink()
        composed.parent.rmdir()
        stored.parent.mkdir()
        stored.write_bytes(tip)
    check(0, other_branches="PASS")
    stored.write_bytes(b"")
    check(2, other_branches="UNKNOWN")
    stored.write_bytes(tip)
    git("branch", "-D", decomposed)
    # A broken loose ref hides the packed one. Healthy packed refs need no file.
    git("pack-refs", "--all")
    assert not loose.exists()
    check(0, other_branches="PASS")
    loose.parent.mkdir(exist_ok=True)
    loose.touch()
    check(2, other_branches="UNKNOWN")
    loose.unlink()
    # A packed branch has no file, but Git warns when it skips its broken name.
    packed = repo / ".git/packed-refs"
    healthy = packed.read_bytes()
    packed.write_bytes(healthy.replace(b"private-marker/one", b"private-marker/o..e"))
    check(2, other_branches="UNKNOWN")
    packed.write_bytes(healthy)
    git("branch", "-D", "private-marker/one")
    nested = repo / "nested"
    nested.mkdir()
    for name in ("private-marker-a", "private-marker-b"):
        git("worktree", "add", "--detach", root / name)
    entry = repo / ".git/worktrees/private-marker-a/gitdir"
    target = entry.read_bytes()
    entry.write_bytes(b"")
    check(2, other_branches="PASS", worktrees="UNKNOWN")
    git("worktree", "remove", root / "private-marker-b")
    for cwd in (repo, nested, root / "private-marker-a"):
        check(2, cwd=cwd, worktrees="UNKNOWN")
    entry.unlink()
    check(2, worktrees="UNKNOWN")
    entry.write_bytes(target)
    check(1, worktrees="WARNING")
    git("worktree", "remove", root / "private-marker-a")
    nested.rmdir()
    check(0, other_branches="PASS", worktrees="PASS")
    # Reftable stores no branch files. Its placeholder is not a damaged ref.
    tables = root / "reftable"
    git("clone", "--ref-format=reftable", root / "disconnected.git", tables)
    check(0, cwd=tables, current_branch="PASS", other_branches="PASS", worktrees="PASS")
    git("config", "filter.example.clean", "touch SHOULD_NOT_RUN")
    check(0, modified="PASS")
    selected = repo / ".git/info/attributes"
    selected.write_text("* filter=example\n")
    detail = check(2, modified="UNKNOWN")
    for key in ("staged", "modified", "untracked"):
        assert detail[key] == "Git filters block the scan, run git status if you trust the filter"
    selected.unlink()
    git("config", "--unset", "filter.example.clean")
    # A failing status is not a filter problem.
    index = repo / ".git/index"
    saved_index = index.read_bytes()
    index.write_bytes(b"private-marker")
    detail = check(2, modified="UNKNOWN")
    for key in ("staged", "modified", "untracked"):
        assert detail[key] == "Git scan failed, check git status"
    index.write_bytes(saved_index)
    git("switch", "--detach")
    check(2, current_branch="UNKNOWN")
    git("switch", "main")
    marker.write_text("draft\n")
    check(1, modified="WARNING")
    git("add", "private-marker")
    check(1, staged="WARNING")
    marker.write_text("revised draft\n")
    check(1, staged="WARNING", modified="WARNING")
    git("stash", "push", "-m", "private-marker")
    check(1, stash="WARNING")
    # A present but unreadable stash is recoverable work, not an empty list.
    ref = repo / ".git/refs/stash"
    valid = ref.read_bytes()
    for damaged in (b"", b"malformed\n", b"1" * 40 + b"\n"):
        ref.write_bytes(damaged)
        check(2, stash="UNKNOWN", modified="PASS")
    ref.write_bytes(valid)
    check(1, stash="WARNING")
    git("stash", "drop")
    check(0, stash="PASS")
    git("worktree", "add", "--detach", root / "linked")
    check(1, worktrees="WARNING")
    git("worktree", "remove", root / "linked")

    def detail(cwd=None):
        proc = sp.run([binary, "departure", "--json"], env=env, cwd=cwd or repo,
                      check=False, capture_output=True, timeout=15)
        report = json.loads(proc.stdout)
        found = next(c for c in report["checks"] if c["id"] == "worktrees")
        assert proc.returncode == report["exit_code"] and found["status"] == "WARNING", report
        return found["detail"]

    inspect = "inspect other worktrees with git worktree list"
    stale = "other entries look stale, check git worktree list before git worktree prune"
    gone, away = root / "gone", root / "away"
    git("worktree", "add", "--detach", gone)
    gone.rename(away)  # Like an unmounted disk: the checkout still exists.
    assert detail() == stale
    assert b"gone" in sp.run(["git", "worktree", "list"], env=env, cwd=repo, check=True,
                             capture_output=True, timeout=15).stdout  # Never pruned.
    # A moved checkout is itself prunable while the main one still needs a look.
    assert detail(cwd=away) == inspect
    git("worktree", "add", "--detach", root / "linked")
    assert detail() == inspect
    git("worktree", "remove", root / "linked")
    away.rename(gone)
    git("worktree", "lock", gone)
    gone.rename(away)
    assert detail() == inspect  # Git never marks a locked entry prunable.
    away.rename(gone)
    git("worktree", "unlock", gone)
    git("worktree", "remove", gone)
    # Git for Windows records C:/..., which this Git cannot find. Git 2.48 and
    # later list it below the entry's folder, so record that form too.
    windows = "a worktree may belong to Windows Git, it must be checked there"
    foreign = root / "private-marker-windows"
    git("worktree", "add", "--detach", foreign)
    record = repo / ".git/worktrees/private-marker-windows/gitdir"
    original = record.read_bytes()
    for value in ("C:/Users/private-marker/linked/.git",
                  f"{record.parent}/d:/private-marker/linked/.git"):
        record.write_text(value + "\n")
        assert detail() == windows  # Alone.
        plain = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True,
                       timeout=15)
        assert plain.returncode == 1 and windows.encode() in plain.stdout, plain
        assert b"prune" not in plain.stdout and b"Users" not in plain.stdout
        assert b"/linked" not in plain.stdout
        git("worktree", "add", "--detach", gone)
        gone.rename(away)
        assert detail() == windows  # Beside an ordinary stale entry.
        away.rename(gone)
        git("worktree", "remove", gone)
    record.write_bytes(original)
    git("worktree", "remove", foreign)
    git("switch", "-c", "private-marker", "--no-track")
    check(0, current_branch="PASS")
    marker.write_text("side\n")
    git("commit", "-am", "side")
    git("switch", "main")
    check(2, other_branches="UNKNOWN")
    git("branch", "--set-upstream-to=origin/main", "private-marker")
    check(1, current_branch="PASS", other_branches="WARNING")
    marker.write_text("main\n")
    git("commit", "-am", "main")
    check(1, current_branch="WARNING")
    git("update-ref", "refs/remotes/origin/main", "private-marker")
    check(1, current_branch="WARNING", other_branches="PASS")
    conflict = sp.run(["git", "-c", "maintenance.auto=false", "merge", "private-marker"],
                      env=env, cwd=repo, capture_output=True, timeout=15)
    assert conflict.returncode == 1
    nested = repo / "nested"
    nested.mkdir()
    (nested / "new").touch()
    check(1, cwd=nested, conflicts="FAIL", untracked="WARNING")

    # Dotfile setups keep the repository in a subdirectory of its worktree.
    # The conflict must come from the same index as the other checks.
    outer = root / "around"
    shutil.copytree(repo, outer / "inner")
    git("-C", outer / "inner", "config", "core.worktree", "../..")
    check(1, cwd=outer / "inner", conflicts="FAIL", untracked="WARNING")
    # Once the parent has its own repository, only GIT_DIR selects the other one.
    git("init", "-b", "main", outer)
    checks = check(2, cwd=outer / "inner", repository="UNKNOWN")
    assert set(checks) == {"live_remote", "scope", "repository"}, checks
    env["GIT_DIR"] = str(outer / "inner" / ".git")
    check(1, cwd=outer, conflicts="FAIL", untracked="WARNING")
    del env["GIT_DIR"]
    git("merge", "--abort")

    # A copied checkout can keep an absolute core.worktree naming the original.
    git("switch", "private-marker")
    (nested / "new").unlink()
    check(1, current_branch="PASS", modified="PASS", untracked="PASS")
    copy = root / "copy"
    shutil.copytree(repo, copy)
    git("-C", copy, "config", "core.worktree", repo)
    (copy / "private-marker").write_text("unsaved\n")
    (copy / "nested" / "new").touch()
    for cwd in (copy, copy / "nested"):
        checks = check(2, cwd=cwd, repository="UNKNOWN")
        assert set(checks) == {"live_remote", "scope", "repository"}, checks
    git("-C", copy, "config", "core.worktree", copy)
    check(1, cwd=copy / "nested", modified="WARNING", untracked="WARNING")

    # The original can contain the copy and ignore it, hiding both edits.
    shutil.copytree(copy, repo / "backup")
    git("-C", repo / "backup", "config", "core.worktree", repo)
    exclude = repo / ".git" / "info" / "exclude"
    rules = exclude.read_text()
    exclude.write_text(rules + "/backup/\n")
    shutil.copy(exclude, repo / "backup" / ".git" / "info" / "exclude")
    check(1, current_branch="PASS", modified="PASS", untracked="PASS")
    for cwd in (repo / "backup", repo / "backup" / "nested"):
        check(2, cwd=cwd, repository="UNKNOWN")
    git("-C", repo / "backup", "config", "--unset", "core.worktree")
    check(1, cwd=repo / "backup", modified="WARNING", untracked="WARNING")

    # Explicit Git variables follow the same rule as core.worktree.
    env.update(GIT_DIR=str(repo / ".git"), GIT_WORK_TREE=str(repo))
    check(2, cwd=copy, repository="UNKNOWN")
    check(1, cwd=nested, current_branch="PASS", modified="PASS")
    del env["GIT_DIR"], env["GIT_WORK_TREE"]

    # A submodule sets core.worktree itself. Linked worktrees use a .git file.
    git("-c", "protocol.file.allow=always", "submodule", "add", root / "disconnected.git", "module")
    module = repo / "module"
    assert git("-C", module, "config", "core.worktree")
    (module / "sub").mkdir()
    check(0, cwd=module, current_branch="PASS", untracked="PASS")
    check(0, cwd=module / "sub", current_branch="PASS", untracked="PASS")
    linked = root / "linked"
    git("worktree", "add", linked, "main")
    (linked / "sub").mkdir()
    (linked / "sub" / "new").touch()
    check(1, cwd=linked / "sub", untracked="WARNING", worktrees="WARNING", modified="PASS")

    # Index flags hide edits from a plain git status.
    git("clone", root / "disconnected.git", root / "flags")
    repo = root / "flags"
    marker, nested = repo / "private-marker", repo / "nested"
    nested.mkdir()
    git("update-index", "--assume-unchanged", "private-marker")
    detail = check(2, modified="UNKNOWN")
    assert detail["modified"] == "index flags may hide edits, check git ls-files -v :/"
    marker.write_text("draft\n")
    check(2, cwd=nested, staged="UNKNOWN", modified="UNKNOWN", untracked="UNKNOWN")
    git("update-index", "--no-assume-unchanged", "private-marker")
    git("restore", "private-marker")
    git("update-index", "--skip-worktree", "private-marker")
    check(0, modified="PASS")
    marker.write_text("draft\n")
    check(1, modified="WARNING")
    marker.unlink()
    check(2, modified="UNKNOWN")
    git("update-index", "--no-skip-worktree", "private-marker")
    git("restore", "private-marker")
    # A sparse checkout leaves files absent on purpose.
    (repo / "outside").mkdir()
    (repo / "outside/file").write_text("base\n")
    git("add", "outside")
    git("commit", "-m", "outside")
    git("push")
    git("sparse-checkout", "set", "--cone", "nested")
    assert not (repo / "outside/file").exists()
    check(0, modified="PASS")
    (repo / "outside").mkdir()
    (repo / "outside/file").write_text("draft\n")
    check(1, modified="WARNING")
    # Expanding a sparse index would write a tree object for the staged file.
    (repo / "outside/file").unlink()
    (repo / "outside").rmdir()
    git("sparse-checkout", "set", "--cone", "--sparse-index", "nested")
    assert b"outside/\n" in git("ls-files", "--sparse")
    (repo / "nested/new").touch()
    git("add", "nested/new")
    check(1, staged="WARNING", modified="PASS", conflicts="PASS")

    # Submodule pointers count. Edits inside a submodule stay out of scope.
    git("clone", root / "disconnected.git", root / "parent")
    repo = root / "parent"
    git("init", "module")
    git("-C", "module", "commit", "--allow-empty", "-m", "base")
    git("-C", "module", "remote", "add", "origin", "https://example.invalid/module")
    git("-C", "module", "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / ".gitmodules").write_text('[submodule "module"]\n\tpath = module\n\turl = https://example.invalid/module\n')
    git("add", ".gitmodules", "module")
    check(1, staged="WARNING", modified="PASS")
    git("commit", "-m", "module")
    git("push")
    (repo / "module/draft").touch()
    check(0, staged="PASS", modified="PASS", untracked="PASS")
    git("-C", "module", "commit", "--allow-empty", "-m", "advance")
    check(1, staged="PASS", modified="WARNING")
    git("add", "module")
    check(1, staged="WARNING", modified="PASS")

    # The printed command shows a rewind even when Git is told to ignore submodules.
    for setting in ((".gitmodules", "submodule.module.ignore"), (".git/config", "diff.ignoreSubmodules")):
        git("config", "-f", *setting, "all")
        git("commit", "--allow-empty", "-am", "advance")
        git("-C", "module", "checkout", "HEAD~")
        check(1, modified="WARNING")
        text = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True, timeout=15).stdout
        command = shlex.split(re.search(rb"Run (git diff .+?) before a commit", text)[1].decode())
        assert b"(rewind)" in git(*command[1:]), (setting, command)
        git("-C", "module", "checkout", "-")
        git("config", "-f", setting[0], "--unset", setting[1])

    # After git add, an embedded repository is only a link in the outer index.
    # Its quoted name checks that raw paths are compared and never printed.
    repo = root / "outer"
    repo.mkdir()
    inner = 'private-marker "inner"'
    git("init", "-b", "main", repo / inner)
    git("-C", inner, "commit", "--allow-empty", "-m", "inner work")
    git("-C", inner, "remote", "add", "origin", "https://example.invalid/inner")
    git("-C", inner, "update-ref", "refs/remotes/origin/main", "HEAD")
    git("init", "-b", "main")
    (repo / "nested").mkdir()
    (repo / "nested" / "file").touch()
    git("add", "nested")
    git("commit", "-m", "base")
    git("init", "--bare", root / "outer.git")
    git("remote", "add", "origin", root / "outer.git")
    git("push", "-u", "origin", "main")
    check(1, untracked="WARNING")
    git("add", inner)
    check(1, embedded_repos="WARNING")
    check(1, cwd=repo / "nested", embedded_repos="WARNING")

    def publish():
        git("commit", "-m", "outer work")
        git("push")

    def declare(text):
        (repo / ".gitmodules").write_text(text)
        git("add", ".gitmodules")
        publish()

    publish()
    check(1, embedded_repos="WARNING", current_branch="PASS")
    trace = root / "trace"
    plain = sp.run([binary, "departure"], env=dict(env, GIT_TRACE2_EVENT=str(trace)),
                   cwd=repo, capture_output=True, timeout=15)
    assert plain.returncode == 1 and b"private-marker" not in plain.stdout
    assert b"embedded Git repository" in plain.stdout
    events = trace.read_text()
    assert '"event":"start"' in events and '"event":"child_start"' not in events

    # Only .gitmodules itself declares the submodule, and a clone needs a url.
    path = "\tpath = " + json.dumps(inner) + "\n"
    url = "\turl = https://example.invalid/inner\n"
    declared = '[submodule "lib"]\n' + path + url
    (root / "included").write_text(declared)
    declare('[submodule "other"]\n\tpath = other\n\tpath\n[submodule]\n' + path +
            f'[include]\n\tpath = {root / "included"}\n')
    check(1, embedded_repos="WARNING")
    # Git refuses each of these in a clone, so the files would still be missing.
    for unusable in (
            '[submodule "lib"]\n' + path,
            declared + "\turl =\n",
            declared + "\turl\n",
            declared + "\tpath = other\n",
            '[submodule "lib"]\n' + path + "\turl = -x\n",
            '[submodule "a/../lib"]\n' + path + url,
            declared + '[submodule "other"]\n' + path,
            declared + '[submodule "other"]\n\tpath\n'):
        declare(unusable)
        check(1, embedded_repos="WARNING", current_branch="PASS")
    # The last path counts, and Git ignores a value that looks like an option.
    declare('[submodule "lib"]\n\tpath = other\n' + path +
            '[submodule "a..b"]\n\tpath = a\n[submodule "lib"]\n' + url + "\turl = -x\n")
    check(0, embedded_repos=None)
    declare(declared)
    check(0, embedded_repos=None)
    # A url can lead only to this machine. Git resolves a relative one from the remote.
    def lead(url):
        declare('[submodule "lib"]\n' + path + f"\turl = {url}\n")

    disk = str(root / "outer.git")
    web = "https://example.invalid/private-marker/outer.git"
    for url, on_disk, on_web, alone in (
            ("/srv/private-marker", "WARNING", "WARNING", "WARNING"),
            ("file:///srv/private-marker", "WARNING", "WARNING", "WARNING"),
            ("private-marker", "WARNING", "WARNING", "WARNING"),
            ("./private-marker", "WARNING", "WARNING", "WARNING"),
            ("../private-marker", "WARNING", None, "WARNING"),
            ("./../private-marker", "WARNING", None, "WARNING"),
            ("https://example.invalid/private-marker", None, None, None),
            ("git@example.invalid:private-marker/lib", None, None, None)):
        lead(url)
        check(1 if on_disk else 0, embedded_repos=None, local_submodules=on_disk)
        git("config", "remote.origin.url", web)
        check(1 if on_web else 0, local_submodules=on_web)
        # Settings of a remote without an address, as in a global configuration.
        git("config", "remote.unused.prune", "true")
        check(1 if on_web else 0, local_submodules=on_web)
        git("config", "--unset", "remote.origin.url")
        check(2, local_submodules=alone, upstream_remote="UNKNOWN")
        git("config", "--unset", "remote.unused.prune")
        git("config", "remote.origin.url", disk)
    # Remotes that give different answers settle nothing.
    lead("../private-marker")
    git("remote", "add", "web", web)
    check(2, local_submodules="UNKNOWN")
    lead("./private-marker")
    check(1, local_submodules="WARNING")
    git("remote", "remove", "web")
    lead("/srv/private-marker")
    plain = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True, timeout=15)
    assert plain.returncode == 1 and b"private-marker" not in plain.stdout
    assert b"local_submodules submodule url leads to a local path or inside this repository\n" \
           b"         Review the urls in .gitmodules\n" in plain.stdout
    declare(declared + "[broken\n")
    check(2, embedded_repos="UNKNOWN", local_submodules=None)
    # An ignored declaration stays on this machine.
    git("rm", "--cached", ".gitmodules")
    (repo / ".git" / "info" / "exclude").write_text(".gitmodules\n")
    (repo / ".gitmodules").write_text(declared)
    publish()
    check(1, embedded_repos="WARNING", untracked="PASS")

    # A path listing over the 1 MiB reply limit is still read completely.
    deep = repo / ("d" * 220) / ("e" * 220)
    deep.mkdir(parents=True)
    for i in range(1600):
        (deep / f"{i:0220}").touch()
    git("add", ".")
    publish()
    check(1, embedded_repos="WARNING")
    git("add", "--force", ".gitmodules")
    publish()
    check(0, embedded_repos=None)
    git("rm", "--cached", inner)
    (repo / inner).rename(root / "moved")
    publish()
    check(0, embedded_repos=None)

    # A sparse index can hide a link inside a collapsed directory. Finding it must
    # not expand the index, because Git would then write tree objects.
    (repo / "out").mkdir()
    (repo / "out/file").touch()
    git("add", "out")
    publish()
    head = sp.run(["git", "rev-parse", "HEAD"], env=env, cwd=repo, check=True,
                  capture_output=True, timeout=15).stdout.decode().strip()
    git("update-index", "--add", "--cacheinfo", f"160000,{head},out/link")
    git("commit", "-m", "link")
    git("push")
    git("reset", "--hard", "HEAD~")
    git("sparse-checkout", "set", "--cone", "--sparse-index", "nested")
    check(1, embedded_repos=None, current_branch="WARNING")
    git("merge", "--ff-only", "origin/main")
    (repo / "nested/new").touch()
    git("add", "nested/new")
    listing = sp.run(["git", "ls-files", "--sparse", "--stage"], env=env, cwd=repo,
                     check=True, capture_output=True, timeout=15).stdout
    assert b"040000" in listing and b"160000" not in listing
    objects = sorted((repo / ".git/objects").rglob("*"))
    check(1, embedded_repos="WARNING", staged="WARNING", conflicts="PASS")
    assert sorted((repo / ".git/objects").rglob("*")) == objects
    # Git expands the index to compare a file in a collapsed directory, and the
    # staged change then needs a new tree. Report that instead of writing it.
    outside = repo / "out/file"
    outside.parent.mkdir()
    outside.write_text("draft\n")
    for cwd in (repo, repo / "nested"):
        detail = check(2, cwd=cwd, embedded_repos="WARNING", conflicts="PASS", staged="UNKNOWN",
                       modified="UNKNOWN", untracked="UNKNOWN")
        assert detail["staged"] == "files outside the sparse checkout, run git status"
    assert sorted((repo / ".git/objects").rglob("*")) == objects
    # An index-writing command records that the file exists. Then all is counted.
    git("add", "nested/new")
    git("commit", "-m", "new")
    detail = check(1, staged="PASS", modified="WARNING", untracked="PASS")
    assert detail["modified"] == "1"
    # Without a staged change, expanding the collapsed index writes nothing.
    outside.unlink()
    outside.parent.rmdir()
    git("sparse-checkout", "reapply")
    outside.parent.mkdir()
    outside.write_text("draft\n")
    objects = sorted((repo / ".git/objects").rglob("*"))
    detail = check(1, staged="PASS", modified="WARNING", untracked="PASS")
    assert detail["modified"] == "1"
    assert sorted((repo / ".git/objects").rglob("*")) == objects

    # A bare hub has no checkout. Only linked worktrees can hold files.
    repo = root
    hub, first, second = root / "hub.git", root / "first", root / "second"
    git("clone", "--bare", root / "disconnected.git", hub)
    git("-C", hub, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    git("-C", hub, "fetch", "origin")
    git("-C", hub, "worktree", "add", first, "main")
    git("-C", first, "branch", "--set-upstream-to=origin/main")
    check(0, cwd=first, worktrees="PASS")
    git("-C", hub, "worktree", "add", "--detach", second)
    check(1, cwd=first, worktrees="WARNING")
    # The hub does not hide that the only other checkout is gone.
    second.rename(root / "gone")
    stale = check(1, cwd=first, worktrees="WARNING")["worktrees"]
    assert stale.startswith("other entries look stale"), stale
    (root / "gone").rename(second)
    # A checkout that Git does not list must not hide the one linked worktree.
    git("-C", hub, "worktree", "remove", second)
    # This moves core.bare to a file that Git 2.47 ignores in linked worktrees.
    git("-C", first, "sparse-checkout", "set", "src")
    assert "bare = true" in (hub / "config.worktree").read_text()
    check(0, cwd=first, worktrees="PASS")
    git("-C", hub, "worktree", "add", "--detach", second)
    check(1, cwd=first, worktrees="WARNING")
    second.rename(root / "gone")
    assert check(1, cwd=first, worktrees="WARNING")["worktrees"] == stale
    (root / "gone").rename(second)
    git("-C", hub, "worktree", "remove", second)
    git("-C", first, "sparse-checkout", "disable")
    check(0, cwd=first, worktrees="PASS")
    # A damaged setting proves nothing.
    kept = (hub / "config.worktree").read_bytes()
    (hub / "config.worktree").write_text("[core]\n\tbare = false\n")
    check(1, cwd=first, worktrees="WARNING")
    (hub / "config.worktree").write_bytes(kept)
    loose = root / "loose"
    loose.mkdir()
    env.update(GIT_DIR=str(hub), GIT_WORK_TREE=str(loose))
    git("reset", "--hard")
    check(1, cwd=loose, worktrees="WARNING")
    del env["GIT_DIR"], env["GIT_WORK_TREE"]

    # The folder of a bare .git, chosen as the worktree, is not also the bare entry.
    chosen = root / "chosen"
    git("clone", "--bare", root / "disconnected.git", chosen / ".git")
    git("--git-dir", chosen / ".git", "worktree", "add", "--detach", root / "beside-chosen")
    env.update(GIT_DIR=str(chosen / ".git"), GIT_WORK_TREE=str(chosen),
               GIT_INDEX_FILE=str(root / "chosen-index"))
    git("-C", chosen, "reset", "--hard")
    check(2, cwd=chosen, staged="PASS", modified="PASS", untracked="PASS", worktrees="WARNING")
    del env["GIT_DIR"], env["GIT_WORK_TREE"], env["GIT_INDEX_FILE"]

    # Only commits contained in a cached remote branch count as published.
    server, fork = root / "server.git", root / "fork.git"
    for bare in (server, fork):
        sp.run(["git", "init", "--bare", "-b", "main", bare], env=env,
               check=True, capture_output=True, timeout=15)
    repo = root
    git("clone", server, root / "published")
    repo = root / "published"

    def commit(name):
        (repo / name).write_text("private-marker\n")
        git("add", name)
        git("commit", "-m", name)

    def details(code, **expected):
        found = check(code)
        for key, text in expected.items():
            assert found[key] == text, found

    def summary(total, ahead=0, behind=0, missing=0, elsewhere=0):
        text = (f"{total} total, {ahead} ahead or divergent, {behind} behind, "
                f"{missing} without cached upstream")
        return text + (f", {elsewhere} on a cached remote branch" if elsewhere else "")

    # Before the first push, say what is configured and cached, with or without the
    # upstream that a clone of an empty server names. Never guess about the server.
    never_cached = "remote configured, but no cached remote branch for the current branch"
    unusable = "no usable cached remote upstream"
    git("switch", "-C", "main")
    commit("one")
    tracking = sp.run(["git", "config", "--get-regexp", r"^branch\.main\."], env=env, cwd=repo,
                      capture_output=True, timeout=15).returncode == 0
    if not tracking:
        git("config", "branch.main.remote", "origin")
        git("config", "branch.main.merge", "refs/heads/main")
    details(2, current_branch=never_cached)
    git("config", "--remove-section", "branch.main")
    details(2, current_branch=never_cached)
    # A local upstream, then a ref of the same name that no remote fetches.
    git("branch", "base")
    git("branch", "--set-upstream-to=base")
    details(2, current_branch=never_cached)
    git("branch", "--unset-upstream")
    git("branch", "-D", "base")
    git("update-ref", "refs/remotes/team/lab/main", "HEAD")
    details(2, current_branch=unusable)
    git("update-ref", "-d", "refs/remotes/team/lab/main")
    git("config", "--rename-section", "remote.origin", "saved.origin")
    details(2, current_branch="no remote configured")
    # Settings without an address do not make a remote.
    git("config", "remote.origin.prune", "true")
    details(2, current_branch="no remote configured")
    git("config", "--remove-section", "remote.origin")
    git("config", "--rename-section", "saved.origin", "remote.origin")
    # Each failed query has its own message, even when another one succeeds.
    shim = root / "shim"
    shim.mkdir()
    (shim / "git").write_text(
        "#!/bin/sh\n"
        'case " $* " in *"${FAIL_ON:-unset}"*) echo private-marker; exit 128 ;; esac\n'
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (shim / "git").chmod(0o700)
    path = env["PATH"]
    env["PATH"] = f"{shim}{os.pathsep}{path}"
    git("config", "branch.main.remote", "origin")
    git("config", "branch.main.merge", "refs/heads/main")
    for query in (" --name-only ", " refs/remotes/origin/main ", " refs/remotes/**/main "):
        env["FAIL_ON"] = query
        details(2, current_branch="cannot read remotes or cached remote branches")
    del env["FAIL_ON"]
    env["PATH"] = path
    commit("two")
    git("push", "-u", "origin", "main")
    # Merged branch without an upstream, then a branch pushed without -u.
    git("branch", "merged", "HEAD~1")
    details(0, other_branches=summary(1, elsewhere=1))
    git("switch", "-c", "topic")
    commit("topic")
    details(2, current_branch=never_cached)
    git("switch", "main")
    details(2, other_branches=summary(2, missing=1, elsewhere=1))
    git("push", "origin", "topic")
    details(0, other_branches=summary(2, elsewhere=2))
    git("switch", "topic")
    details(0, current_branch="commits on a cached remote branch")
    # One more commit is on no remote branch.
    commit("local")
    details(2, current_branch="no usable cached remote upstream")
    git("reset", "--hard", "HEAD~1")
    # Upstream deleted after a merge.
    git("branch", "--set-upstream-to=origin/topic")
    git("switch", "main")
    git("merge", "--ff-only", "topic")
    git("push", "origin", "main")
    git("push", "origin", "--delete", "topic")
    details(0, other_branches=summary(2, elsewhere=2))
    git("branch", "-D", "merged", "topic")

    # Fork workflow: the upstream is origin/main and the push goes elsewhere.
    git("remote", "add", "fork", fork)
    git("switch", "-c", "feature", "--track", "origin/main")
    commit("feature")
    details(1, current_branch="ahead of cached upstream")
    git("push", "fork", "feature")
    details(0, current_branch="commits on a cached remote branch")
    git("switch", "main")
    details(0, other_branches=summary(1, elsewhere=1))
    # The upstream moves on: nothing is unpublished but the branch is behind.
    commit("newer")
    git("push", "origin", "main")
    details(1, other_branches=summary(1, behind=1))
    git("switch", "feature")
    details(1, current_branch="behind upstream, local commits on a cached remote branch")
    commit("unpushed")
    details(1, current_branch="diverged from cached upstream")
    git("switch", "main")
    details(1, other_branches=summary(1, ahead=1))
    # A graft must not turn an unpublished commit into a published one.
    ids = [sp.run(["git", "rev-parse", ref], env=env, cwd=repo, check=True,
                  capture_output=True, timeout=15).stdout.decode().strip()
           for ref in ("origin/main", "feature")]
    grafts = repo / ".git" / "info" / "grafts"
    grafts.write_text(" ".join(ids) + "\n")
    details(1, other_branches=summary(1, ahead=1))
    grafts.unlink()

    # Refs that no configured remote fetches are not evidence of publication.
    def config(*args):
        git("config", *args)

    unpublished = summary(1, missing=1)
    git("branch", "--unset-upstream", "feature")
    git("update-ref", "refs/remotes/backup/feature", "feature")
    details(2, other_branches=unpublished)
    git("switch", "feature")
    details(2, current_branch="no usable cached remote upstream")
    git("switch", "main")
    git("remote", "add", "backup", "https://example.invalid/backup.git")
    details(0, other_branches=summary(1, elsewhere=1))
    # A refspec for one ref covers that ref only.
    config("remote.backup.fetch", "+refs/heads/feature:refs/remotes/backup/feature")
    details(0, other_branches=summary(1, elsewhere=1))
    config("remote.backup.fetch", "+refs/heads/f:refs/remotes/backup")
    details(2, other_branches=unpublished)
    config("remote.backup.fetch", "+refs/heads/*:refs/cached/backup/*")
    details(2, other_branches=unpublished)
    config("remote.backup.fetch", "+refs/heads/*:refs/remotes/backup/*")
    # A remote that is this repository is no other copy.
    git("worktree", "add", "--detach", root / "side")
    for url in (".", str(repo), f"file://{repo}/.git", str(root / "side"),
                str(root / "side" / ".git")):
        config("remote.backup.url", url)
        details(2, other_branches=unpublished)
    config("remote.backup.url", "self:x")
    details(1, other_branches=summary(1, elsewhere=1))
    config("url...insteadOf", "self:x")
    details(2, other_branches=unpublished)
    git("worktree", "remove", root / "side")
    config("remote.backup.url", str(fork))
    details(0, other_branches=summary(1, elsewhere=1))

    # Git sets GIT_DIR for hooks and aliases in a linked worktree. A folder remote is
    # still another repository there, and this one still is not.
    linked = root / "hooked"
    git("worktree", "add", "-b", "hooked", linked)
    git("branch", "--set-upstream-to=origin/main", "hooked")
    config("alias.leave", f"!'{binary}' departure --json")
    hook = repo / ".git" / "hooks" / "pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\necho $GIT_DIR >'{root}/hook-dir'\n"
                    f"'{binary}' departure --json >'{root}/hook-report'\nexit 1\n")
    hook.chmod(0o700)

    def inherited(code, elsewhere):
        """Rows from a shell, a Git alias and a hook must agree."""
        def rows(data):
            report = json.loads(data)
            assert report["exit_code"] == code, report
            return {c["id"]: (c["status"], c["detail"]) for c in report["checks"]
                    if c["id"] in ("current_branch", "other_branches")}

        def run(*args, want=code, **extra):
            proc = sp.run(args, env={**env, **extra}, cwd=linked, capture_output=True,
                          timeout=30)
            assert proc.returncode == want, (args, proc)
            return proc.stdout

        shell = rows(run(binary, "departure", "--json"))
        assert (", 1 on a cached remote branch" in shell["other_branches"][1]) == elsewhere, shell
        assert rows(run("git", "leave")) == shell
        run("git", "push", fork, "hooked", want=1)
        assert (root / "hook-dir").read_text().strip() == str(git_dir), "GIT_DIR not inherited"
        assert rows((root / "hook-report").read_text()) == shell
        common = str(repo / ".git")
        assert rows(run(binary, "departure", "--json", GIT_DIR=str(git_dir),
                        GIT_COMMON_DIR=common)) == shell
        return shell

    git_dir = repo / ".git" / "worktrees" / "hooked"
    inherited(1, True)
    # The current branch can depend on the same lookup.
    git("-C", linked, "reset", "--hard", "feature")
    git("-C", linked, "branch", "--unset-upstream")
    assert inherited(1, True)["current_branch"] == ("PASS", "commits on a cached remote branch")
    inside = repo / "plain"
    inside.mkdir()
    for url in (".", str(repo), f"file://{repo}/.git", str(linked), str(inside)):
        config("remote.backup.url", url)
        assert inherited(2, False)["current_branch"][0] == "UNKNOWN"
    inside.rmdir()
    config("remote.backup.url", str(fork))
    hook.unlink()
    config("--unset", "alias.leave")
    git("worktree", "remove", linked)
    git("branch", "-D", "hooked")

    # Both addresses below lead back to our own Git directory.
    published = repo
    repo = root
    checkout = root / "own copy"
    git_dir = root / "own.git"
    git("init", "--bare", "-b", "main", git_dir)
    git("--git-dir", git_dir, "worktree", "add", "--orphan", "-b", "local", checkout)
    repo = checkout
    commit("local-only")
    git("remote", "add", "self", repo.as_uri())
    git("fetch", "self")
    check(2, current_branch="UNKNOWN")
    config("remote.self.url", str(git_dir.with_suffix("")))
    git("fetch", "self")
    check(2, current_branch="UNKNOWN")
    repo = published

    # The root of a dotfile setup has no .git, so Git would find another repository
    # from there. Its remote branches say nothing about commits made here.
    published, repo = repo, repo / "home" / "dotfiles"
    repo.mkdir(parents=True)
    git("init", "-b", "main")
    git("config", "core.worktree", "../..")
    git("remote", "add", "origin", "../remote.git")
    git("commit", "--allow-empty", "-m", "only here")
    details(2, current_branch=never_cached)
    # A relative address still starts at that root.
    git("init", "--bare", published / "remote.git")
    git("push", "origin", "main")
    details(0, current_branch="commits on a cached remote branch")
    git("config", "remote.origin.url", "dotfiles")
    details(2, current_branch="no usable cached remote upstream")
    shutil.rmtree(repo.parent)
    shutil.rmtree(published / "remote.git")
    repo = published

    # On a detached HEAD, say what else holds the commit. Only a switch would lose it.
    on_remote = "detached HEAD, commits on a cached remote branch"
    on_local = "detached HEAD, commits on a local branch but no cached remote branch"
    on_tag = "detached HEAD, commits on a local tag but no branch"
    on_none = "detached HEAD, commits on no branch"
    advice = "Keep them with git switch -c NAME before you switch to another branch"

    def loose(text, hinted=False, **expected):
        found = check(2, current_branch="UNKNOWN", **expected)
        assert found["current_branch"] == text, found
        plain = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True,
                       timeout=15)
        lines = plain.stdout.decode().splitlines()
        row, = [i for i, line in enumerate(lines) if "current_branch" in line]
        assert plain.returncode == 2 and lines[row].endswith(text), lines
        assert (lines[row + 1].strip() == advice) == hinted, lines
        return found

    git("switch", "--detach", "origin/main")
    # The remotes are folders, as for a branch published there.
    assert "one remote is a local path" in loose(on_remote)["upstream_remote"]
    git("switch", "--detach", "origin/main~1")
    loose(on_remote)
    commit("loose")
    assert "upstream_remote" not in loose(on_none, True)
    git("branch", "keeper")
    loose(on_local)
    git("branch", "-D", "keeper")
    git("tag", "keeper")
    loose(on_tag, True)
    git("tag", "-d", "keeper")
    # A failed query, a missing branch or an uncompared remote proves nothing.
    env["PATH"] = f"{shim}{os.pathsep}{path}"
    for query in (" --not --glob=", " --not --branches", " --not --tags"):
        env["FAIL_ON"] = query
        loose("detached HEAD")
    del env["FAIL_ON"]
    env["PATH"] = path
    broken = repo / ".git/refs/heads/broken"
    broken.write_text("")
    loose("detached HEAD", other_branches="UNKNOWN")
    broken.unlink()
    # A global fetch setting names a remote that this clone does not have.
    absent = root / "absent-remote"
    env["GIT_CONFIG_GLOBAL"] = str(absent)
    kept = (repo / ".git/config").read_bytes()
    for target in ("refs/remotes/upstream/pr/*", "refs/remotes/upstream/one",
                   "remotes/upstream/one"):
        source = "refs/pull/*/head" if "*" in target else "refs/heads/one"
        absent.write_text(f'[remote "upstream"]\n\tfetch = +{source}:{target}\n')
        loose(on_none, True)
        # Its cached refs may come from anywhere, so they still count against certainty.
        ref = target.replace("*", "7").replace("refs/", "", 1)
        for name in (f"refs/{ref}", "refs/remotes/upstream/HEAD"):
            git("update-ref", name, "HEAD")
            loose("detached HEAD")
            git("pack-refs", "--all")
            loose("detached HEAD")
            git("update-ref", "-d", name)
        # Git leaves out this file without an error.
        odd = repo / ".git/refs/remotes/upstream/HEAD"
        odd.parent.mkdir(exist_ok=True)
        odd.write_text("ref: refs/remotes/upstream/nowhere\n")
        loose("detached HEAD")
        odd.unlink()
        loose(on_none, True)
    # A failed look, or any address, even one that cannot be read.
    env["PATH"] = f"{shim}{os.pathsep}{path}"
    env["FAIL_ON"] = " --format=cached refs/remotes/upstream"
    loose("detached HEAD")
    del env["FAIL_ON"]
    env["PATH"] = path
    for key, value in (("pushurl", "git@example.invalid:x"), ("url", "\nx"), ("url", "x\ny")):
        config(f"remote.upstream.{key}", value)
        loose("detached HEAD")
        (repo / ".git/config").write_bytes(kept)
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    # An unfinished rebase has its own line.
    stop("rebase", "--exec", "false", "origin/main")
    loose("detached HEAD", operation="WARNING")
    git("rebase", "--abort")
    loose(on_none, True)
    git("switch", "main")

    # core.bare=true in an ordinary clone still leaves files to inspect.
    git("worktree", "add", root / "beside", "feature")
    git("branch", "--set-upstream-to=backup/feature", "feature")
    config("core.bare", "true")
    check(1, cwd=root / "beside", other_branches="PASS", worktrees="WARNING")

    def asked(cwd):
        """How often departure asks Git whether the main repository is bare."""
        trace = root / "bare-events"
        sp.run([binary, "departure"], env={**env, "GIT_TRACE2_EVENT": str(trace)}, cwd=cwd,
               capture_output=True, timeout=15)
        text = trace.read_text()
        trace.unlink()
        assert "--show-ref-format" in text
        return sum("--is-bare-repository" in event["argv"]
                   for event in map(json.loads, text.splitlines()) if event["event"] == "start")

    # Git lists a checkout with a separate Git directory by that directory.
    repo = root
    git("init", "--bare", "-b", "main", root / "apart.git")
    git("clone", root / "apart.git", root / "apart-seed")
    git("-C", root / "apart-seed", "commit", "--allow-empty", "-m", "start")
    git("-C", root / "apart-seed", "push", "origin", "HEAD:main")
    git("clone", "--separate-git-dir", root / "apart-meta", root / "apart.git", root / "apart")
    git("init", root / "super")
    git("-C", root / "super", "-c", "protocol.file.allow=always", "submodule", "add",
        root / "apart.git", "lib")
    git("clone", root / "apart.git", root / "joined")
    for main, meta in ((root / "joined", root / "joined/.git"),
                       (root / "apart", root / "apart-meta"),
                       (root / "super/lib", root / "super/.git/modules/lib")):
        side = root / f"beside-{main.name}"
        git("-C", main, "worktree", "add", "--track", "-b", "side", side, "origin/main")
        check(1, cwd=side, worktrees="WARNING")
        git("--git-dir", meta, "config", "core.bare", "true")
        check(1, cwd=side, worktrees="WARNING")
        index = meta / "index"
        check(1, cwd=side, locked=index, worktrees="WARNING")
        # Without an index this is what a bare repository looks like.
        index.rename(meta / "kept")
        check(0, cwd=side, worktrees="PASS")
        index.symlink_to("missing")
        check(1, cwd=side, worktrees="WARNING")
        index.unlink()
        (meta / "kept").rename(index)
        # The same setting in the file of the main checkout.
        git("-C", side, "sparse-checkout", "set", "src")
        assert "bare = true" in (meta / "config.worktree").read_text()
        check(1, cwd=side, worktrees="WARNING")
        check(1, cwd=side, locked=index, worktrees="WARNING")
        # Without an index, the log of HEAD still tells that this was a checkout.
        index.rename(meta / "kept")
        if b"\nbare\n" not in git("-C", side, "worktree", "list", "--porcelain"):
            check(1, cwd=side, worktrees="WARNING")
        (meta / "kept").rename(index)
        # Files can be there without either, so Git has the last word.
        git("--git-dir", meta, "config", "--file", meta / "config.worktree", "core.bare", "false")
        assert asked(side) == 0
        index.unlink()
        (meta / "logs/HEAD").unlink()
        check(1, cwd=side, worktrees="WARNING")
        assert asked(side) == 1

    # A clone converted to the .bare layout keeps its index until the guide's steps.
    git("clone", root / "apart.git", root / "converted")
    repo = root / "converted"
    (repo / ".git").rename(repo / ".bare")
    (repo / ".git").write_text("gitdir: ./.bare\n")
    git("config", "core.bare", "true")

    def bare_hint(cwd=repo / "side"):
        return b"The (bare) entry can still hold edits" in sp.run(
            [binary, "departure"], env=env, cwd=cwd, capture_output=True, timeout=15).stdout

    # Alone and chosen by GIT_WORK_TREE, it is the current checkout under another name.
    env.update(GIT_DIR=str(repo / ".bare"), GIT_WORK_TREE=str(repo))
    assert check(1, worktrees="PASS")["worktrees"] == "current only"
    assert not bare_hint(repo)
    del env["GIT_DIR"], env["GIT_WORK_TREE"]
    git("worktree", "add", "--track", "-b", "side", "side", "origin/main")
    (repo / "draft").write_text("private-marker\n")
    git("--git-dir=.bare", "--work-tree=.", "add", "draft")

    check(1, cwd=repo / "side", worktrees="WARNING")
    assert bare_hint()
    assert b"A  draft\n" in git("--git-dir=.bare", "--work-tree=.", "status", "--short")
    assert git("--git-dir=.bare", "show", ":draft") == b"private-marker\n"
    (repo / ".bare/index").rename(repo / ".bare/index.old")
    check(0, cwd=repo / "side", worktrees="PASS")
    assert not bare_hint()

    # Squash-merged branches deleted on the server, then one that was never pushed.
    repo = root
    team = root / "team.git"
    git("init", "--bare", "-b", "main", team)
    git("clone", team, root / "squashed")
    repo = root / "squashed"
    git("switch", "-C", "main")
    commit("start")
    git("push", "-u", "origin", "main")
    for name in ("done-1", "done-2"):
        git("switch", "-c", name)
        commit(name + "-a")
        commit(name + "-b")
        git("push", "-u", "origin", name)
        git("switch", "main")
        git("merge", "--squash", name)
        git("commit", "-m", "squash")
        git("push", "origin", "main")
        git("push", "origin", "--delete", name)
    git("fetch", "--prune")

    def finished(gone, missing=0, elsewhere=0):
        text = summary(gone + missing + elsewhere, missing=missing)
        text += f", {gone} whose cached upstream is gone" if gone else ""
        return text + (f", {elsewhere} on a cached remote branch" if elsewhere else "")

    def others(text):
        assert check(2, other_branches="UNKNOWN")["other_branches"] == text
        plain = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True, timeout=15)
        assert plain.returncode == 2 and b"git branch -vv" in plain.stdout, plain

    others(finished(2))
    # A commit added after the merge looks the same.
    git("switch", "done-2")
    commit("late")
    details(2, current_branch="cached upstream is gone, the branch may have been merged and deleted",
            other_branches=summary(2) + ", 1 whose cached upstream is gone")
    git("switch", "main")
    others(finished(2))
    git("branch", "contained")
    git("switch", "-c", "scratch")
    commit("scratch")
    git("switch", "main")
    others(finished(2, missing=1, elsewhere=1))
    # A local upstream that was deleted was never on a server.
    git("branch", "base")
    git("branch", "--set-upstream-to=base", "scratch")
    git("branch", "-D", "base")
    others(finished(2, missing=1, elsewhere=1))
    # A failed query proves no absence.
    env["PATH"] = f"{shim}{os.pathsep}{path}"
    env["FAIL_ON"] = " --format=%(refname) refs/remotes/ "
    others(finished(0, missing=3, elsewhere=1))
    del env["FAIL_ON"]
    env["PATH"] = path
    # No branch of this remote was ever cached, so nothing shows a deletion.
    git("remote", "add", "empty", "https://example.invalid/empty.git")
    git("config", "branch.scratch.remote", "empty")
    git("config", "branch.scratch.merge", "refs/heads/scratch")
    others(finished(2, missing=1, elsewhere=1))

    # One list answers for any number of gone upstreams.
    log = root / "calls"
    logged = root / "logged"
    logged.mkdir()
    (logged / "git").write_text(
        "#!/bin/sh\n"
        f"echo \" $* \" >> '{log}'\n"
        'case " $* " in *" --format=%(refname) refs/remotes/ "*)\n'
        '    case "$LIST" in\n'
        "    fail) exit 128 ;;\n"
        "    warn) echo 'warning: ignoring broken ref refs/remotes/x' >&2 ;;\n"
        "    cut) printf refs/remotes/origin/ma; exit 0 ;;\n"
        "    long) exec head -c 2000000 /dev/zero ;;\n"
        "    esac ;;\n"
        "esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (logged / "git").chmod(0o700)

    def asked(text, fault=""):
        """The number of Git calls, and of those about one cached ref."""
        log.write_text("")
        env.update(PATH=f"{logged}{os.pathsep}{path}", LIST=fault)
        try:
            proc = sp.run([binary, "departure", "--json"], env=env, cwd=repo,
                          capture_output=True, timeout=30)
        finally:
            env["PATH"] = path
            del env["LIST"]
        rows = {c["id"]: (c["status"], c["detail"]) for c in json.loads(proc.stdout)["checks"]}
        assert proc.returncode == 2 and rows["other_branches"] == ("UNKNOWN", text), (fault, rows)
        calls = log.read_text().splitlines()
        return len(calls), sum("--exists refs/" in c and "refs/stash" not in c for c in calls)

    few, single = asked(finished(2, missing=1, elsewhere=1))
    assert not single
    for number in range(20):
        git("branch", f"more-{number}", "scratch")
        git("config", f"branch.more-{number}.remote", "origin")
        git("config", f"branch.more-{number}.merge", f"refs/heads/more-{number}")
    assert asked(finished(22, missing=1, elsewhere=1)) == (few, 0)
    # An incomplete list proves no absence, so each branch is asked about.
    for fault in ("warn", "cut", "long"):
        assert asked(finished(22, missing=1, elsewhere=1), fault)[1] == 23, fault
    # A list that failed is not replaced by one query per branch.
    assert asked(finished(0, missing=23, elsewhere=1), "fail") == (few, 0)
    # Git can omit a ref whose file is there. Only its own query tells.
    odd = repo / ".git/refs/remotes/origin/more-0"
    odd.write_text("")
    assert asked(finished(21, missing=3))[1] == 23
    odd.write_text("ref: refs/remotes/origin/nowhere\n")
    asked(finished(21, missing=2, elsewhere=1))
    odd.unlink()
    odd.mkdir()  # As an empty folder left by a deleted ref.
    assert asked(finished(22, missing=1, elsewhere=1))[1] == 1
    odd.rmdir()
    # The list covers refs/remotes only. This packed ref exists, although its commit is lost.
    git("config", "remote.empty.fetch", "+refs/heads/*:refs/mirror/*")
    packed = repo / ".git/packed-refs"
    git("update-ref", "refs/mirror/scratch", "HEAD")
    git("pack-refs", "--all")
    tip = git("rev-parse", "HEAD").decode().strip()
    packed.write_text(packed.read_text().replace(f"{tip} refs/mirror/", "1" * 40 + " refs/mirror/"))
    kept = finished(22, missing=1, elsewhere=1).replace("1 without", "0 without").replace(
        ", 1 on a", ", 1 left out by the fetch settings of this clone, 1 on a")
    assert asked(kept)[1] == 1

    # Shallow history never relaxes a verdict.
    repo = root
    git("clone", "--depth=1", "--no-single-branch", "file://" + str(server), root / "shallow")
    repo = root / "shallow"
    git("branch", "--no-track", "copy")
    check(2, other_branches="UNKNOWN", history="UNKNOWN")
    git("switch", "--detach")
    check(2, current_branch="UNKNOWN", history="UNKNOWN")
    details(2, current_branch="detached HEAD")
    git("commit", "--allow-empty", "-m", "cut")
    details(2, current_branch="detached HEAD")

    # A clone limited to some branches caches no other one, even after a push.
    hidden = "file://" + str(server)
    left_out = "this clone keeps no cached copy of this branch, its fetch settings leave it out"
    add = ("run git remote set-branches --add REMOTE BRANCH, then git fetch REMOTE. "
           "BRANCH is the name on the server")
    configure = ("run git config remote.REMOTE.fetch '+refs/heads/*:refs/remotes/REMOTE/*', "
                 "then git fetch REMOTE")

    def limited(total, count, missing=0):
        return summary(total, missing=missing) + (
            f", {count} left out by the fetch settings of this clone")

    def advice(*expected):
        out = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True,
                     timeout=15).stdout.decode()
        assert "narrow" not in out and str(root) not in out and "file://" not in out, out
        for text in (add, configure):
            assert out.count(text) == expected.count(text), out

    def queries():
        trace = root / "queries"
        trace.unlink(missing_ok=True)
        sp.run([binary, "departure"], env={**env, "GIT_TRACE2_EVENT": str(trace)}, cwd=repo,
               capture_output=True, timeout=15)
        starts = [event["argv"] for event in map(json.loads, trace.read_text().splitlines())
                  if event["event"] == "start"]
        return sum("(remote|merge)" in word for argv in starts for word in argv)

    for index, options in enumerate((["--single-branch"], ["--depth=1"])):
        shallow = bool(index)
        repo = root
        git("clone", *options, hidden, root / f"limited-{index}")
        repo = root / f"limited-{index}"
        name = f"narrow-{index}"
        git("switch", "-c", name)
        commit(name)
        details(2, current_branch=never_cached)  # No upstream yet.
        advice()
        git("push", "-u", "origin", name)
        for _ in range(2):  # The earlier advice changes nothing.
            details(2, current_branch=left_out)
            git("fetch", "origin")
            git("push", "-u", "origin", name)
        advice(add)
        git("switch", "main")
        details(2, current_branch="matches cached upstream", other_branches=limited(1, 1))
        advice(add)
        git("branch", "never")
        git("branch", "unsent")
        for key, value in (("remote", "origin"), ("merge", "refs/heads/unsent")):
            git("config", f"branch.unsent.{key}", value)
        if shallow:  # Nothing tells that main has the same commits.
            details(2, other_branches=limited(3, 2, missing=1))
        assert queries() == 1
        # An upstream that is an address is another cause.
        git("branch", "-D", "never", "unsent")
        git("config", f"branch.{name}.remote", hidden)
        details(2, other_branches=summary(1, missing=1))
        advice()
        git("config", f"branch.{name}.remote", "origin")
        git("config", "--unset-all", "remote.origin.fetch")
        details(2, other_branches=limited(1, 1))
        advice(configure)
        git("config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")
        git("remote", "set-branches", "--add", "origin", name)
        git("fetch", "origin")
        git("switch", name)
        found = check(2 if shallow else 0)
        assert found["current_branch"] == "matches cached upstream", found
        advice()

    # A bare clone behind linked worktrees has no fetch refspec at all.
    repo = root
    git("clone", "--bare", hidden, root / "hub-limited.git")
    repo = root / "hub-limited.git"
    git("worktree", "add", "-b", "narrow-bare", root / "hub-work")
    repo = root / "hub-work"
    commit("narrow-bare")
    git("push", "-u", "origin", "narrow-bare")
    details(2, current_branch=left_out)
    advice(configure)
    git("config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    git("fetch", "origin")
    details(0, current_branch="matches cached upstream")
    advice()

    # The branch can have another name on the server. Git fetches only that one.
    repo = root
    git("clone", "--single-branch", hidden, root / "renamed")
    repo = root / "renamed"
    git("switch", "-c", "narrow-local")
    commit("renamed")
    git("push", "-u", "origin", "narrow-local:handin")
    details(2, current_branch=left_out)
    advice(add)
    git("remote", "set-branches", "--add", "origin", "handin")
    git("fetch", "origin")
    details(0, current_branch="matches cached upstream")
    advice()

    # A push still writes the cached copy of a branch that a negative refspec excludes,
    # but no fetch updates it any more. git fetch runs before each check.
    excluded = "this branch is left out by the fetch settings, its cached copy can be out of date"

    def follow(remote, branch, value=None):
        """Run each command of the fetch hint, as a reader would."""
        out = sp.run([binary, "departure"], env=env, cwd=repo, capture_output=True,
                     timeout=15).stdout.decode()
        text, = {line for line in out.splitlines() if "git fetch" in line}
        assert "force" not in text, text
        steps = re.findall(r"(git (?:config|remote|fetch) .*?)(?:, then |, run |$)", text)
        assert len(steps) >= 2, text
        for step in steps:
            for name, word in (("REMOTE", remote), ("BRANCH", branch), ("VALUE", value)):
                step = step.replace(name, word or name)
            git(*shlex.split(step)[1:])

    shared = root / "excluding.git"
    git("clone", "--bare", server, shared)
    for value, name in (("^refs/heads/wip", "wip"), ("^refs/heads/draft/*", "draft/one"),
                        ("^refs/heads/w*k", "work")):
        for gone in (False, True):
            repo = root
            folder = f"excluding-{name.replace('/', '-')}-{gone}"
            git("clone", "file://" + str(shared), root / folder)
            repo = root / folder
            git("switch", "-c", name)
            commit(folder)
            git("push", "-u", "origin", name)
            details(0, current_branch="matches cached upstream")
            git("config", "--add", "remote.origin.fetch", value)
            details(2, current_branch=excluded)
            git("switch", "main")
            details(2, current_branch="matches cached upstream", other_branches=limited(1, 1))
            git("switch", name)
            head = git("rev-parse", "HEAD").decode().strip()
            if gone:
                repo = shared
                git("branch", "-D", name)
            else:
                repo = root
                git("clone", "-b", name, shared, root / f"mate-{folder}")
                repo = root / f"mate-{folder}"
                commit("teammate")
                git("push", "origin", name)
            repo = root / folder
            git("fetch", "--prune")
            details(2, current_branch=excluded)
            assert git("rev-parse", f"origin/{name}").decode().strip() == head  # Still cached.
            follow("origin", name, value)
            if gone:
                details(2, current_branch="cached upstream is gone, the branch may have been "
                                          "merged and deleted")
            else:
                details(1, current_branch="behind cached upstream")
                repo = shared
                git("branch", "-D", name)
    # Another Git may report no upstream for such a branch. The cached copy stays.
    git("push", "-u", "origin", f"{name}:wip")
    git("config", "--add", "remote.origin.fetch", "^refs/heads/wip")
    hiding = root / "hiding"
    hiding.mkdir()
    (hiding / "git").write_text(
        "#!/bin/sh\n"
        'case " $* " in *"(upstream:trackshort)"*)\n'
        f"    '{shutil.which('git')}' \"$@\" | sed 's,refs/remotes/origin/wip\t=\t,\t\t,'\n"
        "    exit ;;\n"
        "esac\n"
        f"exec '{shutil.which('git')}' \"$@\"\n")
    (hiding / "git").chmod(0o700)
    env["PATH"] = f"{hiding}{os.pathsep}{path}"
    details(2, current_branch=excluded)
    env["PATH"] = path
    git("push", "origin", "--delete", "wip")
    # Other branches, other remotes and names that Git does not complete here.
    for key, value in (("origin", "^refs/heads/dev"), ("origin", "^refs/heads/ma"),
                       ("origin", "^main"), ("origin", "^refs/heads/m*x"),
                       ("else", "^refs/heads/main")):
        repo = root
        folder = f"including-{value[1:].replace('/', '-').replace('*', '')}-{key}"
        git("clone", "file://" + str(shared), root / folder)
        repo = root / folder
        git("config", "--add", f"remote.{key}.fetch", value)
        details(0, current_branch="matches cached upstream")
    # Git compares with the first of several upstreams.
    git("config", "--add", "remote.origin.fetch", "^refs/heads/main")
    git("config", "--add", "branch.main.merge", "refs/heads/dev")
    details(2, current_branch=excluded)

    # These clones fetch every branch, but never to refs/remotes.
    outside = ("this clone keeps no cached copy of this branch, its fetch settings write "
               "nothing below refs/remotes")
    heads = "+refs/heads/*:refs/heads/*"
    repo, single_server = root, root / "single-server.git"
    git("clone", "--bare", "--single-branch", shared, single_server)
    for kind, *values in (("--mirror",), ("--bare", heads), ("--bare", heads, "^refs/heads/main"),
                          ("--bare", "+refs/heads/*:refs/other/*"),
                          ("--bare", "refs/heads/main", "refs/heads/topic"),
                          ("--bare", "^refs/heads/main", "^refs/heads/other"),
                          ("--bare", heads, "+refs/heads/*:refs/remotes/origin/*")):
        mirror = kind == "--mirror"
        repo = root
        folder = f"outside{len(list(root.glob('outside*.git')))}"
        git("clone", kind, "-o", "school", "file://" + str(single_server),
            root / f"{folder}.git")
        repo = root / f"{folder}.git"
        for value in values:
            git("config", "--add", "remote.school.fetch", value.replace("origin", "school"))
        git("worktree", "add", root / folder, "main")
        repo = root / folder
        details(2, current_branch=outside)  # Without a configured upstream.
        git("switch", "--no-track", "-c", "topic")
        commit(folder)
        if not mirror:  # Git refuses this push while the mirror setting is on.
            git("push", "-u", "school", "topic")
        details(2, current_branch=outside, other_branches=limited(1, 1))
        follow("school", "topic")
        if mirror:  # Now Git accepts the usual advice.
            details(2, current_branch=never_cached, other_branches=summary(1, elsewhere=1))
            git("push", "-u", "school", "topic")
        details(0, current_branch="matches cached upstream",
                other_branches=summary(1, elsewhere=1))
        git("push", "school", "--delete", "topic")

    # A normal clone keeps its text and needs no look at the branch settings.
    repo = root
    git("clone", hidden, root / "whole")
    repo = root / "whole"
    git("switch", "-c", "narrow-unsent")
    commit("unsent")
    details(2, current_branch=never_cached)
    assert queries() == 0
    advice()
