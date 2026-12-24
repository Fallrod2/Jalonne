# JSON codes in schema 1

A failed `--json` command names its cause with a short code. Match the code in scripts. Messages are for people and their wording can change.

`error_code` is present in every failure object from `pause`, `recent`, `resume`, `resume --changes`, `scan`, `find` and `sweep`, and in the dashboard object when the saved history cannot be read. Successful objects do not have it. Neither does a complete report that only shows something missing, such as `resume` with a null `current` or `find` without a match.

```json
{"schema":1,"error":"Cannot save private history. No space left, or a disk quota or file size limit was reached.","error_code":"no_space"}
```

**Scripts must accept codes that are not in this list.** A later version can add one, even for a case that is `other` today. Treat an unknown code like `other`. A listed code is never renamed, removed or given another meaning. Check the exit status first: a code never changes it.

| Code | Meaning | What to do |
| --- | --- | --- |
| `saved_unconfirmed` | The new entry replaced the old one, but may not survive a power loss. | Do not treat the pause as lost. Check `j recent` before retrying. |
| `no_space` | No space left, or a disk quota or file size limit was reached. | Free space or raise the limit, then retry. |
| `history_busy` | Another process kept the history lock for 10 seconds. | [Retry later](../workspace.md#waiting-for-another-writer). |
| `history_damaged` | The saved history is damaged or in an unknown format. | [Recover it](../workspace.md#recover-damaged-history). |
| `index_damaged` | The project index is damaged. | Run `j scan --clear`, then scan again. |
| `state_unsafe` | The state directory or one of its files has an unsafe owner, mode, type or link, or cannot be written. | [Check the storage rules](../workspace.md#when-storage-fails). |
| `state_location` | `HOME` and `XDG_STATE_HOME` give no usable location, or the state directory is inside the worktree or scan root. | Set `XDG_STATE_HOME` to an absolute directory outside it. |
| `git_override` | An inherited Git variable could select another repository. | Unset the variable that the message names. See [Git overrides](../privacy.md#saved-sessions). |
| `no_unique_project` | No saved project has this number or name, or several match the name. The exit status is 1. | Choose from `j recent`. |
| `worktree_unavailable` | Git cannot use the worktree: the current one for `pause`, the saved one for `resume --changes`. | Check the path and run `git status` there. |
| `changed_during_inspection` | The worktree or its HEAD changed while the command ran. | Run the command again. |
| `no_commit` | There was no commit yet at pause. | Commit, then pause again. |
| `query_failed` | A Git query or file check failed, timed out or gave an unusable reply. | Run the command again, then try `git status` there. |
| `other` | No more specific cause was established. | Read the message. `scan`, `find` and `sweep` print it on standard error. |

After a failed `pause`, only `saved_unconfirmed` means that the entry was saved. `other` does not settle it, so check `j recent`. With any other listed code, the saved history did not change.

A code is a constant of the program. It never contains a path, a note, a project name or the value of a variable.

`departure`, `receipt`, `doctor` and `spec check` have no `error_code`. They report problems as entries in `checks`, each with an `id` and a `status`. Invalid usage returns 64 with empty stdout for every command.

## Why the list is short

A code exists when a script would react differently to it. Everything else is `other`, and the message says more. Turning `other` into a specific code later is compatible because scripts treat unknown codes like `other`. Splitting or renaming a listed code would not be.
