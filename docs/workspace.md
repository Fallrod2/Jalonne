# A local checkpoint for your next session

Run these commands from a trusted clone. The optional note replaces the previous one, including when you omit it. Your edits, branch and files stay where they are.

    j pause "Check the last dependency before submitting"
    j recent
    j resume 1

Pause stores one entry per absolute worktree root. Each entry contains the local time of observation as Unix seconds, branch, revision, counts of staged, unstaged and untracked paths, and an optional note up to 1024 bytes. Renames count as delete and add. Pass a note beginning with a dash after `--`. Never include secrets. Arguments may be visible to local processes or saved in shell history.

Recent lists up to 32 entries in order of last pause, newest first. Saving a 33rd distinct project drops the oldest entry. The list omits notes. Numbers can change after another pause or deletion.

Resume with no number opens the most recent session. Resume compares the saved and current revisions and shows the note, even if the directory has moved. The comparison cannot identify different edits with the same counts. It never switches branches, replays commands or changes your shell's directory. To navigate in a POSIX shell, check the result first.

    project=$(j resume 2 --path) && cd -- "$project"

`j forget 2` removes one entry and `j forget --all` removes all entries. Neither removes project files. Use `j recent` immediately before forgetting an entry to confirm its number.

## Automation

Pause, resume and recent accept `--json`. Their version 1 objects contain respectively `session`, `session` with `current` and `changed`, or `sessions`. The current snapshot and recent list omit notes. An empty branch means detached HEAD. An empty head means no commit. Counts are -1 when unavailable. Changed concerns the branch and commit only. When the saved root is unavailable, current and changed are null.

Success returns 0 even when the branch changed. Missing history on resume or an unavailable worktree returns 1. Storage or inspection errors return 2. Invalid usage returns 64. Use only on your own trusted clones, including previously saved directories. See [privacy](privacy.md).
