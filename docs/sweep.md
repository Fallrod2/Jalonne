# What could I leave behind?

Run `j sweep` before changing computers. It visits only projects you explicitly paused. The search index is separate. A scan of thousands of directories never grants permission to run Git in those directories.

Each row links the project to its session number. Use `j resume N` to see the last note. In that checkout use `j departure` for other local branches, conflicts, stashes and worktrees. Use `j receipt` for a live comparison after checking the target.

| Result | Scope |
| --- | --- |
| CLEAN | The current branch and commit agree with the snapshot, the passive worktree check is clean and Git reports a match with a cached remote-tracking ref. |
| REVIEW | Edits, a changed branch or revision, or a difference from the cached upstream needs attention. |
| UNKNOWN | A saved directory, Git evidence or a safe worktree scan is unavailable. This takes precedence over review. |

Run only when you trust the saved paths and their Git metadata. Folder replacement at the same path can change what is inspected. The scan is sequential and bounded to 32 entries. No network verification, uploads, state updates or file transfers occur. Local caches can be stale. Ignored files, submodule contents, stashes and other branches are outside this command. Empty history returns 0 with no observations.

`j sweep --json` returns schema 1 with an ordered projects array, offline and exit_code. Rows carry number, status, saved metadata, current metadata or null, changed and cached_upstream. The snapshots omit notes but include absolute paths. Changed compares the branch and commit only. A null result means insufficient evidence. State failure returns 2 with projects set to null. Exit codes are 0 for no alerts, 1 for review, 2 for incomplete and 64 for usage.
