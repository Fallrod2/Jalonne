"""Cross-project evidence remains local and does not reopen the discovery index."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

from pty_checks import browse

binary = Path(sys.argv[1]).resolve()
COUNT_MARKER = b"PRIVATE_COUNT_MARKER"
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(cwd, *args, code=0):
    # Background maintenance must not outlive setup and change a later byte snapshot.
    argv = ["git", "-c", "maintenance.auto=false", *args[1:]] if args[0] == "git" else args
    proc = sp.run(argv, cwd=cwd, env=env, capture_output=True, timeout=15)
    assert proc.returncode == code, (proc.returncode, proc.stderr, proc.stdout[:300])
    return proc.stdout


def sweep(code):
    raw = run(tmp, binary, "sweep", "--json", code=code)
    assert b"secret-note" not in raw and COUNT_MARKER not in raw
    report = json.loads(raw)
    assert report["exit_code"] == code and report["offline"]
    return report["projects"]


def operations(repo):
    """Unfinished work must not look CLEAN when the index and worktree match HEAD."""
    clean = {"kind": "none", "autostash": False}
    linked = tmp / "linked"
    run(repo, "git", "worktree", "add", "-b", "topic", "--track", linked, "origin/main")
    run(linked, binary, "pause")
    rows = sweep(0)
    assert [r["operation"] for r in rows] == [clean, clean]
    side, queued = (run(repo, "git", "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", name).decode().strip()
                    for name in ("side", "queued"))
    patch = tmp / "patch"
    patch.write_text("From: Fixture <test@example.invalid>\nSubject: patch\n\n---\n"
                     "--- a/absent\n+++ b/absent\n@@ -1 +1 @@\n-old\n+new\n")
    merge = ("merge", "--autostash", "--no-commit", "--no-ff", "-s", "ours", side)
    # Rows are newest first. State belongs to one worktree, never to its sibling.
    for index, cwd in enumerate((linked, repo)):
        for args, code, undo, kind, autostash in (
                (merge, 0, ("merge", "--abort"), "merge", True),
                (("cherry-pick", side, queued), 1, ("cherry-pick", "--abort"), "cherry-pick", False),
                (("am", patch), 128, ("am", "--abort"), "am", False)):
            if autostash:
                (cwd / "draft").touch()
                run(cwd, "git", "add", "draft")
            run(cwd, "git", *args, code=code)
            rows = sweep(1)
            row = rows[index]
            assert row["status"] == "REVIEW" and not row["changed"], row
            assert row["operation"] == {"kind": kind, "autostash": autostash}, row
            current = row["current"]
            assert current["staged"] == current["modified"] == current["untracked"] == 0, row
            assert rows[1 - index]["status"] == "CLEAN" and rows[1 - index]["operation"] == clean
            plain = run(tmp, binary, "sweep", code=1)
            assert f"unfinished {kind}".encode() in plain
            assert (b"autostash pending" in plain) == autostash
            run(cwd, "git", *undo)
            if autostash:
                run(cwd, "git", "rm", "--force", "draft")
    damaged = repo / ".git/CHERRY_PICK_HEAD"
    damaged.touch()
    row = sweep(2)[1]
    assert row["status"] == "UNKNOWN" and row["operation"] is None
    assert b"operation unknown" in run(tmp, binary, "sweep", code=2)
    damaged.unlink()
    run(tmp, binary, "forget", "--project", "linked")
    run(repo, "git", "worktree", "remove", linked)
    run(repo, "git", "branch", "-D", "topic")


def unfinished(repo):
    """A second look that Git does not finish is not a change of the project."""
    shim_dir = tmp / "unfinished"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    # Spoil the NTH call that holds QUERY. A Git that cannot start stays that way.
    # DAMAGE makes the combined reply unusable.
    shim.write_text(
        "#!/bin/sh\n"
        '[ ! -e "$CALLS.gone" ] || exit 125\n'
        'case " $* " in *"$QUERY"*)\n'
        '    echo call >>"$CALLS"\n'
        '    if [ "$(grep -c call "$CALLS")" -eq "$NTH" ]; then\n'
        '        case "$MODE" in\n'
        "            stall) exec sleep 30 ;;\n"
        "            kill) kill -9 $$ ;;\n"
        '            unstarted) : >"$CALLS.gone"; exit 125 ;;\n'
        "        esac\n"
        "    fi ;;\n"
        "esac\n"
        'case "$DAMAGE $*" in "1 "*"--is-shallow-repository HEAD"*) echo damaged; exit 0 ;; esac\n'
        'exec "$REAL_GIT" "$@"\n')
    shim.chmod(0o700)
    calls = tmp / "unfinished-calls"
    base = dict(env)
    env.update(PATH=f"{shim_dir}{os.pathsep}{env['PATH']}", REAL_GIT=shutil.which("git"),
               CALLS=str(calls))

    folder = "--show-toplevel --absolute-git-dir --show-cdup"

    def check(query, nth, mode, damage=""):
        causes = {"stall": "Git timed out, see JALONNE_GIT_TIMEOUT",
                  "kill": "Git was killed before it finished",
                  "unstarted": "Git could not start, retry or run j doctor"}
        env.update(QUERY=query, NTH=str(nth), MODE=mode, DAMAGE=damage,
                   JALONNE_GIT_TIMEOUT="2" if mode == "stall" else "20")
        gone = tmp / "unfinished-calls.gone"
        calls.write_text("")
        row = sweep(2)[0]
        assert (row["status"], row["reason"], row["current"]) == (
            "UNKNOWN", "query_failed", None), (query, nth, mode, row)
        gone.unlink(missing_ok=True)
        calls.write_text("")
        plain = run(tmp, binary, "sweep", code=2)
        gone.unlink(missing_ok=True)
        assert f"   {repo.name}   {causes[mode]}\n".encode() in plain, (query, nth, mode, plain)
        gone.unlink(missing_ok=True)
        calls.write_text("")
        # The panel of j -i has short words and a next step for the same cause.
        # The dashboard asks the combined query once before the sweep starts.
        env.update(NTH=str(nth + (query == folder)))
        brief, following = {"stall": ("Git timed out", "Press r to sweep again"),
                            "kill": ("Git killed", "Press r to sweep again"),
                            "unstarted": ("Git not run", "j doctor")}[mode]
        lines, _ = browse([binary, "-i"], tmp, {**env, "TERM": "xterm", "NO_COLOR": "1"},
                          24, 80, [b"s"])[1]
        panel = "\n".join(lines)
        assert brief in panel and following in panel, (query, nth, mode, panel)
        gone.unlink(missing_ok=True)

    # The query before the second scan, then the last one.
    for nth in (2, 3):
        for mode in ("stall", "unstarted"):
            check(folder, nth, mode)
    # After a Git that dies only on the second scan, the last query still compares every fact.
    env.update(QUERY=folder, NTH="2", MODE="kill", DAMAGE="", JALONNE_GIT_TIMEOUT="20")
    calls.write_text("")
    assert sweep(0)[0]["status"] == "CLEAN"
    assert calls.read_text().count("call") == 3
    # Nothing replaces the last one: the upstream or the shallow state could have changed.
    check(folder, 3, "kill")
    # Without a usable combined reply, the last checks ask one question at a time.
    for query, nth in (("symbolic-ref --quiet HEAD", 3), ("rev-parse --verify HEAD^{commit}", 1),
                       ("rev-parse --show-toplevel --absolute-git-dir ", 2),
                       ("rev-parse --show-toplevel --absolute-git-dir ", 3)):
        check(query, nth, "kill", damage="1")
    env.clear()
    env.update(base)
    calls.unlink()


with tempfile.TemporaryDirectory(prefix="jarvis-sweep-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    assert sweep(0) == []
    no_alerts = b"No alerts. All paused projects are clean."
    empty = run(tmp, binary, "sweep")
    assert b"Nothing to inspect." in empty and no_alerts not in empty
    assert run(tmp, binary, "sweep", "--alerts") == empty
    for args in (("--alerts", "--json"), ("--json", "--alerts"), ("--alerts", "--alerts"),
                 ("--alerts", "--online"), ("--alerts", "--help")):
        assert run(tmp, binary, "sweep", *args, code=64) == b"", args
    for args in (("sweep", "--help"), ("sweep", "-h"), ("help", "sweep")):
        assert b"--alerts" in run(tmp, binary, *args)
    # Without a commit at pause there is nothing to compare, only to record.
    unborn = tmp/"unborn"
    env["XDG_STATE_HOME"] = str(tmp/"unborn-state")
    run(tmp, "git", "init", "-q", "-b", "main", unborn)
    run(unborn, binary, "pause")
    run(unborn, "git", "commit", "-q", "--allow-empty", "-m", "first")
    resumed = run(unborn, binary, "resume")
    assert b"--keep-note" in resumed and b"--changes" not in resumed
    listed = run(unborn, binary, "sweep", code=2)
    assert b"revision changed" in listed and b"j pause --keep-note" in listed
    assert b"--changes" not in listed
    # An orphan branch has no commit now. One comparable project brings the step back.
    run(unborn, binary, "pause")
    run(unborn, "git", "switch", "-q", "--orphan", "fresh")
    listed = run(unborn, binary, "sweep", code=2)
    assert b"revision changed" in listed and b"j pause --keep-note" in listed
    assert b"--changes" not in listed
    grown = tmp/"grown"
    run(tmp, "git", "init", "-q", "-b", "main", grown)
    run(grown, "git", "commit", "-q", "--allow-empty", "-m", "first")
    run(grown, binary, "pause")
    assert b"--changes" not in run(tmp, binary, "sweep", code=2)
    run(grown, "git", "commit", "-q", "--allow-empty", "-m", "second")
    listed = run(tmp, binary, "sweep", code=2)
    assert listed.count(b"revision changed") == 2
    assert b"j resume N --changes" in listed and b"j pause --keep-note" in listed
    run(tmp, binary, "resume", "1", "--changes")
    del env["XDG_STATE_HOME"]
    run(tmp, binary, "sweep", "--online", code=64)
    repo, peer, remote = tmp/"one", tmp/"two", tmp/"remote"
    run(tmp, "git", "init", "-b", "main", repo)
    run(repo, "git", "commit", "--allow-empty", "-m", "baseline")
    run(tmp, "git", "clone", "--bare", repo, remote)
    run(tmp, "git", "clone", remote, peer)
    run(peer, binary, "pause", "secret-note")
    remote.rename(tmp/"disconnected")
    clean = sweep(0)[0]
    assert clean["status"] == "CLEAN"
    # Untracked work alone needs review even when HEAD and the cached upstream agree.
    draft = peer / "secret-note-draft"
    draft.touch()
    row = sweep(1)[0]
    assert row["status"] == "REVIEW" and row["changed"] is False, row
    assert row["current"]["untracked"] == 1, row
    assert row["cached_upstream"] == {"ahead": 0, "behind": 0}, row
    assert row["saved"] == clean["saved"], row
    draft.unlink()
    row = sweep(0)[0]
    assert row["status"] == "CLEAN" and row["saved"] == clean["saved"], row
    plain = run(tmp, binary, "sweep")
    before = {p.relative_to(tmp): p.read_bytes() for p in tmp.rglob("*") if p.is_file()}
    alerts = run(tmp, binary, "sweep", "--alerts")
    assert no_alerts in alerts and b"  j resume " not in alerts
    assert b"Nothing to inspect." not in alerts and b"secret-note" not in alerts
    # Keep the caveats even though every saved project was clean.
    assert b"Cached upstream only." in alerts and b"Local tags are not inspected" in alerts
    assert plain == run(tmp, binary, "sweep") and sweep(0)[0]["status"] == "CLEAN"
    assert {p.relative_to(tmp): p.read_bytes() for p in tmp.rglob("*") if p.is_file()} == before
    for args in (("sweep",), ("resume",)):
        assert b"--keep-note" not in run(tmp, binary, *args)
    if os.geteuid():
        # Git warns about this directory but still exits 0. Root can read it.
        hidden = peer / "secret-note-directory"
        hidden.mkdir()
        (hidden / "work").touch()
        hidden.chmod(0)
        try:
            row = sweep(2)[0]
            assert row["status"] == "UNKNOWN"
            assert [row["current"][k] for k in ("staged", "modified", "untracked")] == [-1] * 3
            assert b"changes unknown" in run(tmp, binary, "sweep", code=2)
        finally:
            hidden.chmod(0o700)
        shutil.rmtree(hidden)
        assert sweep(0)[0]["status"] == "CLEAN"
    operations(peer)
    unfinished(peer)
    assert sweep(0)[0]["status"] == "CLEAN"
    # A tag alone can keep unpublished work. Sweep says it did not look.
    run(peer, "git", "switch", "--detach")
    run(peer, "git", "commit", "--allow-empty", "-m", "tagged only")
    run(peer, "git", "tag", "private-tag")
    run(peer, "git", "switch", "main")
    assert sweep(0)[0]["status"] == "CLEAN"
    plain = run(tmp, binary, "sweep")
    assert b"CLEAN" in plain and b"Local tags are not inspected, even when CLEAN." in plain
    advice = b"git log --oneline --tags --not --remotes"
    assert b"j departure checks them." in plain and b"private-tag" not in plain
    departure = json.loads(run(peer, binary, "departure", "--json", code=1))
    assert {c["id"]: c["status"] for c in departure["checks"]}["tags"] == "WARNING"
    assert b"tagged only" in run(peer, *advice.decode().split())
    run(peer, "git", "tag", "-d", "private-tag")
    run(peer, "git", "tag", "cached")
    assert run(peer, *advice.decode().split()) == b""
    run(peer, "git", "tag", "-d", "cached")
    assert run(peer, *advice.decode().split()) == b""
    assert b"Local tags are not inspected." in run(tmp, binary, "sweep", "--help")
    run(peer, "git", "commit", "--allow-empty", "-m", "local")
    (peer / "local file").touch()
    row = sweep(1)[0]
    assert row["changed"] and row["current"]["untracked"] == 1
    assert row["cached_upstream"] == {"ahead": 1, "behind": 0}
    plain = run(tmp, binary, "sweep", code=1)
    assert b"secret-note" not in plain
    assert b"j resume N --changes" in plain and b"j pause --keep-note" in plain
    resumed = run(tmp, binary, "resume", "1")
    assert b"Inspect  j resume 1 --changes\n" in resumed
    assert b"Record   j pause --keep-note from that checkout" in resumed
    assert b"j resume 1 --changes" not in run(tmp, binary, "resume", "--json")
    # An invented parent must not hide the unpushed commit.
    grafts = peer / ".git/info/grafts"
    commits = run(peer, "git", "rev-parse", "origin/main", "HEAD").split()
    grafts.write_bytes(b" ".join(commits) + b"\n" + commits[1] + b"\n")
    again = sweep(1)[0]
    # current.saved is the time of each observation.
    again["current"]["saved"] = row["current"]["saved"]
    assert again == row
    grafts.unlink()
    assert b"secret-note" not in run(tmp, binary, "sweep", code=1)

    # Cached counts require the complete bounded Git record: <uint>\t<uint>\n.
    real_git = shutil.which("git", path=env["PATH"])
    assert real_git
    shim_dir = tmp / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "import sys\n"
        "if 'rev-list' in sys.argv and '--count' in sys.argv:\n"
        "    replies = {\n"
        "        'exact': b'0\\t0\\n',\n"
        "        'no_lf': b'0\\t0',\n"
        "        'suffix': b'0\\t0PRIVATE_COUNT_MARKER\\n',\n"
        "        'nul': b'0\\t0\\0PRIVATE_COUNT_MARKER\\n',\n"
        "        'separator': b'0 0\\n',\n"
        "        'overflow': b'999999999999999999999999\\t0\\n',\n"
        "    }\n"
        "    os.write(1, replies[os.environ['COUNT_VARIANT']])\n"
        "    raise SystemExit(0)\n"
        "if 'status' in sys.argv and 'STATUS_VARIANT' in os.environ:\n"
        "    replies = {\n"
        "        'exact': b'?? ok\\0',\n"
        "        'unterminated': b'?? ok\\0?? a',\n"
        "        'short': b'?? ok\\0?? \\0?? b\\0',\n"
        "        'separator': b'?? ok\\0??xa\\0',\n"
        "    }\n"
        "    os.write(1, replies[os.environ['STATUS_VARIANT']])\n"
        "    raise SystemExit(0)\n"
        "real = os.environ['REAL_GIT']\n"
        "os.execv(real, [real, *sys.argv[1:]])\n"
    )
    shim.chmod(0o700)
    env["REAL_GIT"] = real_git
    original_path = env["PATH"]
    env["PATH"] = str(shim_dir) + os.pathsep + original_path

    def fixture_files():
        return {p.relative_to(tmp): p.read_bytes() for p in tmp.rglob("*") if p.is_file()}

    env["COUNT_VARIANT"] = "exact"
    assert sweep(1)[0]["cached_upstream"] == {"ahead": 0, "behind": 0}
    before_malformed = fixture_files()
    for variant in ("no_lf", "suffix", "nul", "separator", "overflow"):
        env["COUNT_VARIANT"] = variant
        assert sweep(2)[0]["cached_upstream"] is None
        assert fixture_files() == before_malformed

    # A malformed status record discards all counts, even after a valid record.
    env["COUNT_VARIANT"] = "exact"
    env["STATUS_VARIANT"] = "exact"
    assert sweep(1)[0]["current"]["untracked"] == 1
    for variant in ("unterminated", "short", "separator"):
        env["STATUS_VARIANT"] = variant
        row_bad = sweep(2)[0]
        assert row_bad["status"] == "UNKNOWN" and row_bad["cached_upstream"] is not None
        assert [row_bad["current"][key] for key in ("staged", "modified", "untracked")] == [-1] * 3
        assert fixture_files() == before_malformed
    env.pop("STATUS_VARIANT")
    env.pop("COUNT_VARIANT")
    env.pop("REAL_GIT")
    env["PATH"] = original_path

    def plain(cause):
        out = run(tmp, binary, "sweep", code=2)
        assert cause in out, out
        assert b"PRIVATE" not in out and b"secret-note" not in out

    run(peer, "git", "switch", "--detach")
    plain(b"upstream unknown (detached HEAD)")
    run(peer, "git", "switch", "main")
    run(peer, "git", "branch", "--unset-upstream")
    plain(b"upstream unknown (no cached remote upstream)")
    run(peer, "git", "branch", "--set-upstream-to=origin/main")
    head = run(peer, "git", "rev-parse", "HEAD~1")
    (peer / ".git/shallow").write_bytes(head)
    plain(b"upstream unknown (shallow history)")
    (peer / ".git/shallow").unlink()
    (peer / ".git/info/attributes").write_text("* filter=PRIVATE\n")
    run(peer, "git", "config", "filter.PRIVATE.clean", "false")
    plain(b"changes unknown (Git filters block the scan, run git status if you trust the filter)")
    assert sweep(2)[0]["current"]["staged"] == -1
    run(peer, "git", "config", "--unset", "filter.PRIVATE.clean")

    run(repo, binary, "pause")
    both = sweep(2)
    assert both[0]["status"] == "UNKNOWN" and both[1]["number"] == 2
    assert both[1]["status"] == "REVIEW" and both[1]["saved"] == row["saved"]
    run(repo, "git", "branch", "local")
    run(repo, "git", "branch", "--set-upstream-to=local")
    assert sweep(2)[0]["cached_upstream"] is None
    repo.rename(tmp / "moved")
    repo.symlink_to(peer)
    row = sweep(2)[0]
    assert row["current"] is None and row["operation"] is None

    def counted(code, status, staged, modified, untracked):
        before = fixture_files()
        row = sweep(code)[0]
        assert row["status"] == status and [row["current"][key] for key in (
            "staged", "modified", "untracked")] == [staged, modified, untracked], row
        assert fixture_files() == before

    # Index flags and submodule pointers through the pinned worktree directory.
    run(tmp, binary, "forget", "--all")
    flagged = tmp / "flagged"
    run(tmp, "git", "clone", tmp / "disconnected", flagged)
    for name in ("top", "outside/file"):
        (flagged / name).parent.mkdir(exist_ok=True)
        (flagged / name).write_text("base\n")
    run(flagged, "git", "init", "module")
    run(flagged / "module", "git", "commit", "--allow-empty", "-m", "base")
    run(flagged / "module", "git", "remote", "add", "origin", "https://example.invalid/module")
    run(flagged / "module", "git", "update-ref", "refs/remotes/origin/main", "HEAD")
    (flagged / ".gitmodules").write_text('[submodule "module"]\n\tpath = module\n\turl = https://example.invalid/module\n')
    run(flagged, "git", "add", ".")
    run(flagged, "git", "commit", "-m", "files")
    run(flagged, "git", "-c", "maintenance.auto=false", "push")
    run(flagged, binary, "pause")
    (flagged / "module/draft").touch()
    counted(0, "CLEAN", 0, 0, 0)
    run(flagged, "git", "update-index", "--assume-unchanged", "top")
    (flagged / "top").write_text("draft\n")
    counted(2, "UNKNOWN", -1, -1, -1)
    run(flagged, "git", "update-index", "--no-assume-unchanged", "top")
    run(flagged, "git", "update-index", "--skip-worktree", "top")
    counted(1, "REVIEW", 0, 1, 0)
    (flagged / "top").unlink()
    counted(2, "UNKNOWN", -1, -1, -1)
    run(flagged, "git", "update-index", "--no-skip-worktree", "top")
    run(flagged, "git", "restore", "top")
    run(flagged, "git", "sparse-checkout", "set", "--cone")
    assert not (flagged / "outside/file").exists()
    counted(0, "CLEAN", 0, 0, 0)
    run(flagged / "module", "git", "commit", "--allow-empty", "-m", "advance")
    counted(1, "REVIEW", 0, 1, 0)
    run(flagged, "git", "add", "module")
    counted(1, "REVIEW", 1, 0, 0)

    # An embedded repository leaves only a link in the outer index.
    run(tmp, binary, "forget", "--all")
    outer, published = tmp/"outer", tmp/"published"
    run(tmp, "git", "init", "-b", "main", outer)
    run(outer, "git", "commit", "--allow-empty", "-m", "baseline")
    run(tmp, "git", "init", "--bare", published)
    run(outer, "git", "remote", "add", "origin", published)
    run(outer, "git", "push", "-u", "origin", "main")
    run(outer, binary, "pause")
    assert sweep(0)[0]["status"] == "CLEAN"
    run(outer, "git", "init", "-b", "main", "inner-marker")
    run(outer / "inner-marker", "git", "commit", "--allow-empty", "-m", "inner work")
    run(outer / "inner-marker", "git", "remote", "add", "origin", "https://example.invalid/inner")
    run(outer / "inner-marker", "git", "update-ref", "refs/remotes/origin/main", "HEAD")
    run(outer, "git", "add", "inner-marker")
    row = sweep(1)[0]
    assert row["status"] == "REVIEW" and row["embedded_repos"] is True
    run(outer, "git", "commit", "-m", "outer work")
    run(outer, "git", "push")
    run(outer, binary, "pause")
    row = sweep(1)[0]
    assert row["status"] == "REVIEW" and row["embedded_repos"] is True
    assert not row["changed"] and row["cached_upstream"] == {"ahead": 0, "behind": 0}
    plain = run(tmp, binary, "sweep", code=1)
    assert b"embedded repository" in plain and b"inner-marker" not in plain
    for text, code, status, embedded in (
            ("[submodule \"lib\"]\n\tpath = inner-marker\n", 1, "REVIEW", True),
            ("[submodule \"lib\"]\n\tpath = inner-marker\n\turl = https://example.invalid/inner\n", 0, "CLEAN", False),
            ("[broken\n", 2, "UNKNOWN", None)):
        (outer / ".gitmodules").write_text(text)
        run(outer, "git", "add", ".gitmodules")
        run(outer, "git", "commit", "-m", "declaration")
        run(outer, "git", "push")
        run(outer, binary, "pause")
        row = sweep(code)[0]
        assert row["status"] == status and row["embedded_repos"] is embedded
        assert row["local_submodules"] is (None if embedded is None else False)
        assert row["reason"] == ("query_failed" if code == 2 else None), row

    def lead(url):
        (outer / ".gitmodules").write_text(
            f'[submodule "lib"]\n\tpath = inner-marker\n\turl = {url}\n')
        run(outer, "git", "add", ".gitmodules")
        run(outer, "git", "commit", "-m", "declaration")
        run(outer, "git", "push")
        run(outer, binary, "pause")

    lead("/srv/url-marker")
    row = sweep(1)[0]
    assert row["status"] == "REVIEW" and not row["embedded_repos"], row
    assert row["local_submodules"] is True and row["reason"] is None, row
    plain = run(tmp, binary, "sweep", code=1)
    assert b"   submodule url only works here   " in plain and b"url-marker" not in plain
    lead("../url-marker")
    assert sweep(1)[0]["local_submodules"] is True
    run(outer, "git", "config", "remote.origin.url", "https://example.invalid/outer")
    row = sweep(0)[0]
    assert row["status"] == "CLEAN" and row["local_submodules"] is False
    run(outer, "git", "remote", "add", "disk", published)
    row = sweep(2)[0]
    assert row["status"] == "UNKNOWN" and row["local_submodules"] is None
    assert row["reason"] == "submodule_address", row
    assert b"submodule address unknown" in run(tmp, binary, "sweep", code=2)
    run(outer, "git", "remote", "remove", "disk")
    run(outer, "git", "config", "remote.origin.url", published)

    # A sparse index hides the link in a collapsed directory. Finding it must not
    # expand the index, because Git would then write tree objects.
    run(outer, "git", "rm", "--quiet", "--cached", "inner-marker", ".gitmodules")
    (outer / "inner-marker").rename(tmp / "moved-inner")
    (outer / ".gitmodules").unlink()
    for name in ("nested/file", "out/file"):
        (outer / name).parent.mkdir()
        (outer / name).touch()
    run(outer, "git", "add", ".")
    run(outer, "git", "commit", "-m", "directories")
    head = run(outer, "git", "rev-parse", "HEAD").decode().strip()
    run(outer, "git", "update-index", "--add", "--cacheinfo", f"160000,{head},out/link")
    run(outer, "git", "commit", "-m", "link")
    run(outer, "git", "push")
    run(outer, "git", "reset", "--hard", "HEAD~")
    run(outer, "git", "sparse-checkout", "set", "--cone", "--sparse-index", "nested")
    run(outer, "git", "merge", "--ff-only", "origin/main")
    run(outer, binary, "pause")
    (outer / "nested/new").touch()
    run(outer, "git", "add", "nested/new")
    assert b"160000" not in run(outer, "git", "ls-files", "--sparse", "--stage")
    before = fixture_files()
    row = sweep(1)[0]
    assert row["embedded_repos"] is True and row["current"]["staged"] == 1, row
    assert fixture_files() == before
    (outer / "out").mkdir()
    (outer / "out/file").write_text("draft\n")
    before = fixture_files()
    row = sweep(2)[0]
    assert row["current"]["staged"] == -1 and row["reason"] == "sparse_files", row
    assert b"changes unknown (files outside the sparse checkout, run git status)" in run(
        tmp, binary, "sweep", code=2)
    run(tmp, binary, "resume", "--changes")
    assert fixture_files() == before
    # The index stays collapsed when only the setting is turned off.
    (outer / "out/file").unlink()
    (outer / "out").rmdir()
    run(outer, "git", "config", "--worktree", "core.sparseCheckout", "false")
    before = fixture_files()
    assert sweep(2)[0]["embedded_repos"] is True
    assert fixture_files() == before
    # A clone limited to one branch caches no other, so the usual advice cannot help.
    server, narrow = tmp / "COUNT-server.git", tmp / "narrow"
    run(tmp, "git", "init", "-q", "--bare", "-b", "main", server)
    source = tmp / "source"
    run(tmp, "git", "clone", "-q", server, source)
    run(source, "git", "commit", "-q", "--allow-empty", "-m", "base")
    run(source, "git", "push", "-q", "origin", "HEAD:main")
    run(tmp, "git", "clone", "-q", "--single-branch", f"file://{server}", narrow)
    run(narrow, "git", "switch", "-q", "-c", "hidden-name")
    run(narrow, "git", "push", "-q", "-u", "origin", "hidden-name")
    run(narrow, binary, "pause", "secret-note")
    fetched = run(narrow, "git", "config", "remote.origin.fetch").decode().strip()

    def limited(text, command):
        row = sweep(2)[0]
        assert row["status"] == "UNKNOWN" and row["reason"] == "no_cached_upstream", row
        out = run(tmp, binary, "sweep", code=2)
        assert text in out and out.count(command) == 1, out
        assert b"COUNT-server" not in out and b"secret-note" not in out, out

    limited(b"upstream unknown (upstream left out by the fetch settings)",
            b"git remote set-branches --add REMOTE BRANCH, then git fetch REMOTE. "
            b"BRANCH is the name on the server.")
    run(narrow, "git", "config", "--unset-all", "remote.origin.fetch")
    limited(b"upstream unknown (remote without fetch settings)",
            b"git config remote.REMOTE.fetch")
    run(narrow, "git", "config", "remote.origin.fetch", fetched)
    run(narrow, "git", "remote", "set-branches", "--add", "origin", "hidden-name")
    run(narrow, "git", "fetch", "-q", "origin")
    # A push writes the cached copy of an excluded branch, but no fetch updates it.
    run(narrow, "git", "remote", "set-branches", "origin", "*")
    run(narrow, "git", "config", "--add", "remote.origin.fetch", "^refs/heads/hidden-*")
    run(server, "git", "branch", "-D", "hidden-name")
    run(narrow, "git", "fetch", "-q", "--prune", "origin")
    limited(b"upstream unknown (upstream left out by a negative fetch refspec)",
            b"git config --unset-all --fixed-value remote.REMOTE.fetch 'VALUE'")
    run(narrow, "git", "config", "--unset-all", "--fixed-value", "remote.origin.fetch",
        "^refs/heads/hidden-*")
    run(narrow, "git", "push", "-q", "origin", "hidden-name")
    # Fetched, but not to refs/remotes, so nothing is cached.
    run(narrow, "git", "config", "remote.origin.fetch", "+refs/heads/*:refs/heads/*")
    limited(b"upstream unknown (fetch settings write nothing below refs/remotes)",
            b"git config --replace-all remote.REMOTE.fetch")
    run(narrow, "git", "config", "remote.origin.mirror", "true")
    limited(b"upstream unknown (fetch settings write nothing below refs/remotes)",
            b"Run git config remote.REMOTE.mirror false, then")
    run(narrow, "git", "config", "remote.origin.mirror", "false")
    run(narrow, "git", "config", "--replace-all", "remote.origin.fetch",
        "+refs/heads/*:refs/remotes/origin/*")
    run(narrow, "git", "fetch", "-q", "origin")
    run(narrow, "git", "config", "--add", "remote.origin.fetch", "^refs/heads/other")
    raw = run(tmp, binary, "sweep", "--json", code=2)  # The other project stays unknown.
    row = json.loads(raw)["projects"][0]
    assert row["status"] == "CLEAN" and row["cached_upstream"] == {"ahead": 0, "behind": 0}, row
    # A full history can have lost older projects. Nothing records whether it did.
    env["XDG_STATE_HOME"] = str(tmp / "full-state")
    server = tmp / "full.git"
    run(tmp, "git", "clone", "-q", "--bare", source, server)
    saved = [tmp / f"full-{number:02}" for number in range(33)]
    for clone in saved:
        run(tmp, "git", "clone", "-q", server, clone)
    (saved[0] / "unsaved").touch()
    notice = (b"Limit of 32 projects reached: older ones may have been dropped and are not "
              b"checked. Run j departure in their folder.\n")
    members = {"schema", "offline", "projects", "state_exists", "exit_code"}
    for count, clone in enumerate(saved, 1):
        run(clone, binary, "pause")
        if count < 31:
            continue
        listed = run(tmp, binary, "sweep", code=int(count < 33)).splitlines(keepends=True)
        rows = min(count, 32)
        assert all(b"  j resume " in line for line in listed[1:rows + 1]), listed
        assert b"  j resume " not in listed[rows + 1], listed
        assert (listed[rows + 1] == notice) == (count >= 32), listed
        assert listed.count(notice) == int(count >= 32), listed
        # The warning about possibly dropped sessions survives even if no rows remain.
        alerts = run(tmp, binary, "sweep", "--alerts", code=int(count < 33))
        assert (notice in alerts) == (count >= 32), alerts
        assert (no_alerts in alerts) == (count == 33), alerts
        # The number of projects tells a script the same.
        report = json.loads(run(tmp, binary, "sweep", "--json", code=int(count < 33)))
        assert set(report) == members and len(report["projects"]) == rows, report
    run(tmp, binary, "forget", "1")
    assert notice not in run(tmp, binary, "sweep").splitlines(keepends=True)
    del env["XDG_STATE_HOME"]
    # Projects with the same folder name show the end of the path that differs.
    env["XDG_STATE_HOME"] = str(tmp / "names-state")
    # Two of them also share the folder above.
    names = ("same/team/api", "same/labs/api", "same/deep/labs/api", "same/myapi")
    for name in names:
        run(tmp, "git", "clone", "-q", server, tmp / name)
        run(tmp / name, binary, "pause")
    (tmp / names[1] / "draft").touch()

    def shown():
        return re.findall(r"^\w+ +j resume \d+ +(\S+)   ",
                          run(tmp, binary, "sweep", code=1).decode(), re.M)

    assert shown() == ["myapi", "deep/labs/api", "same/labs/api", "team/api"]
    rows = json.loads(run(tmp, binary, "sweep", "--json", code=1))["projects"]
    assert [row["saved"]["root"] for row in rows] == [str(tmp / name) for name in names[::-1]]
    assert all(set(row) == set(rows[0]) and "name" not in row for row in rows), rows[0]
    # A missing worktree still counts, because its entry is listed too.
    (tmp / names[2]).rename(tmp / "same/away")
    lines = run(tmp, binary, "sweep", code=2)
    assert b"   deep/labs/api   worktree unavailable\n" in lines, lines
    # Filtering never changes name disambiguation, ordering or the original
    # session numbers, even with clean rows on either side of the alerts.
    before = fixture_files()
    def stable_json():
        report = json.loads(run(tmp, binary, "sweep", "--json", code=2))
        # current.saved is the time of each inspection, not the saved pause.
        for row in report["projects"]:
            if row["current"] is not None:
                assert isinstance(row["current"].pop("saved"), int)
        return report

    full_json = stable_json()
    filtered = run(tmp, binary, "sweep", "--alerts", code=2)
    assert filtered == b"".join(line for line in lines.splitlines(keepends=True)
                                if not line.startswith(b"CLEAN ")), filtered
    assert re.findall(rb"^\w+ +j resume (\d+)", filtered, re.M) == [b"2", b"3"], filtered
    assert b"UNKNOWN" in filtered and b"REVIEW" in filtered and no_alerts not in filtered
    assert b"secret-note" not in filtered
    assert run(tmp, binary, "sweep", code=2) == lines
    assert stable_json() == full_json
    assert fixture_files() == before
    run(tmp, binary, "forget", "2")
    assert shown() == ["myapi", "labs/api", "team/api"]
    run(tmp, binary, "forget", "3")
    assert shown() == ["myapi", "api"]
    run(tmp, binary, "forget", "--all")
    assert sweep(0) == []
    empty = run(tmp, binary, "sweep")
    assert b"Nothing to inspect." in empty and no_alerts not in empty
    assert run(tmp, binary, "sweep", "--alerts") == empty
    del env["XDG_STATE_HOME"]
    print("ok sweep clean, offline edits, unknown upstream, replaced root, embedded repository "
          "and note privacy")
