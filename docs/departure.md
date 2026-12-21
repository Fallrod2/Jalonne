# Before switching machines

Run `j departure` from a trusted worktree to find work you might leave behind. It runs offline, never fetches or pushes, and transfers no files. The check covers this Git repository only. Repeat it in each project you intend to resume elsewhere.

- Review staged edits, modifications, untracked files and unresolved index conflicts with `git status`. A path with both staged and unstaged edits contributes to both counts. When external filters prevent a passive scan, the affected counts are unknown.
- Compare the current branch and all other local branches with their **cached** remote-tracking refs. Ahead and divergent tips can represent work missing from another machine. Behind tips indicate a newer cached history. Inspect individual branches with `git branch -vv`.
- Check `git stash list` for saved changes and `git worktree list` for other checkouts. Run the command separately in those checkouts. Their working files are outside this scan.
- If the intended submission target matters, confirm its address and use `j receipt` for a live comparison. A cached match can be stale even with a clean worktree. It can also refer to a different destination. For example, a branch can track origin while `branch.<name>.pushRemote` selects a fork. Review `remote.pushDefault` and any separate push URLs as well.

Detached or unborn HEAD, branches without usable remote-tracking refs, shallow history and failed queries leave evidence incomplete. Ignored files, submodule contents, tags, reflogs and machine-specific dependencies are outside scope. A clean result cannot confirm that another machine has your work.

## Automation

`j departure --json` uses schema 1 with an ordered checks array and exit_code. The live_remote check is always SKIPPED. Reports omit paths, ref names, messages, credentials and URLs. The plain report is also suitable for a pipe.

| Exit | Meaning |
| --- | --- |
| 0 | No local alerts in the inspected scope |
| 1 | Review local changes, conflicts, branches, stashes or other checkouts |
| 2 | Evidence incomplete, possibly alongside other alerts |
| 64 | Invalid arguments |

Run `python3 -B tests/departure.py ./j` after building to exercise disposable repositories, including a disconnected remote, a divergent history and a merge conflict seen from a nested directory.
