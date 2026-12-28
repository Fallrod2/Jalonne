# JSON codes in schema 1

A failed `--json` command names its cause with a short code. Match the code in scripts. Messages are for people and their wording can change.

`error_code` is present in every failure object from `pause`, `recent`, `resume`, `resume --changes`, `scan`, `find` and `sweep`, and in the dashboard object when the saved history cannot be read. Successful objects do not have it. Neither does a complete report that only shows something missing, such as `resume` with a null `current` or `find` without a match.

```json
{"schema":1,"error":"Cannot save private history. No space left, or a disk quota or file size limit was reached.","error_code":"no_space"}
```

Each row of `sweep --json` has a `reason`. It is null unless the status is UNKNOWN, and otherwise a code from the same list. When several causes apply, it names the first of these: the worktree itself, an unavailable object store, unknown changes, a submodule folder without a usable `.git` or a readable commit, unknown upstream counts, an unclear submodule address, submodule commits that were not compared, an unknown operation, upstream address, embedded repository or submodule folder (`query_failed`). The plain report names the same causes in words.

`pause --json` and ordinary `resume --json` have a [`changes_reason`](../workspace.md#automation). It is null unless the changes could not be counted, and otherwise one of the codes that sweep gives for unknown changes: `git_filters`, `index_flags`, `sparse_files`, `changes_unknown` or `changed_during_inspection`.

**Scripts must accept codes that are not in this list.** A later version can add one, even for a case that is `other` today. Treat an unknown code like `other`. A listed code is never renamed, removed or given another meaning. Check the exit status first: a code never changes it.

| Code | Meaning | What to do |
| --- | --- | --- |
| `saved_unconfirmed` | The new entry replaced the old one, but may not survive a power loss. | Do not treat the pause as lost. Check `j recent` before retrying. |
| `no_space` | No space left, or a disk quota or file size limit was reached. | Free space or raise the limit, then retry. |
| `no_locks` | The filesystem of the state directory does not support file locks, so Jalonne writes nothing there. | [Set `XDG_STATE_HOME`](../workspace.md#when-storage-fails) to a directory on a local disk. |
| `history_busy` | Another process kept the history lock for 10 seconds. | [Retry later](../workspace.md#waiting-for-another-writer). |
| `history_damaged` | The saved history is damaged or in an unknown format. | [Recover it](../workspace.md#recover-damaged-history). |
| `index_damaged` | The project index is damaged. | Run `j scan --clear`, then scan again. |
| `state_unsafe` | The state directory or one of its files has an unsafe owner, mode, type or link, or cannot be written. | [Check the storage rules](../workspace.md#when-storage-fails). |
| `state_location` | `HOME` and `XDG_STATE_HOME` give no usable location, or the state directory is inside the worktree or scan root. | Set `XDG_STATE_HOME` to an absolute directory outside it. |
| `git_override` | An inherited Git variable could select another repository. | Unset the variable that the message names. See [Git overrides](../privacy.md#saved-sessions). |
| `no_unique_project` | No saved project has this number or name, or several match the name. The exit status is 1. | Choose from `j recent`. |
| `worktree_unavailable` | The saved worktree is missing, moved or cannot be opened. For `pause` and `resume --changes`, also when the current branch or commit cannot be read, when Git refuses the worktree, or when Git is missing, older than 2.45 or cannot start. | Check the path and run `git status` there. If the current branch or commit cannot be read, run `git fsck` in that checkout. If the message names Git 2.45 or says that Git cannot start, run `j doctor`. |
| `changed_during_inspection` | The worktree, its repository, its HEAD or its files changed or became unavailable while the command ran. | Run the command again. |
| `git_filters` | Configured Git filters prevent a passive scan, so the changes were not counted. | If you trust the filter, run `git status` there. |
| `index_flags` | An index flag may hide an edit, so the changes were not counted. | Review `git ls-files -v :/` there. |
| `sparse_files` | Staged changes and files outside the sparse checkout prevent a passive scan. | Run `git status` there. |
| `changes_unknown` | The scan for local changes failed or timed out, or a filter is configured and the list of paths to check for it exceeds 8 MiB. | Run `git status` there, in the second case only if you trust your filters. After a timeout, raise the [Git time limit](../commands.md#git-time-limit). |
| `submodule_unusable` | A [submodule folder](../departure.md#submodule-folders-without-a-usable-git) holds files but no usable `.git`, so Git never compares them. For `pause`, the command started inside it. | Copy the folder before any repair. |
| `submodule_no_commit` | A submodule repository has [no commit that Git can read](../departure.md#submodule-repositories-without-a-commit), so Git reports no change for it. | Run `git log -1` in each submodule. Copy the folder before any repair. |
| `submodule_address` | A `../` submodule url leads to this machine or elsewhere depending on the remote, or the remotes cannot be read. | Review the url with `git remote -v` and `.gitmodules`. |
| `submodule_not_compared` | A submodule is shallow or has no cached remote branch, so the [commit recorded for it](../departure.md#submodule-commits-that-others-cannot-fetch) was not compared. | Run `git fetch` inside each submodule, or `git fetch --unshallow` in a shallow one. |
| `no_commit` | The current branch has no commit yet, or had none at pause. | Commit, then pause again. |
| `saved_commit_missing` | For `resume --changes`, the commit saved at pause is not in this checkout. A new clone, a shallow clone that starts later, or a rebase or an amend followed by garbage collection can cause this. | Look for the earlier checkout or a backup before you record a new pause. |
| `commit_unreadable` | During `sweep`, HEAD resolves to an object ID but Git cannot read it as a commit. | Run `git fsck` in that checkout. |
| `detached_head` | HEAD names no branch, so there is no upstream to compare. | Switch to a branch. |
| `shallow_history` | The clone is shallow, so ahead and behind counts would be unreliable. | Run `git fetch --unshallow`. |
| `objects_unavailable` | The clone [borrows history](../departure.md#borrowed-history) from an object store that is unavailable, so its commits may be unreadable. | Run `j doctor` there. Restore the store before you copy or delete the clone. |
| `no_cached_upstream` | The branch has no remote upstream, the remote-tracking ref of its upstream is not in this clone, a negative fetch refspec keeps that ref from being updated, that ref was updated by fast-import, or it may be only a [local rewrite](../departure.md#rewritten-history). | Run `git fetch`, or set an upstream with `git branch --set-upstream-to`. If neither helps, [the clone does not fetch that branch](../departure.md#branches-that-a-clone-does-not-cache). |
| `query_failed` | A Git query or file check failed, timed out or gave an unusable reply. This includes a Git that was killed or could not start, and a list of changed paths over 1 MiB; the message then names a `git diff --dirstat=files` command with the short commit IDs. For `sweep`, also when Git is missing, older than 2.45 or cannot start. | Run the command again, then try `git status` there and `j doctor`. |
| `other` | No more specific cause was established. | Read the message. `scan`, `find` and `sweep` print it on standard error. |

After a failed `pause`, only `saved_unconfirmed` means that the entry was saved. `other` does not settle it, so check `j recent`. With any other listed code, the saved history did not change.

A code is a constant of the program. It never contains a path, a note, a project name or the value of a variable.

`departure`, `receipt`, `doctor` and `spec check` have no `error_code`. They report problems as entries in `checks`, each with an `id` and a `status`. Invalid usage returns 64 with empty stdout for every command.

## Why the list is short

A code exists when a script would react differently to it. Everything else is `other`, and the message says more. Turning `other` into a specific code later is compatible because scripts treat unknown codes like `other`. Splitting or renaming a listed code would not be.
