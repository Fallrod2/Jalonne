# Before switching machines

Run `j departure` from a trusted worktree to find work you might leave behind. It runs offline, never fetches or pushes, and transfers no files. The check covers this Git repository only. Repeat it in each project you intend to resume elsewhere.

After a sweep, use `j departure --project api` from any directory to check a single saved project. A longer suffix such as `--project team/api` can resolve duplicate names. Use `--project=-lab` when the name starts with a dash. Selection follows [resume matching](workspace.md#resume-by-project). If the selection fails, the command stops before inspecting Git. Run any follow-up Git commands or live receipt inside the selected project.

For a named check, Jalonne opens the selected worktree once and runs each Git child from that pinned directory. If the saved path or its `.git` marker remains moved, replaced or absent at the final identity check, or a `.git` file names another Git directory, the report is incomplete instead of silently continuing in the replacement checkout.

For both current and named checks, Jalonne takes another snapshot from the same worktree after inspecting branches, stashes and linked worktrees. If the root, branch, commit or staged, modified and untracked counts remain different, the report adds snapshot UNKNOWN and exits 2. This prevents a persistent transition during inspection from being reported as a complete clean result. It cannot detect a transition that is fully restored before the final snapshot.

- Review staged edits, modifications, untracked files and unresolved index conflicts with `git status`. A path with both staged and unstaged edits contributes to both counts. When external filters prevent a passive scan, the affected counts are unknown. Large sets of tracked or untracked files, such as a dependency folder missing from `.gitignore`, are inspected completely as long as each Git command finishes within ten seconds. An interrupted or incomplete scan leaves all three counts unknown. All three counts are also unknown when Git warns that it could not read something, such as a directory owned by another user. Run `git status` to see the warning. Jalonne does not repeat it. An unreadable directory causes no warning when an ignore rule such as `data/` matches the directory itself. With `data/*`, Git still has to open it.
- Review submodule pointers. A pointer changed in the index counts as staged. A checked-out submodule commit that differs from the index counts as modified. Edits inside the submodule are not inspected.
- Check index flags if all three counts are unknown. Edits to an existing skip-worktree file count as modified. An assume-unchanged file, or an absent skip-worktree file when sparse checkout is off, could hide an edit, so the counts are unknown even if nothing changed. `git ls-files -v` marks assume-unchanged files with a lowercase letter and skip-worktree files with S. Clear a flag with `git update-index --no-assume-unchanged FILE` or `--no-skip-worktree FILE`. Files left out by a sparse checkout raise no alert.
- Compare the current branch and all other local branches with their **cached** remote-tracking refs. Ahead and divergent tips can represent work missing from another machine. Behind tips indicate a newer cached history. Inspect individual branches with `git branch -vv`.
- Check `git stash list` for saved changes and `git worktree list` for other checkouts. Run the command separately in those checkouts. Their working files are outside this scan. A stash ref that exists but cannot be read is UNKNOWN, because its entries may still be recoverable.
- Finish or abort an unfinished merge, cherry-pick, revert, am or rebase, even when no file looks modified. `git merge --autostash` and `git rebase --autostash` hold uncommitted edits outside both the worktree and `git stash list` until that operation ends. The operation check reports them as edits held in autostash. It covers the inspected worktree only.
- If the intended submission target matters, confirm its address and use `j receipt` for a live comparison. A cached match can be stale even with a clean worktree. It can also refer to a different destination. For example, a branch can track origin while `branch.<name>.pushRemote` selects a fork. Review `remote.pushDefault` and any separate push URLs as well.

Detached or unborn HEAD, branches without usable remote-tracking refs, shallow history and failed queries leave evidence incomplete. Ignored files, submodule contents, tags, reflogs, bisect sessions and machine-specific dependencies are outside scope. A clean result cannot confirm that another machine has your work.

## Embedded Git repositories

If you create or clone a repository inside another one, `git add` records only a link to its current commit, without its files. The outer repository then looks clean and can be pushed while that work stays on this machine. When the index holds such a link and the recorded `.gitmodules` declares no usable submodule at that path, the report adds embedded_repos WARNING. A clone needs both a path and a nonempty url, read the way Git reads them. It prints no path. Use `git ls-files --stage :/` and look for mode 160000.

To put the files in the outer repository, run `git rm --cached DIR`, move the inner `.git` directory outside the project, then add the directory again. To keep two repositories, publish the inner one and declare it with `git submodule add`.

This check reads the index and never runs Git in the inner repository. A submodule declared in `.gitmodules` adds no line, and its contents and unpushed commits stay outside scope. An unreadable, unmerged or malformed recorded `.gitmodules` gives embedded_repos UNKNOWN. The size of the index does not matter as long as each Git command finishes within ten seconds. With a sparse index, links inside collapsed directories are found too, without expanding the index.

## Automation

`j departure --json` uses schema 1 with an ordered checks array and exit_code. The live_remote check is always SKIPPED. The operation check is PASS with `none`, WARNING with a fixed description of the unfinished operation, or UNKNOWN when its state cannot be read. Reports omit paths, ref names, messages, credentials and URLs. The plain report is also suitable for a pipe. An unsuccessful named selection adds a project check with FAIL for an absent or ambiguous name and UNKNOWN for inaccessible history or inherited overrides. An unavailable worktree, a branch whose commit cannot be read or a worktree whose saved identity changes during inspection yields repository UNKNOWN. When only the branch or commit is unreadable, the report still lists conflicts, branches, stashes and worktrees so you can find surviving work. The edit counts are UNKNOWN, and a branch or stash check that finds nothing to review is UNKNOWN instead of PASS because Git can skip damaged refs. A persistent change between the opening and closing snapshots adds snapshot UNKNOWN.

| Exit | Meaning |
| --- | --- |
| 0 | No local alerts in the inspected scope |
| 1 | Review local changes, conflicts, embedded repositories, branches, stashes, unfinished operations or other checkouts, or check the project name |
| 2 | Evidence incomplete, possibly alongside other alerts |
| 64 | Invalid arguments |

Run `python3 -B tests/departure.py ./j` after building to exercise disposable repositories, including a disconnected remote, a divergent history and a merge conflict seen from a nested directory.
