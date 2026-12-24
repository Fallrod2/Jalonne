# What could I leave behind?

Run `j sweep` before changing computers. It visits only projects you explicitly paused. The search index is separate. A scan of thousands of directories never grants permission to run Git in those directories.

Each row links the project to its session number. Use `j resume N` to see the last note. In that checkout use `j departure` for other local branches, conflicts, stashes and worktrees. From elsewhere use [`j departure --project NAME`](departure.md) for a unique saved name. Use `j receipt` for a live comparison after checking the target.

| Result | Scope |
| --- | --- |
| CLEAN | The current branch and commit agree with the snapshot, the passive worktree check is clean and Git reports a match with a cached remote-tracking ref. |
| REVIEW | Edits, a changed branch or revision, or a difference from the cached upstream needs attention. |
| UNKNOWN | A saved directory, Git evidence or a safe worktree scan is unavailable. This takes precedence over review. |

When a row says `revision changed`, the plain report adds two next steps. `j resume N --changes` lists the committed paths since the pause. `j pause --keep-note`, run from that checkout, records the new branch and commit and keeps the note. JSON output and exit codes are the same with or without these lines.

Run only when you trust the saved paths and their Git metadata. Jalonne opens each worktree once and runs its Git checks from that pinned directory. If the saved path or `.git` marker remains moved, replaced or absent at the final identity check, the row is UNKNOWN rather than CLEAN and shows nothing observed during the change. A `.git` that is a [symbolic link](workspace.md#resume-by-project) is inspected, and replacing the link or its target has the same effect. This covers a replacement during the sweep only. A checkout [replaced at the same path since the pause](workspace.md#checkout-replaced-after-a-pause) is accepted and can be CLEAN, even if the earlier one held unsaved work. The scan is sequential and bounded to 32 entries. No network verification, uploads, state updates or file transfers occur. Local caches can be stale. A CLEAN row compares against the cached upstream. Your configured push destination can be [different](departure.md) or even lack that branch. Ignored files, submodule contents, stashes and other branches are outside this command. Empty history returns 0 with no observations.

`j sweep --json` returns schema 1 with an ordered projects array, offline and exit_code. Rows carry number, status, saved metadata, current metadata or null, changed and cached_upstream. The snapshots omit notes but include absolute paths. Changed compares the branch and commit only. Cached counts require one complete `<ahead>\t<behind>\n` Git record. A malformed or truncated reply is not relayed and leaves the cache null, without changing the schema. A null result means insufficient evidence. State failure returns 2 with projects set to null and retains `offline: true`. Exit codes are 0 for no alerts, 1 for review, 2 for incomplete and 64 for usage.

## Interactive review

From the main list in `j -i`, press **s** when you trust the saved worktrees. Jalonne checks the dashboard's current list in order with the same pinned-worktree inspection as the standalone command. Progress shows the active project. Escape cancels a running sweep, discards partial results and returns to the list. A blocking filesystem call can delay cancellation.

![Offline review of a project with local edits, a matching cached branch and a project without tracking](demo/sweep.svg)

The colored bar shows the distribution of review, unknown and clean states. Counts include all checked sessions even while filtering. With color disabled the bar uses ! for review, ? for unknown and a dash for clean. The list retains original session numbers. Projects with the same folder name show a distinguishing path suffix, as on the dashboard. The counter at the top follows the visible selection. The observation column highlights one reason. Inspect the panel below it for additional evidence.

| Key | Action |
| --- | --- |
| ↑ / ↓ or k / j | Move through results and pages without running Git again. |
| f | Hide clean entries or restore the complete list. |
| Enter | Show or hide the selected saved note and path. Long text ends in a tilde, except the path, which keeps its end and starts with one. |
| r | Recheck the same set of worktrees and hide the note. To include newly saved sessions, refresh the main screen first. |
| Esc | Hide a note, cancel a scan or return to the dashboard. |
| q | Exit and restore the terminal. |

**IN REPO** suggests a command for the selected checkout. Jalonne never runs the suggestion, changes directories or contacts a server from this view. Review the intended destination before requesting a live receipt. A saved session number can change if another process updates history. Verify it with `j recent`.

Use `j sweep --json` for scripts. The interactive dashboard exits normally when you quit regardless of the alerts you saw.
