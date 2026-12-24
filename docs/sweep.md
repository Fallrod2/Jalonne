# What could I leave behind?

Run `j sweep` before changing computers. It visits only projects you explicitly paused. The search index is separate. A scan of thousands of directories never grants permission to run Git in those directories.

Each row links the project to its session number. Use `j resume N` to see the last note. In that checkout use `j departure` for other local branches, conflicts, stashes and worktrees. From elsewhere use [`j departure --project NAME`](departure.md) for a unique saved name. Use `j receipt` for a live comparison after checking the target.

Sweep does not inspect local tags, in any output or in the interactive review. A commit made on a detached HEAD and kept only by a tag can exist on this machine alone while its project is CLEAN. In that checkout run `j departure`, whose [tags check](departure.md) counts such tags, then `git log --oneline --tags --not --remotes` to list the commits. Both work offline. The list contains commits reachable from a tag but from no **cached** remote branch. It cannot tell whether a tag was pushed, so a published tag outside every remote branch is listed too. Sweep leaves this out because reading every tag can make it several times slower.

| Result | Scope |
| --- | --- |
| CLEAN | The current branch and commit agree with the snapshot, the passive worktree check is clean, no Git operation is unfinished and Git reports a match with a cached remote-tracking ref. |
| REVIEW | Edits, a changed branch or revision, an unfinished operation, a pending autostash or a difference from the cached upstream needs attention. |
| UNKNOWN | A saved directory, Git evidence or a safe worktree scan is unavailable, Git could not read part of the worktree, or an [index flag](departure.md) could hide an edit. This takes precedence over review. |

When the worktree is present and HEAD names an object that Git cannot read as a commit, the row says `current commit unreadable`. Run `git fsck` in that checkout. The JSON reason is `commit_unreadable`, and the current snapshot stays null.

When a row says `revision changed`, the plain report adds two next steps. `j resume N --changes` lists the committed paths since the pause. `j pause --keep-note`, run from that checkout, records the new branch and commit and keeps the note. JSON output and exit codes are the same with or without these lines.

A row is also REVIEW when the project contains an [embedded Git repository](departure.md#embedded-git-repositories) recorded without its files and without a usable `.gitmodules` entry. If the index or the recorded `.gitmodules` cannot be read, the row is UNKNOWN. In JSON, each row has embedded_repos set to true, false or null when unavailable. No path is reported. A declared submodule whose url [leads to this machine](departure.md#submodules-on-this-machine) also makes the row REVIEW, and UNKNOWN when several remotes leave that open. The local_submodules field has the same three values. The `reason` of the UNKNOWN row is `submodule_address`, unless an earlier cause applies.

A row is UNKNOWN when a [submodule folder without a usable `.git`](departure.md#submodule-folders-without-a-usable-git) holds files, because Git never compares them. In JSON, each row has submodule_files set to true, false or null when unavailable. A null value also makes the row UNKNOWN. The `reason` is `submodule_unusable` for true and `query_failed` for null, unless an earlier cause applies. No path is reported.

An UNKNOWN row in the plain report names what it can establish. `changes unknown` is followed by Git filters (run `j doctor`), index flags that may hide edits, [files outside the sparse checkout](departure.md), files changed during inspection or a failed Git scan. `upstream unknown` may be followed by no local commit, detached HEAD, shallow history, an unavailable [alternate store](departure.md#borrowed-history), no cached remote upstream, a change of HEAD during inspection or a failed Git query. A missing upstream needs a fetch or an upstream setting. A failed query calls for another run. `upstream address unknown` follows known counts when Git cannot say whether the upstream is a local path. When the worktree itself changed or cannot be rechecked, or Git no longer uses its repository after the final scan, the row shows only that reason. The same applies when Git is missing or older than 2.45: `Git 2.45 or newer required, run j doctor`. No cause is shown when none is established. In JSON, `reason` gives one of these causes as a code.

Run only when you trust the saved paths and their Git metadata. Jalonne opens each worktree once and runs its Git checks from that pinned directory. If the saved path or `.git` marker remains moved, replaced or absent at the final identity check, or Git no longer uses that `.git`, the row is UNKNOWN rather than CLEAN and shows nothing observed during the change. A `.git` that is a [symbolic link](workspace.md#resume-by-project) is inspected, and replacing the link or its target has the same effect. So does rewriting a `.git` file, as in a linked worktree, during the inspection. This covers a replacement during the sweep only. A checkout [replaced at the same path since the pause](workspace.md#checkout-replaced-after-a-pause) is accepted and can be CLEAN, even if the earlier one held unsaved work. The scan is sequential and bounded to 32 entries. No network verification, uploads, state updates or file transfers occur. Local caches can be stale. A CLEAN row compares against the cached upstream. A shallow clone can be CLEAN when its commit equals the cached upstream. Otherwise the counts are unavailable and the row is UNKNOWN; [doctor](doctor.md) names the shallow clone. Your configured push destination can be [different](departure.md) or even lack that branch. A changed submodule pointer counts as staged or modified. `upstream is a local path` means that the current branch tracks a path or `file://` remote, so its commits may exist only on this machine. The note does not change the status, because the path can also be a network share or a removable drive. If the address cannot be read, the row is UNKNOWN. [Departure](departure.md) describes the same check. Ignored files, submodule contents, stashes and other branches are outside this command. Unlike `j departure`, sweep does not search other cached remote branches. A pushed branch without an upstream stays UNKNOWN and a branch ahead of its upstream stays REVIEW. Use `j departure --project NAME` to see whether those commits are on a cached remote branch. Empty history returns 0 with no observations, and so does a missing state directory.

Before reporting CLEAN, Jalonne scans the worktree a second time, then rechecks the branch, the commit and the repository. Staged, modified or untracked files found by that final sample make the row UNKNOWN with unknown change counts. Conflicts it finds are still counted. Run the sweep again to review them. The sample costs a few extra Git processes, including one more status scan, for each otherwise clean project. It cannot detect an edit restored before the second scan or made after it. Rows that already need review are not scanned again. The cached upstream counts are read once.

`j sweep --json` returns schema 1 with an ordered projects array, offline, [state_exists](workspace.md#automation) and exit_code. An empty array with state_exists false means that no state directory was found, not that a history was read. Rows carry number, status, saved metadata, current metadata or null, changed, cached_upstream, upstream_local_path, submodule_files, local_submodules and reason. upstream_local_path is true for a path or `file://` remote, false for any other address and null without evidence. It never contains the address. The reason of an UNKNOWN row is a [stable code](specifications/codes.md) such as `no_cached_upstream`, `query_failed` or `worktree_unavailable`, and `other` when no cause was established. It is null for other rows. Accept codes you do not know. The snapshots omit notes but include absolute paths. Changed compares the branch and commit only. A current object also carries `conflicts`, the number of unmerged paths, or -1 when unavailable. Those paths are included in `staged` and `modified` too. The text row and the interactive panel name the conflicts first, even when filters or a failed status scan leave the other counts unknown. Cached counts require one complete `<ahead>\t<behind>\n` Git record. A malformed or truncated reply is not relayed and leaves the cache null, without changing the schema. A null result means insufficient evidence. State failure or an inherited [Git override](privacy.md#saved-sessions) returns 2 with projects set to null, retains `offline: true` and adds an [`error_code`](specifications/codes.md) that tells the causes apart. The message on standard error says which of the two occurred and names one override variable, never its value. Exit codes are 0 for no alerts, 1 for review, 2 for incomplete and 64 for usage.

Each row also has an operation object. Its kind is `none`, `merge`, `cherry-pick`, `revert`, `cherry-pick or revert` (a queued sequence with no current commit), `am` or `rebase`. Its autostash is true while Git holds uncommitted edits [outside the stash list](departure.md). A null operation means insufficient evidence and makes the row UNKNOWN. The plain report adds the same information only when there is something to review.

When sweep cannot start, `--json` prints this object, writes a message to stderr and exits 2. This happens when history cannot be read or when [Git variables](privacy.md#saved-sessions) are refused. For unreadable history, the message names the [same causes](workspace.md#when-storage-fails) as `j recent`, for example damage.

```json
{"schema":1,"offline":true,"projects":null,"exit_code":2,"error_code":"history_damaged"}
```

The [`error_code`](specifications/codes.md) names the cause. There is no `error` field. A null `projects` is not an empty list: nothing was checked. A problem in one project gives an UNKNOWN row instead. Invalid arguments return 64 with an empty stdout.

A project that [borrows history](departure.md#borrowed-history) from an unavailable object store is UNKNOWN and its cached_upstream is null. Run `j doctor` there for the matching check.

## Interactive review

From the main list in `j -i`, press **s** when you trust the saved worktrees. Jalonne checks the dashboard's current list in order with the same pinned-worktree inspection as the standalone command. Progress shows the active project. Escape cancels a running sweep, discards partial results and returns to the list. A blocking filesystem call can delay cancellation.

![Offline review of a project with local edits, a matching cached branch and a project without tracking](demo/sweep.svg)

The colored bar shows the distribution of review, unknown and clean states. Counts include all checked sessions even while filtering. With color disabled the bar uses ! for review, ? for unknown and a dash for clean. The list retains original session numbers. Projects with the same folder name show a distinguishing path suffix, as on the dashboard. The counter at the top follows the visible selection. The observation column highlights one reason. Inspect the panel below it for additional evidence.

| Key | Action |
| --- | --- |
| ↑ / ↓ or k / j | Move through results and pages without running Git again. |
| f | Hide clean entries or restore the complete list. The word ALERTS shows while clean entries are hidden. |
| Enter | Show or hide the selected saved note and path. Long text ends in a tilde, except the path, which keeps its end and starts with one. |
| r | Recheck the same set of worktrees and hide the note. To include newly saved sessions, refresh the main screen first. |
| Esc | Hide a note, cancel a scan or return to the dashboard. |
| q | Exit and restore the terminal. |

**IN REPO** suggests a command for the selected checkout. Jalonne never runs the suggestion, changes directories or contacts a server from this view. Review the intended destination before requesting a live receipt. A saved session number can change if another process updates history. Verify it with `j recent`.

Use `j sweep --json` for scripts. The interactive dashboard exits normally when you quit regardless of the alerts you saw.
