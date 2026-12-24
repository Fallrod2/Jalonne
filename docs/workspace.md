# A local checkpoint for your next session

Run these commands from a trusted clone. A plain pause replaces the previous note, clearing it when you omit the note. Your edits, branch and files stay where they are.

    j pause "Check the last dependency before submitting"
    j recent
    j resume 1

Pause stores one entry per absolute worktree root. Each entry contains the local time of observation as Unix seconds, branch, revision, counts of staged, unstaged and untracked paths, and an optional note up to 1024 bytes. Renames count as delete and add. Pause saves nothing and returns 2 if Git is configured to use a [worktree elsewhere](departure.md) or one that belongs to another repository. Pass a note beginning with a dash after `--`. Never include secrets. Arguments may be visible to local processes or saved in shell history.

A branch without any commit is saved as unborn. If the branch names a commit that Git cannot read, for example because its object is missing or damaged, pause returns 2 and keeps the previous entry, including its note and commit. Until the commit is readable again, resume still shows the saved entry but reports the worktree as unavailable and returns 2. `--path` still prints the root and returns 0, with a warning on stderr, if Git confirms that root and the saved path and `.git` marker still identify it. This lets you open the project and run `git fsck`.

If the surrounding repository [ignores the current directory](departure.md#ignored-directory), the saved entry is that repository, not your directory. Plain output then adds a warning. JSON keeps the same shape and shows the saved root.

## Refresh or pipe a note

Use `j pause --keep-note` from the saved checkout to record the latest branch, commit and edit counts while retaining its note. A first pause with this option saves an empty note. The update uses the same lock as other history changes.

If a tool already produces your next step, send the text through a pipe or redirect a private file from outside the checkout.

    j pause --stdin < "$HOME/next-step.txt"

Jalonne reads until EOF or the input limit. It removes one final LF or CRLF and preserves internal line breaks. The remaining note must be 1 to 1024 bytes and contain no NUL. Empty, oversized or interactive input returns 64. A read error returns 2. Invalid input leaves saved entries unchanged. Choose exactly one note source. Use `j pause -- --stdin` to save the literal word `--stdin`. Keep secrets out of notes and use `--json` only if you intend to print the note.

## Resume by project

Recent lists up to 32 entries in order of last pause, newest first. Saving a 33rd distinct project drops the oldest entry. The list omits notes. Numbers can change after another pause or deletion.

Use a name when the position changes. If you have paused both `team/api` and `labs/api`, the short name `api` is ambiguous. Use a longer suffix or the full saved path.

    j resume --project team/api
    j resume --project team/api --path
    j resume --project=-lab

Matching is exact and case-sensitive, on complete path components. An absolute path must match the entire saved path. Use `--project=NAME` when the name begins with a dash; the value after `=` is always treated as the name, even if it resembles another option. The command consults only saved sessions, including missing directories, and refuses ties before inspecting any worktree. It never uses the scan index. A missing or ambiguous match returns 1 without printing candidate paths or notes. Inspect `j recent` privately to choose a longer suffix.

Resume without a selector opens the most recent session. Resume compares the saved and current revisions and shows the note, even if the directory has moved. Jalonne opens an available saved worktree once for the current snapshot, path lookup and interactive detail, then checks that the saved path and its `.git` marker still identify it. A persistent move, replacement or disappearance makes the current snapshot unavailable; `--path` then prints nothing. The comparison cannot identify different edits with the same counts. It never switches branches, replays commands or changes your shell's directory. To navigate in a POSIX shell, check the result first.

    project=$(j resume 2 --path) && cd -- "$project"

## Forget one saved session

In the 0.6.0 development build, run `j forget --project team/api` to remove one saved session and its note by name. Matching follows the same exact path rules as `resume --project`, including `--project=-lab` for a leading dash. A number after `--project` is a directory name. Use the full saved path to identify a missing directory. No Git command runs, and the checkout and project index stay untouched.

A successful removal returns 0. If the selected position is absent or the project name is absent or ambiguous, saved history stays unchanged and the command returns 1. Exit 2 reports a storage or I/O failure; check `j recent` privately before retrying because a late close failure can occur after the update commits. Forget never changes worktrees. Invalid combinations return 64.

You can still use `j forget 2` to remove one entry by position or `j forget --all` to remove every session. Numbers can change when another process pauses a project.

## Compare committed paths

Pause after committing in a trusted checkout. After further commits or a branch switch, use one of these commands from any directory.

    j resume --changes
    j resume 2 --changes
    j resume --project api --changes --json

The comparison runs from the saved commit to the current local HEAD. It lists added (A), deleted (D), modified (M) and type-changed (T) paths relative to the repository root. Renames appear as a deletion and an addition. A change followed by a revert can leave no difference. Submodule entries are compared by their recorded IDs only.

Zero changed paths means the two committed trees match. You might still have staged or working changes. Run plain `j resume` privately to see the current counts and your note. A new pause, including `j pause --keep-note`, replaces the baseline.

Both commits must be available locally. Run the command from a normal shell. To avoid comparing the wrong repository, all saved worktree inspections refuse [inherited Git overrides](privacy.md#saved-sessions), including those from hooks. The comparison runs from one opened saved-worktree directory and rechecks the saved path and `.git` identity before publishing results. A missing or persistently replaced worktree, a pause before the first commit, a missing object, a detected change of HEAD or a Git reply over 1 MiB makes the comparison unavailable. No partial list is shown. See [exit codes](commands.md#workspace) and [the comparison JSON contract](specifications/changes.md).

## Automation

Pause, ordinary resume and recent accept `--json`. Their version 1 objects contain respectively `session`, `session` with `current` and `changed`, or `sessions`. The current snapshot and recent list omit notes. An empty branch means detached HEAD. An empty head means no commit. Counts are -1 when unavailable, including when an [index flag](privacy.md) could hide an edit. The `current` object also has `conflicts`, the number of unmerged paths. Each of those paths is included in `staged` and in `modified` too. Saved sessions do not store this number, so `session` and `sessions` have no `conflicts` field and `recent` does not show one. Pause and resume text name the conflicts seen at the time of the command. External filters, index flags or a failed status scan leave the other counts at -1, but the conflicts can still be counted from the index. Changed concerns the branch and commit only. When the saved root is unavailable, current and changed are null.

JSON strings keep printable UTF-8 characters as-is. Non-printable Unicode scalars above U+FFFF are escaped as UTF-16 surrogate pairs, so a conforming JSON decoder reconstructs the original scalar. This changes only the escaped representation; the version 1 objects and their fields are unchanged.

Success returns 0 even when the branch changed. Missing history on resume or an unavailable worktree returns 1. Storage or inspection errors return 2. Invalid usage returns 64. Use only on your own trusted clones, including previously saved directories. See [privacy](privacy.md).
