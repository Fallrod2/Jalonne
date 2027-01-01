# A local checkpoint for your next session

Run these commands from a trusted clone. A plain pause replaces the previous note, clearing it when you omit the note. Your edits, branch and files stay where they are.

    j pause "Check the last dependency before submitting"
    j recent
    j resume 1

Since 0.6.0, text output adds a `Warning` line when a pause clears a non-empty note or drops the oldest entry to stay within the [32-project limit](#resume-by-project). A cleared note cannot be recovered by pausing again; write it again and use `--keep-note` on the next pause to retain it. The warning never repeats the lost note. For a dropped project it prints the folder name, or a longer path suffix if another project has the same one, so that you can [check that project](#resume-by-project). `--json` reports the same losses as [`note_cleared` and `project_dropped`](#automation).

Pause stores one entry per absolute worktree root. Each entry contains the local time of observation as Unix seconds, branch, revision, counts of staged, unstaged and untracked paths, and an optional note up to 1024 bytes. Renames count as delete and add. Pause saves nothing and returns 2 if Git is configured to use a [worktree elsewhere](departure.md) or one that belongs to another repository, or if the nearest `.git` is damaged. Quote a note of several words as one argument, as in `j pause "next step"`; there is no `-m` option. Pass a note beginning with a dash after `--`. Never include secrets. Arguments may be visible to local processes or saved in shell history.

A branch without any commit is saved as unborn. If the branch names a commit that Git cannot read, for example because its object is missing or damaged, pause returns 2 and keeps the previous entry, including its note and commit. Until the commit is readable again, resume still shows the saved entry but reports the current branch or commit as unreadable and returns 2. In JSON, current and changed are null. `--path` still prints the root and returns 0, with a warning on stderr, if Git confirms that root and the saved path and `.git` marker still identify it. This lets you open the project and run `git fsck`.

When Git is missing or older than 2.45, pause, resume, `resume --path` and `resume --changes` say so and point to [`j doctor`](doctor.md). They still exit 2 and saved entries stay unchanged. When `git version` itself fails for another reason, they say `Git cannot start. Run j doctor.` This happens with a syntax error in your Git configuration, and on macOS when the command line tools are missing, as after a system upgrade. Both messages appear only after Git also fails to report its version. If Git [did not finish](#when-git-does-not-finish), the message says that instead.

If the surrounding repository [ignores the current directory](departure.md#ignored-directory), the saved entry is that repository, not your directory. Plain output then adds a warning, and `--json` has [`directory_ignored`](#automation) set to true.

If pause or resume cannot count the changes, the line shows `changes unknown` and a `Warning` line gives the [cause and next step](departure.md#when-changes-are-unknown). For resume, run the suggested command in that project. In JSON, [`changes_reason`](#automation) names the cause.

## When the branch or commit changes during the command

An editor or another terminal can switch branches or commit while pause or resume runs. Both commands compare the branch and commit again after counting the changes and looking for an unfinished operation. If they differ, the command inspects the project once more. If they changed again during that second attempt, it exits 2 with `Branch or commit changed during the check.` Pause then keeps the previous entry and its note, and `pause --json` gives the code [`changed_during_inspection`](specifications/codes.md). Resume still shows the saved entry and note, but no current branch, commit or counts: in JSON, current and changed are null. Run the command again when the other program has finished.

So a branch, commit and counts are never joined from both sides of one lasting switch or commit. A branch or commit that changed and came back before the last look goes unnoticed. An edit saved during the count can be missing from it. A saved context opened with Enter in `j -i` uses the same check. The dashboard itself does not repeat its first look: press r to refresh it. [Sweep](sweep.md) looks again before it reports CLEAN, but a REVIEW or UNKNOWN row can show the earlier commit with later counts.

## When Git does not finish

Pause, resume, `resume --path` and `resume --changes` name the cause and exit 2, except that `--path` still prints a root that Git confirmed and returns 0:

- `Git timed out, see JALONNE_GIT_TIMEOUT`: the disk or the machine is slow. Raise the [Git time limit](commands.md#git-time-limit) or try again.
- `Git was killed before it finished`: often a processor or memory limit of a shared machine. Try again.
- `Git could not start, retry or run j doctor`: often a limit on the number of processes. Close some programs and try again.

This includes the last look at the branch and commit, because nothing else shows that the counts belong to them. Pause then keeps the previous entry, and a saved project is not lost: do not forget its entry for this reason. `j spec check` and `j departure` use the same words. If the time runs out before the branch and commit are known, none of these commands waits for Git a second time. In `j -i`, a saved context opened with Enter names the same causes above the saved note.

## Unfinished Git operations

A worktree can look clean while a merge, cherry-pick, revert, am or rebase is unfinished, and Git can still hold your earlier edits in an autostash. Pause and resume then add a warning with the same words as the [departure check](departure.md):

    Warning  unfinished merge, edits held in autostash

Run `git status` in that worktree, then finish or abort the operation. `operation state unavailable` means that Jalonne could not tell, not that nothing is pending. Without an unfinished operation, no line is added. The warning describes the worktree at the time of the command. It is not saved, so `recent` does not show it, and exit codes do not change. `resume --path` and `resume --changes` do not check for operations.

## Submodule folders

Git reports nothing about files in a [submodule folder without a usable `.git`](departure.md#submodule-folders-without-a-usable-git), or about a submodule repository without a readable commit, so a project can look clean while work there is in no repository. Pause and resume then add a warning with the words of the departure check:

    Warning  files in a submodule folder without a usable .git, run j departure

Like the warning above, it is not saved and does not change the exit code.

Pause, resume and the dashboard do not look for a file or folder [renamed by letter case only](departure.md#names-that-differ-only-by-letter-case), which Git leaves out of its counts on a default Mac volume. Departure, receipt and sweep do.

## Waiting for another writer

In a [submodule folder that holds files but no usable `.git`](departure.md#submodule-folders-without-a-usable-git), Git would describe the outer project. Pause then returns 2 and saves nothing.

Pause and forget take turns through a lock on `.lock` in the state directory. If another process still holds it after 10 seconds, the command exits 2 with `Another process is still updating saved history. Nothing changed. Try again later.` Saved entries stay as they were, and `pause --json` reports the message in its error object. A stopped `j pause` or `j forget`, or slow storage, can cause this. Resume or end that process, then retry. Do not delete `.lock`: a second writer could then run alongside the first and lose its update. Jalonne never removes or takes over the lock. Recent and resume do not wait for it.

## Refresh or pipe a note

Use `j pause --keep-note` from the saved checkout to record the latest branch, commit and edit counts while retaining its note. The update uses the same lock as other history changes. If no entry exists for this path, the command saves an empty note, warns that no earlier note was found and still returns 0. If an entry exists but its note is empty, it warns that there was no note to keep; write a new note with `j pause NOTE`. Both warnings appear in text output only.

### Move a note after renaming a project

A note belongs to the absolute path of its worktree, so a renamed or moved project starts without one. This includes a folder that was renamed only by letter case, such as `TP1` to `tp1`, on a volume that ignores case, as is usual on macOS. The old entry keeps the note until you forget it. To carry it over:

1. Run `j recent`, find the old path and count the saved entries.
2. Run `j resume --project OLD_PATH` to read the note. It returns 1 because the project is not at that path any more, but still prints the note.
3. With fewer than 32 entries, in the moved project run `j pause "the note"`, or use `j pause --stdin` as below to keep the text out of your shell history. Check it with `j resume`, then remove the old entry with `j forget --project OLD_PATH`.

With 32 entries, pausing at the new path first would drop the oldest entry and its note, even if it belongs to an unrelated project. Instead:

1. Copy the old note to a private, owner-only file outside any repository. For an exact copy, read the decoded `session.note` value from `j resume --project OLD_PATH --json` (exit 1 is expected), or decode `session.note_hex` if present (see [automation](#automation)). Do not copy the whole report or share its contents. The plain report escapes some characters and indents line breaks.
2. For a nonempty note, append one extra CRLF line ending to the copy so that `--stdin` removes only that ending, not any characters at the end of the note. Check that the file contains the complete original note plus that extra ending before proceeding.
3. Run `j forget --project OLD_PATH` to make room. Only after it succeeds, run `j pause --stdin < "PRIVATE_FILE"` in the moved project (or `j pause` if the old note was empty).
4. Check the saved note with `j resume` (use the same JSON note member again for an exact byte comparison). Keep the private copy until this succeeds, then remove it.

Avoid other history updates while moving the note.

If a tool already produces your next step, send the text through a pipe or redirect a private file from outside the checkout.

    j pause --stdin < "$HOME/next-step.txt"

Jalonne reads until EOF or the input limit. It removes one final LF or CRLF and preserves internal line breaks. The remaining note must be 1 to 1024 bytes and contain no NUL. Empty, oversized or interactive input returns 64. A read error returns 2. Invalid input leaves saved entries unchanged. Choose exactly one note source. Use `j pause -- --stdin` to save the literal word `--stdin`. Keep secrets out of notes and use `--json` only if you intend to print the note.

Plain `j resume` and the dashboard detail view show each saved line break as a new line, indented below the value column so that note text cannot pose as a report label. Carriage returns, tabs, escapes and bidirectional controls stay escaped, so a CRLF break shows `\u000d` before the new line. The directional marks U+061C, U+200E and U+200F appear as `\u061c`, `\u200e` and `\u200f` in notes, paths and names. Ordinary Arabic and Hebrew letters remain unchanged. The sweep note preview stays on one row and marks each break with `↵` (`|` without a UTF-8 locale).

## Pause from a Git hook

Git passes repository variables to hooks. Pause accepts `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR` and `GIT_INDEX_FILE` when they match the worktree that Git finds from the current directory without them. An index named `index`, `index.lock` or `next-index-*.lock` in that worktree's Git directory matches. Pause then ignores these variables, so the entry is the one you would get without them. During `git commit -a` or a partial commit, its counts come from the regular index rather than the temporary one.

Any other value, such as one pointing at another repository after the hook changes directory, returns 2 and leaves history unchanged. So do `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_SHALLOW_FILE`, `GIT_GRAFT_FILE` and `GIT_IMPLICIT_WORK_TREE` with any value. The message names the variable, never its value. A worktree that Git can only find through these variables cannot be paused. To pause a different repository from a hook, run `unset $(git rev-parse --local-env-vars)` in a subshell first. Configuration variables such as those set by `git -c` do not select a repository and are left in place.

## Resume by project

Recent lists up to 32 entries in order of last pause, newest first. Saving a 33rd distinct project drops the oldest entry. The list omits notes. Numbers can change after another pause or deletion.

The text output of that pause names the dropped project, as [`j forget`](#forget-one-saved-session) does. Run `j departure` in its folder, because `j sweep` no longer checks it. To make room, run `j forget` on a project you have finished. The oldest entry is dropped even if the folder of another entry is missing, because that folder can be on a disconnected disk.

If a saved position is absent, `j resume N` and `j forget N` return 1 and leave history unchanged. This includes `33` and larger positive numbers. Zero, signed numbers and non-digits return 64.

Use a name when the position changes. If you have paused both `team/api` and `labs/api`, the short name `api` is ambiguous. Use a longer suffix or the full saved path.

    j resume --project team/api
    j resume --project team/api --path
    j resume --project=-lab

Matching is exact and case-sensitive, on complete path components; trailing slashes after a name are ignored. If no saved path has the same bytes, the other [Unicode spelling of an accented letter](projects.md) is accepted too; two sessions that differ only by that spelling stay ambiguous. An absolute path must match the entire saved path. Use `--project=NAME` when the name begins with a dash; the value after `=` is always treated as the name, even if it resembles another option. The command consults only saved sessions, including missing directories, and refuses ties before inspecting any worktree. It never uses the scan index. A missing or ambiguous match returns 1 and says which of the two it is, without printing the name you typed, candidate paths or notes. Inspect `j recent` privately to choose a longer suffix.

Resume without a selector opens the most recent session. Resume compares the saved and current revisions and shows the note, even if the directory has moved. Jalonne opens an available saved worktree once for the current snapshot, path lookup and interactive detail, then checks that the saved path and its `.git` marker still identify it. A move, replacement or disappearance during the command that persists until this check makes the current snapshot unavailable; `--path` then prints nothing. A [replacement before the command](#checkout-replaced-after-a-pause) is not detected. If `.git` is a symbolic link, for example to repository data on another disk, Jalonne follows it as Git does and checks both the link and the directory or file it leads to. A dangling link counts as a missing worktree. The comparison cannot identify different edits with the same counts. When the branch or commit differs, plain resume names `j resume N --changes` to [compare committed paths](#compare-committed-paths) and `j pause --keep-note` to record the new revision from that checkout. The first suggestion is omitted when there was no commit at pause, there is none now, both commits are the same or the [saved commit is missing](#when-the-saved-commit-is-gone). The second keeps the note but replaces the saved branch and commit, which said where that note applied. If the checkout is on another branch, resume tells you to return to the saved branch first if the note belongs there. When no local branch and no cached remote branch has the saved name, as after a merge and `git branch -d` or after `git branch -m`, resume says instead that the saved branch no longer exists in this checkout. It does not say so if Git cannot list the branches. After a pause on a detached HEAD, it tells you to give the saved commit a branch first, because a new pause can remove the last mention of that commit. That line is left out when a local branch, cached remote branch or tag contains the commit. A current detached HEAD that contains it is not enough, although `saved_commit` is then `contained` too. While a rebase is unfinished, for example after `git pull --rebase` stopped on a conflict, resume tells you to finish or abort it first instead of these steps, because Git refuses to switch branches then and HEAD is only temporary. It never switches branches, replays commands or changes your shell's directory. To navigate in a POSIX shell, check the result first.

    project=$(j resume 2 --path) && cd -- "$project"

`--path` prints the exact bytes of the saved path or nothing. As with [`j go`](projects.md), it refuses a path with invalid UTF-8, a character that is not printable or a bidirectional control such as U+202E or U+200F. It then prints `j: Unsafe terminal path.` on standard error and returns 2. Other non-ASCII names are printed unchanged. Plain `j resume` still shows the note of such a project, and `j resume --json` gives [the exact path](#automation).

### When the saved commit is gone

If the current commit is not the saved one, resume asks Git whether the current commit, a local branch, a remote-tracking branch or a tag still contains the saved commit. If so, as after a pull, a merge or a branch switch, nothing is added. Otherwise a second warning follows.

| Warning | What it means | What to do |
| --- | --- | --- |
| No branch or tag in this checkout contains the saved commit | An amend, a rebase or a squash merge followed by deleting the branch does this. So does `git pull --rebase` after a teammate force-pushed the branch without your commit, and your work is then no longer in it. | Check that the work is in the main branch, for example with `git diff COMMIT main`, and review `j resume N --changes` before you record a new pause. To keep the commit, give it a branch with `git branch NEW_NAME COMMIT`. |
| The saved commit is not available in this checkout | The commit is not in this repository, for example in a new clone after unpushed work, after a rebase and garbage collection, in a shallow clone that starts later, or in a clone that did not fetch its branch. Resume does not claim a cause. | Check unfetched branches, old checkouts and backups before you record a new pause. |
| Cannot tell whether a branch or tag still contains the saved commit | A Git query failed, an [alternate store](departure.md#borrowed-history) is unavailable, a folder of refs in the Git directory cannot be read, the commit is here but the history is shallow, or this is a [partial clone](departure.md#objects-that-a-partial-clone-has-not-fetched) and the server can still send the commit. | Check the commit before you record a new pause. |

`git clone --depth 1` and `git clone --single-branch` fetch one branch only, so a commit of another branch can be safe on the server and still missing here. In a clone limited to one branch, these commands fetch the others from `origin`:

    git remote set-branches origin '*'
    git fetch --depth 5

`--depth 5` suits a shallow clone and takes five commits of each branch. Use a larger number if the saved commit is older. In a clone with full history, run `git fetch` without it. Jalonne contacts no server itself.

These warnings matter because departure and receipt only look at commits that are still in the checkout, and a new pause replaces the saved commit ID. Stashes and the reflog are not searched. Before resume says that no branch or tag contains the commit, it reads the commit itself, because Git's commit-graph can still list one that was pruned. Git removes a commit that no name contains after some time. The interactive detail shows the same warning, and [sweep](sweep.md) a short form. Exit codes do not change.

In JSON, ordinary `resume` and each `sweep` row have `saved_commit`: `contained`, `unreferenced`, `missing` or `unknown`. It is null when no commit was saved or the worktree could not be compared. Treat a value you do not know like `unknown`. The check uses local objects and refs only.

### When the saved path is unavailable

Plain resume and the interactive saved context view in `j -i` then say what was found at the saved path and what to do next. Your note and the saved entry stay unchanged.

- Nothing exists there. Jalonne cannot tell why, so check these three cases in order:
  1. If the project is on a disk that is not connected, connect it and try again.
  2. If the project moved, [move the note](#move-a-note-after-renaming-a-project) with a new pause first, and forget the old entry only afterwards.
  3. If you deleted the project and no longer need the note, run the `j forget N` that resume prints. This [removes the entry and its note](#forget-one-saved-session), so the project no longer appears in `j sweep`.
- The folder was renamed, and only the letter case of its path changed. A volume that ignores case still finds it under the old name. [Move the note](#move-a-note-after-renaming-a-project): pause in that folder first, then forget the old entry. This message needs a saved path without symbolic links and a `.git` under the new name. Sweep still calls the worktree unavailable.
- The saved path is itself a symbolic link. Jalonne does not open a link, and the output does not show its target. Run `j pause` with the note in the real folder, then forget the old entry.
- The path exists but cannot be opened as the saved repository, for example because its `.git` is gone or a folder above it became a symbolic link. Check its `.git` before you change anything there.
- The folder exists but you cannot open it. Check your access to it.
- The path cannot be checked, for example because a folder above it is not accessible. The project may still be there.

When the folder and its `.git` exist but Git itself failed, only the general message appears. The JSON objects and exit codes are the same in all these cases.

### Checkout replaced after a pause

The path alone identifies a saved project. If you move or delete a checkout after a pause and clone again at the same path, resume, `resume --changes`, sweep and `departure --project` inspect the new checkout as the saved project. They can return 0, and sweep can report CLEAN. Jalonne does not look for stashes, local branches or edits that existed only in the earlier checkout, and does not mention them.

Before deleting a checkout, run `j departure` inside it. If you moved it, run the command at its new location. A changed revision in resume does not prove a replacement, and an unchanged one does not rule it out. If the [saved commit is missing](#when-the-saved-commit-is-gone) from the new checkout, resume and sweep say so.

## Forget one saved session

Since 0.6.0, run `j forget --project team/api` to remove one saved session and its note by name. Matching follows the same exact path rules as `resume --project`, including `--project=-lab` for a leading dash. A number after `--project` is a directory name. Use the full saved path to identify a missing directory. No Git command runs, and the checkout and project index stay untouched.

A successful removal prints the folder name of the removed project, taken from the entry deleted under the history lock, so check it when you selected by number. If another saved project had the same folder name before the removal, the message prints the shortest path suffix that tells them apart, such as `team/api`. It prints the full path only if no shorter suffix does, and never the note. `--all` prints how many entries were removed or that the history was unreadable. A successful removal returns 0. If the selected position is absent or the project name is absent or ambiguous, saved history stays unchanged and the command returns 1. Exit 2 reports a storage or I/O failure; check `j recent` privately before retrying because a late close or directory sync failure can occur after the update commits. The same applies to pause. Forget never changes worktrees. Invalid combinations return 64.

You can still use `j forget 2` to remove one entry by position or `j forget --all` to remove every session. Numbers can change when another process pauses a project.

A pause or forget that was interrupted may have left temporary files in the state directory. Each can hold a copy of all saved notes, so every successful `j forget`, for one project or all, removes these files and prints how many. The saved entries of other projects stay. If a file cannot be removed, forget returns 2 and keeps the entry. Only your own regular files with a single link and a session temporary name are removed. If another kind of entry uses such a name, the command adds a `Warning` line and leaves it for you to inspect and remove. It still returns 0.

## Recover damaged history

If the session file is truncated, modified or in an unknown format, pause, recent, resume and `forget` by number or name return 2 and leave it unchanged. `j doctor` reports a `history` failure and tells damage from a wrong owner, mode or file type.

1. To keep the data, copy `$XDG_STATE_HOME/jarvis/sessions.v1`, or `$HOME/.local/state/jarvis/sessions.v1` when `XDG_STATE_HOME` is unset, to a private place outside any repository. A newer Jalonne may be able to read a file this version cannot.
2. Run `j forget --all`. This erases all saved sessions and notes and cannot be undone.
3. Run `j pause` again in each project.

`forget --all` still returns 2 if the file is a link, is not a regular file, has several hard links, belongs to another user or has a mode other than 0600. Inspect it yourself before changing or removing it. A state directory that fails its own [storage rules](privacy.md#saved-sessions) must be fixed first.

## Compare committed paths

Pause after committing in a trusted checkout. After further commits or a branch switch, use one of these commands from any directory.

    j resume --changes
    j resume 2 --changes
    j resume --project api --changes --json

The comparison runs from the saved commit to the current local HEAD. It lists added (A), deleted (D), modified (M) and type-changed (T) paths relative to the repository root. The plain header names the compared project by its folder name, without the full path, because a command without a selector compares the most recently paused project from any directory. Renames appear as a deletion and an addition. A change followed by a revert can leave no difference. Submodule entries are compared by their recorded IDs only.

Text output shows printable UTF-8 file names as they are. Control characters, bidirectional controls and invalid bytes appear as `\xNN` for each byte, and a backslash comes before a literal backslash or quote, so each path stays on one line. Use `--json` in scripts.

Zero changed paths means the two committed trees match. You might still have staged or working changes. Run plain `j resume` privately to see the current counts and your note. A new pause, including `j pause --keep-note`, replaces the baseline.

Both commits must be available locally. If the saved one is missing, the message says so and the JSON code is [`saved_commit_missing`](specifications/codes.md). Run the command from a normal shell. To avoid comparing the wrong repository, all saved worktree inspections refuse [inherited Git overrides](privacy.md#saved-sessions), including those from hooks. The comparison runs from one opened saved-worktree directory and rechecks the saved path and `.git` identity before publishing results. A missing worktree, one found moved or replaced while the command runs, a pause before the first commit, a missing object, a detected change of HEAD or a list of changed paths over 1 MiB (the message then names this limit) makes the comparison unavailable. No partial list is shown. A [checkout replaced before the command](#checkout-replaced-after-a-pause) is compared as the saved project if it contains the saved commit. See [exit codes](commands.md#workspace) and [the comparison JSON contract](specifications/changes.md).

## When storage fails

Pause, recent, resume and forget exit 2 and name the cause when Jalonne can identify it. `j scan` names the cause on stderr when it refuses the state directory. See [scan messages](projects.md#when-a-scan-or-lookup-fails). Messages never contain notes or the real path. When you have to back up, fix or remove a state file, they name it and its documented place: `$XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default`. That text is always the same, whatever your settings are. The directory is still called `jarvis`.

| Cause | What to do |
| --- | --- |
| No space, quota or file size limit | Free space or raise the limit, then retry. |
| Disk or network filesystem I/O error | Check the disk or network connection and retry when it works again. A history file that cannot be read now is not necessarily damaged. Do not use `j forget --all` for this error. |
| Home disk read-only or with fixed permissions | The default state directory under your home cannot be created or given the required private permissions. Set `XDG_STATE_HOME` to an absolute directory on a writable local disk that you own, and keep the same value for later commands, as in `export XDG_STATE_HOME=/path/to/private/state`. Entries saved earlier stay in the old directory. |
| Filesystem without file locks | Some network homes offer no working locks. Pause and forget then change nothing, because a write without a lock could lose another update. Set `XDG_STATE_HOME` to an absolute directory on a local disk, and keep the same value for later commands. Entries saved earlier stay in the old directory. |
| State directory inside the worktree or scan root | Common when your home directory is itself a Git repository. `j doctor` reports it from that worktree. Set `XDG_STATE_HOME` to an absolute directory outside it, and keep the same value for later commands. |
| Symbolic link in the state path | Jalonne follows only [trusted links above the state directory](decisions/002-session-storage.md#symlinks-above-the-state-directory). The `jarvis` directory itself and its files cannot be links. If a link is refused, point `XDG_STATE_HOME`, or `HOME` if you use the default location, to the physical path. |
| Unsafe or unwritable state | In the state directory, check ownership, directory mode 0700, file mode 0600, file types, hard links and that the filesystem is writable. |
| Unset, empty, or relative `XDG_STATE_HOME` | Jalonne silently uses `$HOME/.local/state`. A quoted tilde such as `XDG_STATE_HOME='~/private'` stays literal, so it also uses the fallback. |
| No usable state location | Set `XDG_STATE_HOME` to an absolute path without `..`, or set `HOME` to such a path to use the default below it. |
| Damaged or incompatible history | Back up `sessions.v1`, then follow [recover damaged history](#recover-damaged-history). |
| Change visible but not confirmed on disk | The entry was updated. Check `j recent` before retrying. |

Other failures keep the general advice to check state permissions and format. With `--json`, the failure object names the same cause as a [stable code](specifications/codes.md). See [privacy](privacy.md#saved-sessions) for the storage rules.

If the entry was saved or removed but standard output cannot be written, for example on a full disk, a closed descriptor or a pipe that closed early, pause and forget exit 2 and print one line on standard error:

    j: Saved history was changed, but the result could not be printed. Check j recent before retrying.

Do not repeat `j forget 1` before that check, because position 1 now holds another project. The line never contains a path or a note. It is absent when nothing changed, as after `j forget --all` with no saved session.

## Automation

Pause, ordinary resume and recent accept `--json`. Their version 1 objects contain respectively `session`, `session` with `current` and `changed`, or `sessions`. The current snapshot and recent list omit notes. An empty branch means detached HEAD. An empty head means no commit. Counts are -1 when unavailable, including when an [index flag](privacy.md) could hide an edit. The `current` object also has `conflicts`, the number of unmerged paths. Each of those paths is included in `staged` and in `modified` too. Saved sessions do not store this number, so `session` and `sessions` have no `conflicts` field and `recent` does not show one. Pause and resume text name the conflicts seen at the time of the command. External filters, index flags or a failed status scan leave the other counts at -1, but the conflicts can still be counted from the index. Changed concerns the branch and commit only. When the saved root is unavailable, current and changed are null. When there is no result, they print an [error object](#json-errors). Every member of these objects is listed under [saved and current project objects](#saved-and-current-project-objects).

`recent --json` also has the boolean `state_exists`. It is false when there is no state directory, as before the first pause or scan. If you expect saved projects, check `HOME` and `XDG_STATE_HOME`: a script with another home or a disk that is not mounted gives the same empty list and exit 0. It is true once the directory exists, even if the list is empty, as after `j forget --all`. Reading never creates the directory. [Sweep](sweep.md) and [dashboard](commands.md#dashboard) JSON have the same member. An object with an `error_code` does not.

A successful `pause --json` also has two booleans beside `session`. Neither repeats what was lost.

| Member | True when this pause |
| --- | --- |
| `note_cleared` | Replaced a non-empty note with an empty one. A new note in its place gives false. |
| `project_dropped` | Dropped the oldest entry, and any note it had, to stay within 32 projects. |

Both are always present. If they are missing, an older version saved the entry and did not check. A failure object has neither, even when its code is `saved_unconfirmed`.

Successful `pause --json` and ordinary `resume --json` objects also have `operation`, the same object as in [sweep](sweep.md): `kind` names the unfinished operation or is `none`, and `autostash` is true while Git holds uncommitted edits outside the worktree and the stash list. It is null when the evidence is incomplete, including when `current` is null. The saved session never contains it.

They also have `submodule_files` and `submodule_no_commit`, with the same values as in [sweep](sweep.md). The first is true when a submodule folder holds files without a usable `.git`, the second when a submodule repository has no readable commit. Null means that this was not checked or could not be established, including when `current` is null. The saved session never contains them.

They also have `changes_reason`. It is null when the changes were counted. When the counts of this observation are -1, it is the [code](specifications/codes.md) of the cause: `git_filters`, `index_flags`, `sparse_files`, `changes_unknown` or `changed_during_inspection`. For the same changes, `reason` in [sweep](sweep.md) has the same code, unless an earlier cause applies there. Accept codes you do not know. The report is complete, so this is not an `error_code`. When `current` is null, there are no counts to explain and `changes_reason` is null too, so check `current` first. The saved session never contains it: counts of -1 in `session` of a resume come from the pause.

A successful `pause --json` also has `directory_ignored`. It is true when the surrounding repository [ignores the current directory](departure.md#ignored-directory), so the saved entry is that repository and not your directory. It is false when it does not, and null when Git cannot tell. It never changes the exit code. If it is missing, an older version saved the entry and did not check.

JSON strings keep printable UTF-8 characters as-is. Non-printable Unicode scalars above U+FFFF are escaped as UTF-16 surrogate pairs, so a conforming JSON decoder reconstructs the original scalar. This changes only the escaped representation; the version 1 objects and their fields are unchanged.

Paths, branch names and notes are bytes and need not be valid UTF-8. In `root`, `branch` and `note`, each invalid byte appears as `\u00NN`, which decodes like the character U+00NN. When a value is not valid UTF-8, its object also has `root_hex`, `branch_hex` or `note_hex`: the exact bytes as lowercase hexadecimal, two digits per byte. Use that member when present to open or compare a value. It is absent otherwise, and `note_hex` appears only where `note` does. Two different worktrees can share a `root` string, so identify a saved path by `root_hex` if present and `root` if not. The `changes` list of `resume --changes --json` follows [its own byte mapping](specifications/changes.md).

Success returns 0 even when the branch changed. Missing history on resume or an unavailable worktree returns 1. Storage or inspection errors return 2. This includes a resume whose current counts are -1, for example with a Git filter or a damaged index: the report, note and revision are still printed. `resume --path` checks the root, branch and commit but never counts edits, so it does not wait for a scan of the files and still returns 0. Invalid usage returns 64. Use only on your own trusted clones, including previously saved directories. See [privacy](privacy.md).

### Saved and current project objects

Two kinds of object describe a project. A saved session is what `j pause` recorded. It is `session` in pause and resume, each entry of `sessions` in recent and [dashboard](commands.md#dashboard), and `saved` in each [sweep](sweep.md) row. A current snapshot is what the command observed while it ran. It is `current` in resume, dashboard and each sweep row. The whole `current` object can be null. In dashboard it describes the repository around the current directory, which need not be a saved project.

| Member | Type | Saved session | Current snapshot | Value |
| --- | --- | --- | --- | --- |
| `root` | string | Always | Always | Absolute path of the top of the worktree. |
| `branch` | string | Always | Always | Branch name, empty for a detached HEAD. |
| `head` | string | Always | Always | Full commit ID of 40 or 64 hexadecimal digits, empty when there is no commit. |
| `note` | string | Only in `session` of pause and resume | Never | The saved note, empty when there is none. |
| `root_hex` | string | Only if `root` is not valid UTF-8 | Same | Exact bytes of `root`, in hexadecimal. |
| `branch_hex` | string | Only if `branch` is not valid UTF-8 | Same | Exact bytes of `branch`, in hexadecimal. |
| `note_hex` | string | Only beside `note`, if it is not valid UTF-8 | Never | Exact bytes of `note`, in hexadecimal. |
| `saved` | integer | Always | Always | Whole seconds since 1970-01-01 UTC. See below. |
| `staged` | integer | Always | Always | Number of staged paths, -1 when unavailable. |
| `modified` | integer | Always | Always | Number of paths with unstaged changes, -1 when unavailable. |
| `untracked` | integer | Always | Always | Number of untracked paths, -1 when unavailable. |
| `conflicts` | integer | Never | Always | Number of unmerged paths, -1 when unavailable. |

In a saved session, `saved` is the time of the pause. In `current`, it is the time of this inspection, so it does not tell when the project was last paused. Read `session.saved`, or `saved.saved` in a sweep row, for that.

This synthetic example is a successful `j resume --json` result, shown here on several lines. The pause was made in a clean worktree. Two seconds later, one file was modified and one was added.

```json
{
  "schema": 1,
  "session": {
    "root": "/home/student/projects/api",
    "branch": "main",
    "head": "fd81dd5d97c3ab36b5aec574b273c7b4557e8ad0",
    "note": "Add a test for empty input",
    "saved": 1798171594,
    "staged": 0,
    "modified": 0,
    "untracked": 0
  },
  "current": {
    "root": "/home/student/projects/api",
    "branch": "main",
    "head": "fd81dd5d97c3ab36b5aec574b273c7b4557e8ad0",
    "saved": 1798171596,
    "staged": 0,
    "modified": 1,
    "untracked": 1,
    "conflicts": 0
  },
  "changed": false,
  "saved_commit": "contained",
  "operation": {"kind": "none", "autostash": false},
  "submodule_files": false,
  "submodule_no_commit": false,
  "changes_reason": null
}
```

### JSON errors

When `pause`, `recent` or `resume` cannot give a result, `--json` prints an error object instead. `resume --changes` does the same. Nothing is written to stderr.

```json
{"schema":1,"error":"No such saved project. Try j recent or j pause.","error_code":"no_unique_project"}
```

Check the exit code first, then read the [`error_code`](specifications/codes.md) and accept codes you do not know. The message is for people and can change.

| Command | Exit 1 | Exit 2 |
| --- | --- | --- |
| `pause` | Not used | No usable worktree, a branch or commit that keeps changing, a refused Git variable, a note that cannot be read, or history that cannot be saved. |
| `recent` | Not used | History cannot be read. |
| `resume` | No such session, or an ambiguous name. | History cannot be read, or Git variables are refused. |
| `resume --changes` | No such session, or an ambiguous name. | The same causes as `resume`, or the comparison is unavailable. |

Plain `resume --json` has two other cases. If the saved worktree is unavailable or its branch or commit [keeps changing](#when-the-branch-or-commit-changes-during-the-command), it prints the usual object with `current` and `changed` set to null and exits 1 or 2. If changes cannot be counted, it prints the usual object with counts of -1 and exits 2.

Invalid arguments or an invalid note return 64. Stdout is then empty and the message goes to stderr. `forget` and `resume --path` have no JSON output.
