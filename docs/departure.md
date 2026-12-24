# Before switching machines

Run `j departure` from a trusted worktree to find work you might leave behind. It runs offline, never fetches or pushes, and transfers no files. The check covers this Git repository only. Repeat it in each project you intend to resume elsewhere.

After a sweep, use `j departure --project api` from any directory to check a single saved project. A longer suffix such as `--project team/api` can resolve duplicate names. Use `--project=-lab` when the name starts with a dash. Selection follows [resume matching](workspace.md#resume-by-project). If the selection fails, the command stops before inspecting Git. Run any follow-up Git commands or live receipt inside the selected project.

For a named check, Jalonne opens the selected worktree once and runs each Git child from that pinned directory. If the saved path or its `.git` marker remains moved, replaced or absent at the final identity check, or a `.git` file names another Git directory, the report is incomplete instead of silently continuing in the replacement checkout. The same applies to a `.git` [symbolic link](workspace.md#resume-by-project) and its target. A checkout [replaced between the pause and this command](workspace.md#checkout-replaced-after-a-pause) is not detected: the report describes the new checkout, not the stashes, branches or edits of the earlier one.

For both current and named checks, Jalonne takes another snapshot from the same worktree after inspecting branches, stashes and linked worktrees. If the root, branch, commit or staged, modified and untracked counts remain different, the report adds snapshot UNKNOWN and exits 2. This prevents a persistent transition during inspection from being reported as a complete clean result. It cannot detect a transition that is fully restored before the final snapshot.

- Review staged edits, modifications, untracked files and unresolved index conflicts with `git status`. A path with both staged and unstaged edits contributes to both counts. When a path [selects an external filter](commands.md#git-lfs-and-other-filters), the affected counts are unknown and the detail points to `j doctor`. Any other failed or incomplete scan points to `git status`, and flagged files to `git ls-files -v`. No filter names or paths are shown. Large sets of tracked or untracked files, such as a dependency folder missing from `.gitignore`, are inspected completely as long as each Git command finishes within the [Git time limit](commands.md#git-time-limit), ten seconds by default. After a timeout the detail names `JALONNE_GIT_TIMEOUT`, which raises it. The closing snapshot does not repeat a scan that failed, but still compares the root, branch and commit. An interrupted or incomplete scan leaves all three counts unknown. All three counts are also unknown when Git warns that it could not read something, such as a directory owned by another user. Run `git status` to see the warning. Jalonne does not repeat it. An unreadable directory causes no warning when an ignore rule such as `data/` matches the directory itself. With `data/*`, Git still has to open it.
- Review submodule pointers. A pointer changed in the index counts as staged. A checked-out submodule commit that differs from the index counts as modified. Edits inside the submodule are not inspected.
- Check index flags if all three counts are unknown. Edits to an existing skip-worktree file count as modified. An assume-unchanged file, or an absent skip-worktree file when sparse checkout is off, could hide an edit, so the counts are unknown even if nothing changed. `git ls-files -v` marks assume-unchanged files with a lowercase letter and skip-worktree files with S. Clear a flag with `git update-index --no-assume-unchanged FILE` or `--no-skip-worktree FILE`. Files left out by a sparse checkout raise no alert. If the repository uses a sparse index, has staged changes and holds files in a directory left out of the checkout, the counts are unknown as well: Git would have to write objects to compare those files. `git status` can show them.
- Compare the current branch and all other local branches with their **cached** remote-tracking refs. Ahead and divergent tips can represent work missing from another machine. Behind tips indicate a newer cached history. Inspect individual branches with `git branch -vv`.
- Check `git stash list` for saved changes and `git worktree list` for other checkouts. Run the command separately in those checkouts. Their working files are outside this scan. A stash ref that exists but cannot be read is UNKNOWN, because its entries may still be recoverable.
- When Git marks every other entry prunable, departure says they look stale. It stays a warning: the directory may have been deleted, moved or be on a disk that is not mounted. Review `git worktree list` first. Reconnect the disk, or run `git worktree repair <new-path>` for a moved checkout. Use `git worktree prune` only for checkouts you no longer need; Jalonne never prunes. `git worktree lock` protects a checkout on removable storage from pruning.
- Finish or abort an unfinished merge, cherry-pick, revert, am or rebase, even when no file looks modified. `git merge --autostash` and `git rebase --autostash` hold uncommitted edits outside both the worktree and `git stash list` until that operation ends. The operation check reports them as edits held in autostash. It covers the inspected worktree only.
- Check local tags whose commit is missing from every **cached** remote branch (`refs/remotes`). The commit may exist only on this machine, even when all branches match. The tags check counts tags, including annotated ones, without naming them. It uses cached remote branches only and cannot tell whether a tag was pushed. A published tag on a commit outside every remote branch therefore also needs review, and a local tag on a cached commit passes even if nobody pushed it. A tag on a file or a directory tree cannot be compared this way, so it needs review as well. Use `j receipt --tag NAME` to verify one tag live.
- If the intended submission target matters, confirm its address and use `j receipt` for a live comparison. A cached match can be stale even with a clean worktree. It can also refer to a different destination. For example, a branch can track origin while `branch.<name>.pushRemote` selects a fork. Review `remote.pushDefault` and any separate push URLs as well.

Git can leave a branch or checkout out of its lists without reporting an error. Jalonne compares the branch list with the file names below `refs/heads` and the checkout count with the entries below `worktrees` in the Git directory. An empty, invalid or unreadable branch file, an unreadable branch directory or a symbolic branch whose target is gone gives other_branches UNKNOWN. So does a symbolic link to a directory below `refs/heads`: Jalonne does not follow it, even when Git does. The tag list is compared with `refs/tags` in the same way. A linked worktree entry that Git cannot read gives worktrees UNKNOWN. Look for `ignoring broken ref` warnings from `git branch`, and preview damaged worktree entries with `git worktree prune --dry-run --verbose`. Check the checkout itself before pruning anything. An entry skipped because of permissions may appear in neither output.

The comparison stops after 100000 directory entries in either location, or 64 directory levels below `refs/heads`, and reports UNKNOWN. On macOS, Git can list an accented branch name in composed form while the disk holds the decomposed form. Jalonne accepts the two spellings when they lead to the same file. Those lookups count toward the entry limit, so several hundred such branch files can also give UNKNOWN; `git pack-refs --all` removes the need for them.

This comparison only covers individual branch files. A line missing from `packed-refs` leaves no trace to compare. If Git itself warns that it skipped a branch, for example a packed one with an invalid name, the list is incomplete as well. In a repository using reftable, Git can also omit branches from a damaged table without an error, so Jalonne may not notice. The linked worktree comparison works with both formats.

Detached or unborn HEAD, branches without usable remote-tracking refs, shallow history and failed queries leave evidence incomplete. Ignored files, submodule contents, tag publication, reflogs, bisect sessions and machine-specific dependencies are outside scope. A clean result cannot confirm that another machine has your work.

## When every text file looks modified under WSL

If you cloned with Git for Windows and run `j departure` in WSL, the modified count can include every text file, even before you edit anything. Git for Windows may have written CRLF line endings with `core.autocrlf=true`. Git in WSL uses its own configuration and may see those line endings as changes. Check `git status` and run `git ls-files --eol` in WSL. A row with `i/lf` and `w/crlf` means the index uses LF and the working copy uses CRLF.

Review and save any real edits first. Do not commit line-ending changes just to clear the warning. Use one Git installation per checkout. For work in WSL, make a separate clone with Git inside your Linux home directory and keep the Windows checkout for Git for Windows.

## Embedded Git repositories

If you create or clone a repository inside another one, `git add` records only a link to its current commit, without its files. The outer repository then looks clean and can be pushed while that work stays on this machine. When the index holds such a link and the recorded `.gitmodules` declares no usable submodule at that path, the report adds embedded_repos WARNING. A clone needs both a path and a nonempty url, read the way Git reads them. It prints no path. Use `git ls-files --stage :/` and look for mode 160000.

To put the files in the outer repository, run `git rm --cached DIR`, move the inner `.git` directory outside the project, then add the directory again. To keep two repositories, publish the inner one and declare it with `git submodule add`.

This check reads the index and never runs Git in the inner repository. A submodule declared in `.gitmodules` adds no line, and its contents and unpushed commits stay outside scope. An unreadable, unmerged or malformed recorded `.gitmodules` gives embedded_repos UNKNOWN. The size of the index does not matter as long as each Git command finishes within the Git time limit. With a sparse index, links inside collapsed directories are found too, without expanding the index.

## Automation

`j departure --json` uses schema 1 with an ordered checks array and exit_code. The live_remote check is always SKIPPED. The operation check is PASS with `none`, WARNING with a fixed description of the unfinished operation, or UNKNOWN when its state cannot be read. Reports omit paths, ref names, messages, credentials and URLs. The plain report is also suitable for a pipe. An unsuccessful named selection adds a project check with FAIL for an absent or ambiguous name and UNKNOWN for inaccessible history or inherited overrides. The override detail names one [refused variable](privacy.md#saved-sessions), never its value. An unavailable worktree, a branch whose commit cannot be read or a worktree whose saved identity changes during inspection yields repository UNKNOWN. When only the branch or commit is unreadable, the report still lists conflicts, branches, stashes and worktrees so you can find surviving work. The edit counts are UNKNOWN, and a branch or stash check that finds nothing to review is UNKNOWN instead of PASS because Git can skip damaged refs. A persistent change between the opening and closing snapshots adds snapshot UNKNOWN. When Git omits a branch it cannot read, the other_branches detail ends with `list incomplete`. The tags check reports the total, the number outside cached remote branches and the number without a commit. Either of the last two makes it WARNING. It is UNKNOWN when Git cannot answer, when a tag is missing from its list or when the list exceeds the 1 MiB reply limit, which takes more than 10,000 tags. The number of commits does not matter.

### Check reference

The JSON object has four fields: `schema` (always 1), `checks`, `exit_code` and `academic_acceptance`. The last one is always null, because Git evidence cannot confirm that a submission was accepted. Each check has three strings: `id`, `status` and `detail`.

Scripts should find a check by its `id`, then read its `status`. New versions can add IDs. Accept an unknown ID, but still use its status and `exit_code`. The `detail` text is written for people and can change, except for the counts of `staged`, `modified` and `untracked`.

PASS and SKIPPED leave the exit code unchanged. WARNING and FAIL give 1. UNKNOWN gives 2, even with other alerts.

| ID | Possible statuses | What the detail says |
| --- | --- | --- |
| `live_remote` | SKIPPED | No server was contacted. Always the first check. |
| `scope` | SKIPPED | Which files are not inspected. |
| `runtime` | UNKNOWN | Not enough memory. Nothing was inspected. |
| `project` | FAIL, UNKNOWN | Why `--project` could not select a project. Absent when the selection works. |
| `repository` | UNKNOWN | The worktree is unavailable, its commit cannot be read, or it was replaced during the check. Absent otherwise. |
| `staged` | PASS, WARNING, UNKNOWN | Number of staged paths, or why they could not be counted. |
| `modified` | PASS, WARNING, UNKNOWN | Number of paths with unstaged changes, or why they could not be counted. |
| `untracked` | PASS, WARNING, UNKNOWN | Number of untracked paths, or why they could not be counted. |
| `conflicts` | PASS, FAIL, UNKNOWN | Whether the index has unresolved conflicts. |
| `embedded_repos` | WARNING, UNKNOWN | The index links to an [embedded repository](#embedded-git-repositories) without its files, or this could not be checked. Absent otherwise. |
| `branches` | UNKNOWN | Branches could not be listed. Replaces the next two checks. |
| `current_branch` | PASS, WARNING, UNKNOWN | Current branch compared with its cached upstream. |
| `other_branches` | PASS, WARNING, UNKNOWN | Counts of the other local branches: total, ahead or divergent, behind, without cached upstream. |
| `history` | UNKNOWN | History is shallow or could not be checked. Absent otherwise. |
| `stash` | PASS, WARNING, UNKNOWN | Whether there is a stash. |
| `operation` | PASS, WARNING, UNKNOWN | The unfinished merge, rebase or similar operation, or `none`. |
| `tags` | PASS, WARNING, UNKNOWN | Counts of local tags: total, outside cached remote branches, without a commit. |
| `worktrees` | PASS, WARNING, UNKNOWN | Whether there are other linked worktrees. |
| `snapshot` | UNKNOWN | The worktree changed during the check. Absent otherwise. |

A check that cannot run is absent. `repository` can appear twice. [`j receipt`](specifications/receipt.md#check-reference) reports the same unstaged changes under the ID `unstaged`, without a count. Both names are kept so that existing scripts still work.

### Exit codes

| Exit | Meaning |
| --- | --- |
| 0 | No local alerts in the inspected scope |
| 1 | Review local changes, conflicts, embedded repositories, branches, stashes, tags, unfinished operations or other checkouts, or check the project name |
| 2 | Evidence incomplete, possibly alongside other alerts |
| 64 | Invalid arguments |

Run `python3 -B tests/departure.py ./j` after building to exercise disposable repositories, including a disconnected remote, a divergent history and a merge conflict seen from a nested directory.
