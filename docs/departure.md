# Before switching machines

Run `j departure` from a trusted worktree to find work you might leave behind. It runs offline, never fetches or pushes, and transfers no files. The check covers this Git repository only. Repeat it in each project you intend to resume elsewhere.

After a sweep, use `j departure --project api` from any directory to check a single saved project. A longer suffix such as `--project team/api` can resolve duplicate names. Use `--project=-lab` when the name starts with a dash. Selection follows [resume matching](workspace.md#resume-by-project). If the selection fails, the command stops before inspecting Git. Run any follow-up Git commands or live receipt inside the selected project.

For a named check, Jalonne opens the selected worktree once and runs each Git child from that pinned directory. If the saved path or its `.git` marker remains moved, replaced or absent at the final identity check, or a `.git` file names another Git directory, the report is incomplete instead of silently continuing in the replacement checkout. The same applies to a `.git` [symbolic link](workspace.md#resume-by-project) and its target. A checkout [replaced between the pause and this command](workspace.md#checkout-replaced-after-a-pause) is not detected: the report describes the new checkout, not the stashes, branches or edits of the earlier one.

For both current and named checks, Jalonne takes another snapshot from the same worktree after inspecting branches, stashes and linked worktrees. If the root, branch, commit or staged, modified, untracked and conflict counts remain different, the report adds snapshot UNKNOWN and exits 2. The same holds if the shallow state or the submodules in the index changed. This prevents a persistent transition during inspection from being reported as a complete clean result. It cannot detect a transition that is fully restored before the final snapshot. The repository is checked once more after that snapshot, because a `.git` damaged meanwhile can make Git answer from a repository above it. This also gives snapshot UNKNOWN. An ordinary clean clone needs 19 short Git processes, one after another.

Other branches and tags are judged by the commits that Git listed for them. If one is amended, rebased or moved during the check, also in a linked worktree, its row describes the commit it had before. The new commit is covered by the next run. Departure lists the branches first, then the tags. If neither list raises an alert, it lists the branches once more, because a branch can take over the commit of a deleted tag between the two. When a branch then has commits that were not in the first list and are on no cached remote branch, the report adds snapshot UNKNOWN with `a branch got unpublished commits during inspection`. Run departure again. A fetch that adds published commits changes nothing. A commit that changes hands several times during one check can still be missed, so do not change refs while departure runs.

Jalonne inspects the current directory only if it lies inside the worktree Git selects. A copied checkout can keep an absolute `core.worktree` that names the original, so Git would describe the original and ignore edits in the copy. In that case departure and [receipt](commands.md) report repository UNKNOWN and exit 2, and `j pause` saves nothing and exits 2. The same applies when `GIT_DIR` and `GIT_WORK_TREE` select a worktree elsewhere. Run the command inside that worktree instead. A copy placed inside the original is refused too, because the original can ignore it: `core.worktree` must not name a parent that is the checkout of another repository. A parent without its own `.git`, or with an empty one, is accepted, as in many dotfile setups. If two repositories share one directory, set `GIT_DIR` to choose the one departure and receipt inspect. `j pause` saves only the repository whose `.git` is there. To diagnose a copy, run `git rev-parse --is-inside-work-tree`, which prints false if the worktree is elsewhere, then `git config --show-origin core.worktree`. Review the setting before removing it. Subdirectories, submodules and linked worktrees are unaffected.

If the nearest `.git` is damaged, Git can silently pass over it and use a repository in a parent directory. That repository can record or ignore your project, so it looks clean whatever you edited. Departure and receipt then report repository UNKNOWN and exit 2, `j pause` saves nothing and exits 2, and the dashboard shows no current project. This covers a missing `HEAD`, `objects` or `refs`, invalid or unreadable metadata, a `.git` link without a usable target and a special file. The same rule applies to a paused project when you use sweep, resume or `--project`. Keep a copy of the whole directory, including `.git`, before you repair it or clone again. Like Git, Jalonne ignores an empty `.git` directory. It does not look for a damaged `.git` when `GIT_DIR` is set, because that names the repository explicitly.

- Review staged edits, modifications, untracked files and unresolved index conflicts with `git status`. A path with both staged and unstaged edits contributes to both counts, and so does an unmerged path. Receipt, sweep, resume and the dashboard report the same conflicts. When a path [selects an external filter](commands.md#git-lfs-and-other-filters), the affected counts are unknown. See [when changes are unknown](#when-changes-are-unknown). Large sets of tracked or untracked files, such as a dependency folder missing from `.gitignore`, are inspected completely as long as each Git command finishes within the [Git time limit](commands.md#git-time-limit), ten seconds by default. After a timeout the detail names `JALONNE_GIT_TIMEOUT`, which raises it. The closing snapshot does not repeat a scan that failed, but still compares the root, branch and commit. An interrupted or incomplete scan leaves all three counts unknown. All three counts are also unknown when Git warns that it could not read something, such as a directory owned by another user. Run `git status` to see the warning. Jalonne does not repeat it. An unreadable directory causes no warning when an ignore rule such as `data/` matches the directory itself. With `data/*`, Git still has to open it.
- Review submodule pointers. A pointer changed in the index counts as staged. A checked-out submodule commit that differs from the index counts as modified. Edits inside the submodule are not inspected. The submodule_changes line says how many of the modified entries are submodules, which is normal [after a pull](#submodules-left-behind-by-a-pull). A recorded commit that [others may be unable to fetch](#submodule-commits-that-others-cannot-fetch) has its own line.
- Check index flags if all three counts are unknown. Edits to an existing skip-worktree file count as modified. An assume-unchanged file, or an absent skip-worktree file when sparse checkout is off, could hide an edit, so the counts are unknown even if nothing changed. `git ls-files -v :/` lists the whole worktree from any of its directories. It marks assume-unchanged files with a lowercase letter and skip-worktree files with S. Clear a flag with `git update-index --no-assume-unchanged FILE` or `--no-skip-worktree FILE`. Files left out by a sparse checkout raise no alert. If the repository uses a sparse index, has staged changes and holds files in a directory left out of the checkout, the counts are unknown as well: Git would have to write objects to compare those files. `git status` can show them.
- If `git status` looks clean despite a new file or a changed submodule commit, run `git status --short -uall --ignore-submodules=dirty`. The `-uall` option lists individual untracked files even when `status.showUntrackedFiles` is `no`. The submodule option shows a changed commit even when `.gitmodules` sets `ignore = all`, while leaving edits inside the submodule out of the report.
- A new file whose name differs from a tracked file only by case, such as `Notes.c` beside `notes.c`, counts as untracked on a case-sensitive filesystem. Plain `git status` omits it when `core.ignoreCase` is true, for example in a checkout copied from macOS or Windows. Use `git -c core.ignoreCase=false -c core.untrackedCache=false status -uall` to list it. There, a plain `git add Notes.c` stages nothing: run `git config core.ignoreCase false` in this checkout, then `git add -- Notes.c`, commit and push. Keep the setting off. Turned on again, a later `git add Notes.c` can stage its content as `notes.c`. On a case-insensitive filesystem, Jalonne keeps Git's setting and looks for [names that differ only by letter case](#names-that-differ-only-by-letter-case) itself.
- Compare the current branch and all other local branches with their **cached** remote-tracking refs. Ahead and divergent tips can represent work missing from another machine. Behind tips indicate a newer cached history. A branch that is ahead or has no usable upstream counts as published when a cached branch of any configured remote contains all its commits, for example after a merge or a push to a fork. Such other branches are reported as `on a cached remote branch`. A diverged branch whose commits are all published counts as behind. Inspect individual branches with `git branch -vv`.
- If current_branch says `no remote configured`, Git knows no other copy of these commits. Create or find the repository that should receive them, then add it with `git remote add origin ADDRESS`. If it says `remote configured, but no cached remote branch for the current branch`, this clone has no record of a push or fetch of a branch with that name. If you only [reviewed someone else's pull request](#branches-that-follow-a-pull-or-merge-request) there, do not push it. Otherwise confirm the destination with `git remote -v`, then run `git push -u origin BRANCH`, with your own remote and branch names. Both messages describe local configuration and cached refs only: the server may already have the commits, for example after a push from another clone. `git fetch` or `j receipt` can tell. `cached upstream is gone, the branch may have been merged and deleted` means that the branch has a configured upstream, that this clone no longer holds its cached ref, and that it still holds other branches of that remote. This is usual after a team merges a pull request, deletes its branch and you run `git fetch --prune`. Do not push it again right away, because that restores the deleted branch: compare your work with the main branch first, for example with `git diff origin/main`. After a squash merge the commits themselves are on no remote branch, so an offline check cannot confirm that the work arrived. `no usable cached remote upstream` means that a cached branch exists but does not contain all the commits, or that the evidence is incomplete. `cannot read remotes or cached remote branches` means that a Git query failed. `this clone keeps no cached copy of this branch, its fetch settings leave it out` has [its own steps](#branches-that-a-clone-does-not-cache). `upstream is not a branch on the server, it may be a pull or merge request` means that you probably checked out someone else's work: [do not push it](#branches-that-follow-a-pull-or-merge-request). All seven are UNKNOWN and exit 2.
- other_branches counts the branches `whose cached upstream is gone` apart from those `without cached upstream`, by the same rule as for the current branch. Those `whose upstream is not a branch on the server` usually [follow a pull or merge request](#branches-that-follow-a-pull-or-merge-request). A branch that was never pushed is in the second group and may be the only copy of your work, so look at that number first. The first group is usually finished work whose branch was deleted on the server, but the check stays UNKNOWN: **commits added after the merge look exactly the same**. Before you delete such a branch:
  1. Run `git fetch`, then `git branch -vv`, which marks these branches `gone`.
  2. Run `git log origin/main..refs/heads/BRANCH`, with the name of your main branch. The short name BRANCH would show a tag of the same name instead. After a squash merge it still lists the merged commits. Look for commits newer than the merge.
  3. Run `git diff origin/main refs/heads/BRANCH`. Lines with `+` exist only in your branch, or were changed in the main branch since. Lines with `-` are usually later work by others.
  4. If something is missing from the main branch, keep the branch and publish that work, for example from a new branch. Otherwise `git branch -D BRANCH` deletes it. Git refuses `-d` after a squash merge because it does not find the commits.
- If current_branch says `HEAD differs only by letter case from a listed local branch, switch to the listed name`, run `git branch` and switch to the name it shows. On a case-insensitive volume, common on macOS, `git switch Main` can succeed when the branch is `main`: Git finds the branch file under either name, but its upstream and the server know only `main`. The check stays UNKNOWN. This text appears only when Git does not list the name in HEAD, the branch list is complete and exactly one local branch matches after ignoring the case of ASCII letters. It also appears for a new branch without commits that you deliberately named this way. `j receipt` gives the same explanation when it looks for that name and the server does not advertise it.
- If current_branch says `detached HEAD`, no branch is checked out, for example after `git checkout COMMIT`. The check is always UNKNOWN, but the detail says what else holds the commits, from local evidence only:
  - `commits on a cached remote branch`: a remote had them at your last fetch or push. Run `git switch main`, or another branch, to go on.
  - `commits on a local branch but no cached remote branch`: they stay on this machine until you push that branch. `git branch --contains HEAD` names it.
  - `commits on a local tag but no branch` or `commits on no branch`: new commits belong to no branch. Without a tag, only the reflog leads to them after you switch away, and departure no longer sees them. Run `git switch -c NAME` first, then push that branch if the work should leave this machine.
  - Nothing more: Jalonne claims none of these. A Git query failed, the branch list is incomplete, a remote [could not be compared](#remotes-without-an-address), only a cached copy [excluded from fetches](#branches-that-a-negative-refspec-excludes) has the commits, there are 16 or more fetch refspecs, the history is shallow, or an operation such as a rebase is unfinished. Finish or abort the operation first. In the other cases, `git switch -c NAME` keeps the commits.
- Check `git stash list` for saved changes and `git worktree list` for other checkouts. Run the command separately in those checkouts. Their working files are outside this scan. Git records the path of a linked worktree as you typed it. If that differs from the path on disk, for example in letter case on macOS, departure still recognizes the current checkout when the entry leads to the same directory and has the same branch or detached commit. Any other entry, including one that cannot be read, counts as another checkout. The bare repository behind linked worktrees has no files of its own, so it does not count as another checkout. This still holds after `git sparse-checkout set`, which moves `core.bare` to the `config.worktree` file of that repository. Some Git versions, such as 2.47, then show it as a checkout in `git worktree list` when asked from a linked worktree. If it has that file, no index and no log of HEAD, departure asks Git in the repository itself. Otherwise the warning stays. A repository marked `core.bare=true` that still has an index does count, because its files may hold unsaved edits. This covers an ordinary clone, a clone made with `--separate-git-dir`, a submodule and a clone converted to the `.bare` layout that kept its old index. To end the warning, [review that index](#a-bare-entry-that-still-has-an-index). A stash ref that exists but cannot be read is UNKNOWN, because its entries may still be recoverable.
- When Git marks every other entry prunable, departure says they look stale. It stays a warning: the directory may have been deleted, moved or be on a disk that is not mounted. Review `git worktree list` first. Reconnect the disk, or run `git worktree repair <new-path>` for a moved checkout. Use `git worktree prune` only for checkouts you no longer need; Jalonne never prunes. `git worktree lock` protects a checkout on removable storage from pruning.
- A clone on a Windows drive can also be opened from WSL. Git marks a linked worktree created by Git for Windows as prunable there, because Linux cannot find a path such as `C:/...`, although the checkout works in Windows. When a prunable path starts with a drive letter and a colon, departure says that the worktree may belong to Windows Git and must be checked there. Do not prune it from WSL: that deletes its index and HEAD record, including the list of staged changes. This advice replaces the stale one even when other entries are stale too.
- Finish or abort an unfinished merge, cherry-pick, revert, am or rebase, even when no file looks modified. `git merge --autostash` and `git rebase --autostash` hold uncommitted edits outside both the worktree and `git stash list` until that operation ends. The operation check reports them as edits held in autostash. It covers the inspected worktree only.
- Look in your JetBrains IDE for [shelved changes](#changes-shelved-by-a-jetbrains-ide), which no Git command lists.
- Check local tags whose commit is missing from every **cached** remote branch (`refs/remotes`). Unlike the branch checks, this one accepts any reference there, including one no configured remote fetches into, except the refs written by a remote that is this same repository or [excluded from fetches](#branches-that-a-negative-refspec-excludes). The commit may exist only on this machine, even when all branches match. The tags check counts tags, including annotated ones, without naming them. It uses cached remote branches only and cannot tell whether a tag was pushed. A published tag on a commit outside every remote branch therefore also needs review until this clone [keeps the tags of the server](#tags-that-are-already-on-the-server), and a local tag on a cached commit passes even if nobody pushed it. A tag on a file or a directory tree cannot be compared this way, so it needs review as well. Use `j receipt --tag NAME` to verify one tag live.
- The cached refs of a remote that is this same repository are copies of your own branches, so they never count for a tag, nor for another remote whose refs share the same directory, such as `school` when this repository is also `school/me`. This follows every `remote.<name>.fetch` target of that remote, plus its `HEAD`. A ref below such a target is not counted even if another remote can write it too, because its origin is unclear. A mirror of this repository copies each ref onto itself, so it excludes nothing. Refs of a remote without a readable address, or one that Git failed to compare, do not count: if a tag is covered only by them, tags is UNKNOWN with `remotes not compared`. The limit is 100 targets, or 16 KiB of them, across these remotes and those that are a path. Beyond it, tags is UNKNOWN and no commit counts as published through a remote other than its branch's upstream.
- Published means present in the local cache of a remote. A branch deleted or rewritten on the server stays in that cache until a fetch with pruning updates it. A [fetch setting without a leading `+`](#fetch-settings-without-a-leading-plus) can also leave it out of date after a rewrite. A match also says nothing about which remote or branch holds the commits. Only refs that a configured `remote.<name>.fetch` writes below `refs/remotes/` count, up to 16 fetch refspecs. Refs created by hand or left by a removed remote do not, and neither does a remote whose path or `file://` address is this same repository. Another folder on this computer still counts as a remote. This also holds in a hook or a Git alias, where Git can set `GIT_DIR` to the current repository.
- A computer or virtual machine with a slow or reset clock can give later commits an earlier date. Git walks history by date, so its first answer can then list commits that a cached remote branch does contain. Before departure reports a listed branch, tag or detached commit, it looks for it again from the cached remote branches that count, in a way that does not depend on dates. Only a commit found there counts as published. If this second look fails or takes too long, the alert stays. Nothing listed means no further Git call. Otherwise each comparison takes one more, whatever the number of branches and tags. With several different commits listed, that call reads the whole history of the cached branches: about 0.4 seconds for 100000 commits on a Linux laptop.
- A cached match proves nothing when the upstream's remote is this same repository or one of its linked worktrees, for example after you clone a project and give the copy the original's name. Every fetch then copies your own commits back. Unless a cached branch of another configured remote contains the commits, current_branch is WARNING, or other_branches counts the branch as `matching only this same repository`. A push address that leads here has the same effect, even if the fetch address does not, because Git updates its cache after a push. To correct it, run `git remote remove NAME`, add the intended address with `git remote add NAME`, then `git push -u NAME BRANCH` for each branch. `git remote set-url` alone keeps the old cached refs, so departure would report a match before anything reached the new address. Paths, `file://` addresses, the remote named `.` and `url.*.insteadOf` rewriting are covered. A relative address is tried from every linked worktree, because Git resolves it from the one where it fetches. An SSH or HTTPS address that leads back to this computer is not recognized, nor is a Windows path such as `C:/Users/me/project`, which counts as another folder, nor a path that no longer exists, for example after this folder was renamed again. If Git refuses to open the folder or cuts its reply, Jalonne compares the files of that folder with this repository, so this repository is still recognized and another folder keeps its usual result. If that does not decide, or Git is stopped or does not finish, the comparison is unknown and departure exits 2: upstream_remote is UNKNOWN for the current branch, whose current_branch line still describes the cache, and other_branches is UNKNOWN with `remotes not compared`. A sweep row is then UNKNOWN. If this repository or another folder also writes the cached ref a branch tracks, for example as the remote `school/me` beside `school`, that ref is treated as coming from there. An address without a slash, such as `.` or `FOLDER`, is a path too, as in Git. If another remote without a readable address writes that ref, its origin is unknown: upstream_remote is UNKNOWN for the current branch, and a sweep row is UNKNOWN. A remote that is this same repository and writes the ref outweighs such a remote, whatever their order.
- If the intended submission target matters, confirm its address and use `j receipt` for a live comparison. A cached match can be stale even with a clean worktree. It can also refer to a different destination. For example, a branch can track origin while `branch.<name>.pushRemote` selects a fork. Review `remote.pushDefault` and any separate push URLs as well.

If the current branch tracks a remote whose address is a path or a `file://` URL, the report adds upstream_remote. The commits may then exist only on this machine, even when they match the cached upstream. The check is SKIPPED and does not change the exit code, because Jalonne cannot tell a folder on this disk from a network share or a removable drive. Confirm where that folder is before you leave. Git's `url.*.insteadOf` rewriting is applied first and the address is never printed. The same row appears when a push address of that remote is a path, as after `git remote set-url --push origin FOLDER`, even if the fetch address is a server: `git push` then moves the cached branch although only the folder got the commits. The row stays when the server has them as well, because the cache cannot tell. `git fetch` updates the cached branch from the fetch address. A drive letter, a colon and a slash or backslash, such as `C:/Users/me/backup.git`, also make an address a path: Git for Windows writes it for a folder, and a clone on a Windows drive can be opened from WSL. Git in WSL cannot fetch from it, so run `git fetch` in Windows. `host:path` stays a server, even with a host of one letter, unless a slash follows the colon. Other SSH and HTTPS remotes add no row, although they can also name this machine. If the address cannot be read, the check is UNKNOWN and the exit code is 2. When the current branch passes only because another cached remote branch holds its commits, the same row appears if any counted remote is such a path.

### Remotes without an address

A global `remote.NAME.fetch` line, often added to fetch pull requests, applies to every clone, including those that have no remote of that name. `git remote -v` then lists the name without an address. If no cached ref exists that this line or the `HEAD` of that remote could have written, the remote changes nothing for a detached HEAD or a [recorded submodule commit](#submodule-commits-that-others-cannot-fetch). For a pattern, departure looks in the whole directory that the line writes to. It looks only when no other cached branch holds the commit. This takes one more Git process, and one for each such line. If a ref is there, Git fails or there are more than 16 such lines, the remote counts as not compared, because its refs may come from anywhere. So does a remote that has only a push address, or one whose address cannot be read.

### Branches that a clone does not cache

`git clone --single-branch` and `git clone --depth 1` tell Git to fetch one branch only. If you create another branch there and run `git push -u`, the push can succeed and the upstream is set, but Git keeps no cached copy of that branch. Another push answers `Everything up-to-date` and `git fetch` changes nothing. A bare clone made with `git clone --bare`, often used with `git worktree add`, has no fetch settings at all, so this happens to each of its branches.

Departure then says `this clone keeps no cached copy of this branch, its fetch settings leave it out`, and other_branches counts such branches as `left out by the fetch settings of this clone`. This describes the settings only. It is no proof that the push happened, so both checks stay UNKNOWN and exit 2. Push the branch first if you have not, because `git fetch` fails for a branch that the server lacks. Then, with your own remote and with the name of the branch on the server:

    git remote set-branches --add origin BRANCH
    git fetch origin

Run both: after the first command alone, departure says that the cached upstream is gone. For all branches at once, use `git remote set-branches origin '*'` instead. In a bare clone `git remote set-branches` fails, because there is no setting to extend. `git config --get-all remote.origin.fetch` prints nothing there. Create the setting, which every linked worktree then uses:

    git config remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'
    git fetch origin

The branch is then compared like any other. In a shallow clone the history check stays UNKNOWN until `git fetch --unshallow`, which on its own does not add the branch. An upstream that is an address instead of a named remote has no fetch settings, so this text does not appear for it. `git branch -vv` shows no upstream for a branch that is left out. `git config --get-regexp '^branch[.]'` lists the configured ones.

### Branches that a negative refspec excludes

A fetch setting that starts with `^` leaves branches out, for example `^refs/heads/wip` or `^refs/heads/draft/*`. `git push` still writes the cached copy of such a branch, but no fetch updates or prunes it any more. The copy stays the same after a teammate pushes to the branch, and even after the branch is deleted on the server, so a match with it proves nothing.

The [dashboard](commands.md#dashboard) then shows no counts and `j doctor` does not pass its upstream check. Departure says `this branch is left out by the fetch settings, its cached copy can be out of date`, and other_branches counts the branch as left out. Both checks are UNKNOWN and exit 2, even if another cached branch also has the commits. `git remote set-branches --add` does not help, because the exclusion stays. Find it, remove it and fetch with pruning, using your own remote and the value that the first command shows:

    git config --get-all remote.origin.fetch
    git config --unset-all --fixed-value remote.origin.fetch '^refs/heads/wip'
    git fetch --prune origin

If the second command changes nothing, the setting is in another file, often your global configuration. `git config --show-origin --get-all remote.origin.fetch` names it. Add `--global` to the second command if that is the one.

To keep the exclusion, use `j receipt` to compare the branch with the server. The value must cover the full name of the branch on the server: Git ignores a short form such as `^wip`. An exclusion of another branch changes nothing.

Such a cached copy does not count for anything else either: another local branch, a tag, a detached HEAD or a [recorded submodule commit](#submodule-commits-that-others-cannot-fetch) on the same commits. If a cached branch that is still fetched contains the commits, the result is the same as without the exclusion. If only an excluded copy does, a tag gives tags UNKNOWN with `remotes not compared`, a detached HEAD gets no further detail, and the submodule commit counts as not compared. Another branch is reported as if the copy did not exist.

- An exclusion names a branch on the server. Departure follows it through each fetch setting of that remote to the cached name, also for a renamed target or a pattern such as `^refs/heads/*/wip`. A star stands for any text, slashes included.
- If a second setting or another remote writes the same cached name, the copy does not count, even if that one does not exclude the branch. Nothing records who wrote it last, and a fetch from one remote does not remove what a push to the other wrote. Give each remote its own directory, as `git remote add` does.
- With such an exclusion, a `HEAD` below `refs/remotes` does not count, because it can point to an excluded copy. The branch it points to still counts by its own name.
- Excluded copies share the limit of 100 targets, or 16 KiB, with the remotes that are a path or this same repository. Beyond it, or if a setting cannot be followed, no commit counts as published through another cached branch and tags is UNKNOWN.

This takes one more Git process for a tag, a detached HEAD or a submodule commit that no counted branch contains, two if commit dates have to be checked. A clone without an exclusion needs none.

### Rewritten history

`git filter-branch ... -- --all` is an old recipe to remove a password or a large file. **A secret that was pushed must be changed, whatever you do to the history.** With `--all`, Git also rewrites the cached remote branches in your clone, although it contacts no server. Your branch and `origin/main` are then the same new commit, but the server still has the old history and the removed file.

Git keeps the previous commit of `origin/main` in `refs/original/refs/remotes/origin/main`, and the reflog of `origin/main` ends with `filter-branch: rewrite`. When a clone has either sign, departure asks whether the cached branch still has the value that the rewrite gave it. If so, current_branch says `cached upstream may be only a local rewrite by git filter-branch` and other_branches counts the branch as `whose cached upstream may be only a local rewrite`. Both are UNKNOWN and exit 2, and a [sweep](sweep.md) row is UNKNOWN too. That cached branch does not count for a tag, a detached HEAD or another branch either. A rewrite of your own branch only, without `--all`, leaves the cached branches alone and shows the usual `diverged from cached upstream`.

Do not run `git pull` or `git merge`, and do not copy files from an old clone: each can bring the removed file back. Agree with your team first, because everyone needs a new clone afterwards. Then use your own remote and branch names:

    git fetch origin
    git rev-parse origin/main

The fetch brings the real `origin/main` back, so departure reports a divergence. Copy the full ID that the second command prints, and use it for REMOTE_COMMIT here and in the push:

    git log --oneline refs/original/refs/heads/main..REMOTE_COMMIT

This compares the server with your branch as it was before the rewrite. If it lists commits, your branch never had them: a teammate pushed them. Stop there, because a forced push would delete them. If it prints nothing, the push below replaces that commit only, and fails if the server has another one by then. Do not take a newer ID from receipt without the comparison:

    git push --force-with-lease=main:REMOTE_COMMIT origin main

Then `j receipt` must say `synchronized`. If Git does not know `refs/original/refs/heads/main`, or you rewrote the branch more than once, run `git reflog show main`. The commit from before is in the line right below the oldest `filter-branch: rewrite`: use its ID instead. Without such a line, your branch was not rewritten or its reflog expired, so do not force the push.

Repeat this for each rewritten branch. A tag on the server keeps the old commits until it is replaced as well, so ask before you change a published tag. The server or a fork can still keep the old commits for a while.

If you pushed without the fetch, the alert stays, because Git records nothing when a push leaves `origin/main` unchanged. Once `j receipt` says `synchronized`, delete the cached branch and fetch it again. Departure then sees that the value came from the server:

    git update-ref -d refs/remotes/origin/main
    git fetch origin

- Never delete a cached branch before the push if no local branch has its rewritten commits. The fetch would replace them.
- Deleting `refs/original` does not end the alert, because the reflog still ends with the rewrite. The same command run again with `-f` also deletes it, and `--original` stores it elsewhere: departure and sweep still see the rewrite in the reflog.
- In a clone without reflogs (`core.logAllRefUpdates=false`), or after they expired, nothing tells a rewrite from a later fetch, so the alert can stay. Once receipt is synchronized for each branch, end it with `git update-ref -d refs/original/refs/remotes/origin/main`.
- If both signs are gone, because `refs/original` was deleted and the reflog is missing, expired or unreadable, departure and sweep do not see the rewrite. In a clone that uses reftable, they look at the reflog only while `refs/original` exists. Use `j receipt`, which asks the server.
- If a file below `refs/original/refs/remotes`, or the reflogs, cannot be read, no cached branch counts.
- Other tools leave no such refs. `git filter-repo` normally removes the remote, so there is no cached branch to match. After any rewrite, only `j receipt` shows what the server has. `git replace` changes nothing that you push: the server and every new clone keep the original commits.
- The [dashboard](commands.md#dashboard) says `Upstream may be only a local rewrite` instead of its counts. It runs no Git process to look for the two signs, so it misses a clone that uses reftable, or one whose `refs/original` is packed and whose reflog is gone.
- For a [submodule](#submodule-commits-that-others-cannot-fetch), departure checks the cached branches in its own Git directory, including packed backups. If only a suspect branch holds the recorded commit, run `j departure` inside the submodule. This check cannot see a rewrite stored only in a submodule's reftable.

**After an import.** When the last update to a cached branch of a configured remote says `fast-import`, Git may have imported commits locally. A remote helper can also use that command during a genuine fetch. Departure and sweep report UNKNOWN (exit 2) in either case. The dashboard hides the counts. Run `j receipt` to compare with the server. A fetch that changes the cached branch replaces the entry. A fetch that leaves the value alone can leave the alert in place. Without a readable reflog, an import alone leaves no sign for this check.

Departure reads the ends of loose reflogs without starting Git. Suspect refs take up to two more Git processes, plus one to check the fetch settings after an import. An unreadable or oversized submodule pack of refs (over 1 MiB) also triggers verification by Git.

### Clones that write outside refs/remotes

A clone made with `git clone --mirror`, or a bare clone whose fetch setting is `+refs/heads/*:refs/heads/*`, fetches every branch but writes it over your own branches instead of below `refs/remotes`. A setting without a target, such as `refs/heads/main`, writes nothing. Jalonne then has no cached copy to compare with. Departure says `this clone keeps no cached copy of this branch, its fetch settings write nothing below refs/remotes`, and other_branches counts such branches as left out. This also covers a branch without a configured upstream, which is compared with the branch of the same name on the only remote, or on `origin`.

Pushing does not help: in a mirror clone Git refuses `git push -u origin BRANCH`, and a plain `git push` there can [delete branches on the server](commands.md#a-remote-that-mirrors-every-ref). Replace the settings instead, with your own remote name. Only a mirror clone needs the first command:

    git config remote.origin.mirror false
    git config --replace-all remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'
    git fetch origin

Until then, a plain `git fetch`, also with `--unshallow`, can replace local branches with those of the server, and commits that only they held are then lost. `git fetch --refmap= origin BRANCH` changes no branch. In a shallow clone, add `--unshallow` to it to retrieve the full history.

The replacement above removes every fetch setting of that remote for all linked worktrees, and your local branches stay as they are. A branch that was never pushed then needs `git push -u origin BRANCH`, as usual. Keep the settings if the clone is only a backup, and work in an ordinary clone.

### Tags that are already on the server

Git does not record which server has a tag. A tag on a commit outside every remote branch, for example after a team deleted a release branch and kept its tag, therefore gives tags WARNING even in a fresh clone. `git fetch --tags` and another push of the tag change nothing. To end this for all tags, let Git keep a copy of the server's tags beside its remote branches, with your own remote name:

```sh
git config --add remote.origin.fetch '+refs/tags/*:refs/remotes/origin/tags/*'
git fetch origin
```

The alert stays ended after `git fetch --prune`. **A tag whose commit is missing from the server still warns**, until `git push origin TAG` publishes it. The comparison looks at commits, not at names: a tag that you never pushed passes if a cached branch or tag of the server contains its commit. `j receipt --tag NAME` checks one tag by name.

For one tag without changing the settings, ask the server for it:

```sh
git fetch origin refs/tags/TAG:refs/remotes/origin/tags/TAG
```

This fails if the server does not have the tag. The next `git fetch --prune` removes the copy and the alert returns, so use the setting to end it for good. Do not write the name of a single tag in the setting: every `git fetch` would fail once that tag is deleted on the server.

The setting has other effects:

- `git branch -r` and `git log` also show the copies, as `origin/tags/TAG`. They are not branches.
- `git fetch` downloads every tag of the server with its history, and creates the local tags that you lack. That can be much more than a shallow or single-branch clone holds.
- After a tag is deleted on the server, its copy stays until `git fetch --prune`. If you delete it from this clone with `git push origin --delete TAG`, the copy goes at once. Your local tag remains in both cases, and warns again.
- `git fetch` reports an error if the server also has a branch named `tags`, or one such as `tags/TAG` with the name of a tag. Use another folder in the setting then, such as `refs/remotes/origin/server-tags/*`.
- A plain `git push` sends nothing more, except in a [mirror clone](#clones-that-write-outside-refsremotes), where it would send the copies to the server. Replace the settings of such a clone first.

To undo it, remove the setting and the copies:

```sh
git config --unset-all --fixed-value remote.origin.fetch '+refs/tags/*:refs/remotes/origin/tags/*'
git fetch --prune origin
```

### Branches that follow a pull or merge request

A tool or a manual setting can give a local branch an upstream that is not a branch on the server, such as `refs/pull/7/head` on GitHub or `refs/merge-requests/7/head` on GitLab. Git does not fetch such refs by default, so there is no cached copy to compare with. Departure then says `upstream is not a branch on the server, it may be a pull or merge request`, and other_branches counts the branch as `whose upstream is not a branch on the server`. Both are UNKNOWN.

**Do not push such a branch to silence the alert.** That publishes the work of its author as a new branch of the project. A plain `git push` there usually stops, but its message suggests `git push origin HEAD`, which does the same. [Receipt](commands.md#next-step-after-a-failed-comparison) says it too when you ask for such a branch and the server does not have it.

Departure cannot recognize a pull request branch that has no upstream, as after `git fetch origin pull/7/head:NAME`, or one that follows a branch at the address of a fork. It then says `remote configured, but no cached remote branch for the current branch`, or counts the branch as `without cached upstream`. The same advice applies.

Let Git fetch the pull requests beside the remote branches instead, with your own remote name:

```sh
git config --add remote.origin.fetch '+refs/pull/*/head:refs/remotes/origin/pr/*'
git fetch origin
```

On GitLab, use `+refs/merge-requests/*/head:refs/remotes/origin/mr/*`. Run both commands: after the first alone, departure can say that the cached upstream is gone. The branch is then compared like any other. `behind` or `diverged` means that the pull request changed since you checked it out, and `ahead` that you added commits of your own. Agree with the author on where those go.

The setting fetches every pull request that the server keeps, which can be a lot in a large project, and `git branch -r` lists each of them. `git fetch --prune` removes those that the server no longer has. `git fetch` reports an error if the server has a branch named `pr`, or one such as `pr/7` with the number of a pull request. In a [mirror clone](#clones-that-write-outside-refsremotes), replace the settings first. To compare a single pull request without the setting, until the next `git fetch --prune`:

```sh
git fetch origin refs/pull/7/head:refs/remotes/origin/pr/7
```

When the review is over, delete the branch from another one, here `main`:

```sh
git switch main
git branch -d pr-7
```

With the setting, `-d` refuses if the branch has commits that the cached pull request lacks. `git log origin/pr/7..refs/heads/pr-7` lists them. They are yours, or older ones that the author replaced. Without the setting, `-d` also refuses a pull request that is not merged here. Use `-D` only once you know that you need none of its commits.

### Fetch settings without a leading plus

An ordinary clone configures `remote.origin.fetch` as `+refs/heads/*:refs/remotes/origin/*`. If the leading `+` is missing, for example `refs/heads/*:refs/remotes/origin/*`, Git accepts fast-forward updates but rejects non-fast-forward updates on `git fetch`, leaving the cached remote branch at the old commit after a rewrite or force-push on the server. Because Jalonne reads only the local cache and does not flag a missing `+`, `j departure` can still exit `0` and `j sweep` can still report `CLEAN`.

Check the configured values, using your own remote name.

    git config --get-all remote.origin.fetch

If the only entry is the default branch mapping with its leading `+` missing, restore it and fetch again.

    git config --replace-all remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'
    git fetch origin

`--replace-all` replaces every fetch setting of that remote in the repository configuration shared by linked worktrees. If you have custom entries, add `+` only to branch mappings into `refs/remotes/` that should follow rewrites. Leave exclusions such as `^refs/heads/private/*` and other destinations unchanged. If the old value comes from another config file, `git config --show-origin --get-all remote.origin.fetch` shows which file to edit.

### Several push addresses

A remote can push to several addresses at once, for example a school server and a mirror added with `git remote set-url --add --push`. Git keeps one cached branch for all of them and moves it as soon as one address accepts. If the school server refuses, `git push` fails, but the branch still matches its cached upstream and `git status` shows no difference until the next fetch. When the current branch matches such an upstream, the report adds push_addresses:

    SKIPPED  push_addresses   several push addresses, a match proves only that one got the commits

The row also appears when every address accepted, because the cache cannot tell the two cases apart. It does not change the exit code. To check each address, list them, add one remote for each and compare them [live](commands.md#different-fetch-and-push-addresses):

    git remote get-url --push --all origin
    git remote add school ADDRESS
    j receipt --remote school --branch main

If one lacks the commits, run `git push` again and read its errors. An address that already has them reports that it is up to date. Several `url` values without a `pushurl` count too, because Git pushes to all of them. Addresses are compared as text after `url.*.insteadOf` and `pushInsteadOf` rewriting and are never printed: the same address listed twice adds nothing, but two spellings of one address count as two. The row covers the upstream of the current branch only, not other branches or a branch that passes through another cached remote branch.

### Other branches and incomplete lists

Other branches get one other_remotes row, also SKIPPED. It counts those that raise no alert but whose commits no cached branch of an SSH or HTTPS remote contains, only one of a remote with a path or `file://` URL as its fetch address or a push address. The count does not depend on which branch is checked out, except that the current branch has its own row. In a shallow clone the caches cannot be compared, so every branch that matches such an upstream counts. A branch that matches an upstream without a readable address is counted separately. The row names no branch, remote or address.

Git can leave a branch or checkout out of its lists without reporting an error. Jalonne compares the branch list with the file names below `refs/heads` and the checkout count with the entries below `worktrees` in the Git directory. An empty, invalid or unreadable branch file, an unreadable branch directory or a symbolic branch whose target is gone gives other_branches UNKNOWN. So does a symbolic link to a directory below `refs/heads`: Jalonne does not follow it, even when Git does. The tag list is compared with `refs/tags` in the same way. A branch ref can also hold the ID of an annotated tag, a tree or a file, which Git commands refuse to write there. Such a branch counts as `not naming a commit`, or gives `branch does not name a commit` for the current one, and its row is UNKNOWN. `git for-each-ref refs/heads` shows the type of each object. A local branch named `HEAD`, which `git update-ref` can create, is compared without its upstream because Git reports the one of the current branch for it. A branch or tag can also be created after Git made its list, for example by a fetch in your editor. When a file is not in the list, Jalonne therefore asks Git once more and judges that newer list. A linked worktree entry that Git cannot read gives worktrees UNKNOWN. If Git warns while it compares branches with the cached remote branches, no branch counts as published on the strength of that comparison, and the check stays UNKNOWN. Look for warnings from `git branch` or `git tag`, such as `ignoring ref with broken name` or `ignoring broken ref`, and preview damaged worktree entries with `git worktree prune --dry-run --verbose`. Check the checkout itself before pruning anything. An entry skipped because of permissions may appear in neither output.

### Second copies of a branch or tag file

A synchronized folder such as iCloud Drive can keep a second copy of a file below `.git/refs`, with a name such as `v1 2`. Git prints `warning: ignoring ref with broken name refs/tags/v1 2` and leaves the copy out, so the list is incomplete. `git tag` shows the warning for tags and `git branch` for branches.

Compare the copy with the original before you move anything. In this example the tag is `v1`; use `refs/heads/NAME` for a branch. In a linked worktree, `.git` is a file and the refs are in the directory that `git rev-parse --git-common-dir` prints.

```sh
cat '.git/refs/tags/v1 2'
git rev-parse refs/tags/v1
```

Two equal IDs mean that both name the same object. If they differ, the copy can be the only name of some work: read its commit with `git log ID`, and keep it under a valid name with `git branch NEW_NAME ID` or `git tag NEW_NAME ID`. Then move the copy, do not delete it, to a place outside the clone, here its parent folder:

```sh
mv -n '.git/refs/tags/v1 2' ..
```

Run `j departure` again. A clone outside the synchronized folder avoids new copies.

The comparison stops after 100000 directory entries in either location, or 64 directory levels below `refs/heads`, and reports UNKNOWN. On macOS, Git can list an accented branch name in composed form while the disk holds the decomposed form. Jalonne accepts the two spellings when they lead to the same file. Those lookups count toward the entry limit, so several hundred such branch files can also give UNKNOWN; `git pack-refs --all` removes the need for them.

This comparison only covers individual branch files. A line missing from `packed-refs` leaves no trace to compare. If Git itself warns that it skipped a branch, for example a packed one with an invalid name, the list is incomplete as well. In a repository using reftable, Git can also omit branches from a damaged table without an error, so Jalonne may not notice. The linked worktree comparison works with both formats.

Detached or unborn HEAD, branches without usable remote-tracking refs whose commits are not all on a cached remote branch, shallow history and failed queries leave evidence incomplete. Ignored files, files and other branches inside submodules, tag publication, reflogs, bisect sessions and machine-specific dependencies are outside scope. A clean result cannot confirm that another machine has your work.

In a shallow clone, equal tips still count as a match. For different tips the missing history can hide how they relate, so the detail only says that they differ and never claims ahead, behind or diverged. The history check stays UNKNOWN and the exit code 2 in both cases. The line below it names `git fetch --unshallow`, which contacts the remote and retrieves the full history. In a [clone that writes outside `refs/remotes`](#clones-that-write-outside-refsremotes) that command can write over your local branches, so the line names `git fetch --refmap= --unshallow REMOTE BRANCH` instead. If the fetch settings cannot be read, the line is absent.

### A bare entry that still has an index

`git worktree list` can mark its first entry `(bare)` while departure still asks you to inspect it. That repository has an index, so files may have been checked out there, and staged edits may exist nowhere else. There are two usual causes.

A checkout was marked as bare by mistake. `j doctor` in that checkout then says so, and `git config --show-origin core.bare` names the file that holds the setting. Set it to `false` in that file, then review the checkout with `git status`. Departure keeps the warning, because it is a real second checkout.

A clone was converted to the `.bare` layout and kept its old index. In the folder that contains `.bare`, look at what the index holds:

```sh
git --git-dir=.bare --work-tree=. status
```

Untracked entries for `.bare` and your worktree folders are normal, and so are deleted files if you removed the old checkout. Changes to be committed can be edits that you staged before the conversion, or only the difference with commits made since on the same branch. Copy any edited file you need. If only the index has it, `git --git-dir=.bare show :PATH > COPY` writes the staged version to a new file. When nothing there is needed any more, set the index aside:

```sh
mv .bare/index .bare/index.old
```

Departure then no longer counts the repository. Rename the file back to undo this, but do not rely on it as a backup: Git can later delete staged content that only `index.old` names. Do this only for a repository without a checkout of its own, because departure would then miss edits there. After `git sparse-checkout set`, Git versions such as 2.47 can still show the entry without `(bare)`, and the warning stays because of the log of HEAD. Do not delete that log to silence it, as it can be the only way back to an old commit.

Without an index, Git cannot tell a bare repository from a checkout marked as bare where nothing was ever added. Departure counts neither, so `current only` does not cover such files.

## Names that differ only by letter case

On a volume that ignores letter case, the default on macOS, renaming `Stack.h` to `stack.h` in Finder or with `mv` changes nothing for Git. `git status` stays silent, and the commit and the server keep `Stack.h`. Your project still builds there, but on a fresh Linux clone `#include "stack.h"` fails. Departure and [receipt](specifications/receipt.md) then add letter_case WARNING and exit 1, and a [sweep](sweep.md) row is REVIEW. The rename is not counted as a new file. No name is printed.

The same alert appears when Git has the right name and your folder does not. After a teammate renamed `src` to `Src`, a pull or a branch switch cannot remove your `src` while it holds an ignored or untracked file such as `.DS_Store`, so the old name stays on disk. **Do not use `git mv` then: it would undo the rename for everyone.** Rename your copy back to the name that Git has, with nothing to commit: `mv src tmp-name`, then `mv tmp-name Src`. `git log --stat -- Src` shows who renamed it.

1. List the names on disk with `git -c core.ignoreCase=false -c core.untrackedCache=false status -uall`. They appear as untracked files, together with any that are really new. Add `--ignored` if one is missing. `git ls-files` shows the names that Git has.
2. For a file, run `git mv Stack.h stack.h`, with the name that Git has first. This works although the file was already renamed, and keeps your edits.
3. For a folder or a submodule, Git refuses that single step. Go through a name that is not in use: `git mv src tmp-name`, then `git mv tmp-name Src`. Rename a folder before the files in it.
4. Commit and push, then run the check again.

If you did not want the rename, give the file or folder its old name again. If `git mv` says `destination exists`, the clone sets `core.ignoreCase` to false. Use the two steps of a folder there. Git then also reports the new name as untracked: do not add it with `git add`, which would record both names.

Files, links, folders and submodule folders at any level are compared. An accented letter stored in its other [Unicode form](projects.md), as Finder often does, is no rename. Neither is a deleted file. When two committed names share one file on such a volume, for example `Makefile` and `makefile`, Git already reports a modification if their contents differ, and no second alert is added. A folder that Git has in two letter cases, for example after `git mv notes.h Src/notes.h` while the other files are still in `src`, does give the warning: Linux clones get two folders. The two steps for a folder join them.

The check is UNKNOWN, with exit code 2, when Jalonne cannot tell: a folder with tracked files cannot be listed, the names use letters whose case it does not know, a folder that a sparse index leaves out still holds files, or a limit is reached. The limits are 8 MiB of tracked paths, 64 folder levels and 1,000,000 entries in the folders that hold tracked files. When the changes themselves [could not be counted](#when-changes-are-unknown), the report is already incomplete and letter_case is left out. One renamed entry is enough for the warning, so run the check again after you fixed it.

The check starts no Git process. On a volume that distinguishes letter case, it reads no folder and never appears. Pause, resume and the dashboard show Git's counts only, so they do not mention such a rename.

## Submodule folders without a usable .git

A submodule folder normally holds a `.git` that leads to its own repository. If it is missing, empty or damaged, for example after a partial copy of the project or after deleting `.git/modules`, the files there belong to no repository. Git then answers for the outer project and never mentions them, even if you edited them or added new ones.

Started in the outer project, departure adds submodule_files UNKNOWN and exits 2 when such a folder holds a file. The status is UNKNOWN because nothing tells an untouched copy from your only copy of the work. No path is printed. In `git submodule status`, a leading `-` marks a folder without a repository, and a damaged `.git` stops the command with an error that names the folder. Started inside the folder, departure and [receipt](commands.md#receipt) report only repository UNKNOWN, `j pause` saves nothing and the dashboard shows no current project. [Doctor](doctor.md#submodule-folders) reports worktree UNKNOWN, and `j spec check` reports commit UNKNOWN without judging any file. All of them exit 2. Above a damaged `.git`, doctor can report worktree FAIL and exit 1 instead.

Copy the folder elsewhere before any repair. `git submodule update` can connect it to its repository again, but then replaces your edits to committed files without asking. Compare the result with your copy.

An absent folder, an empty one and one with only empty directories keep their usual result, because a clone without `--recurse-submodules` and `git submodule deinit` leave them that way. Any file counts, even an ignored one, with one exception: a regular file named exactly `.DS_Store`, which Finder on macOS adds to a folder it shows. A link with that name, a directory with that name that holds a file, and any other file beside it still count. Git does not make this exception: if `git submodule update --init` refuses the folder because it is not empty, delete the `.DS_Store` file there and run it again. The rule also applies to a link that `.gitmodules` does not declare. Each repository answers for its own submodules only, so run departure in a submodule to check the ones nested in it. If `GIT_DIR` is set, a command started inside the folder describes the repository you named, with the submodule_files line.

Jalonne stops reading a folder at the first file that counts and lets Git say whether a `.git` leads to a repository. An unreadable folder, more than 4096 submodules with a `.git`, or more than 100000 entries without a file give submodule_files UNKNOWN with `submodule folders unavailable`. The folders are examined again at the end. If one became unusable meanwhile, departure and receipt add snapshot UNKNOWN and a sweep row is UNKNOWN.

Pause, resume and the dashboard add a warning with the same words and point to `j departure`. Their exit codes and saved entries do not change, and `resume --path` and `resume --changes` do not look. Jalonne takes the submodules from the index listing it reads anyway, so a project without submodules needs no further Git process. If that listing is incomplete, for example because a filter blocks the scan, Jalonne asks Git again only when the project has a `.gitmodules` or a known submodule. Otherwise the answer is null in JSON, without a warning.

### Submodule repositories without a commit

A submodule folder can also hold a repository whose HEAD leads to no commit that Git can read: after `git init` in the folder, on a new orphan branch, or when its objects are lost. The outer Git then has nothing to compare and reports no change. Departure and receipt add submodule_commit UNKNOWN with `submodule repository without a readable commit`, a sweep row is UNKNOWN, and all of them exit 2. Pause, resume and the dashboard add a warning. No path is printed. Run `git log -1` in each submodule to find it, and copy the folder before any repair.

With a readable commit the usual rules apply: a commit other than the recorded one counts as modified, the recorded one is [compared with the cached remote branches](#submodule-commits-that-others-cannot-fetch) of the submodule, and edits and new files inside the submodule stay out of scope. This check runs last, after every scan it covers, and only if every `.git` is usable. It starts one short Git process per submodule that has a `.git`, from the outer project, with the submodule's hooks and file system monitor disabled and without fetching anything. That took about 0.7 seconds of processor time for 400 submodules on a Linux laptop. It stops at the first submodule without a commit, and the limit of 4096 applies. If the check itself fails, the report shows submodule_files UNKNOWN with `submodule folders unavailable`.

## Submodule commits that others cannot fetch

If you commit inside a submodule, record the new commit in the main project and push only the main project, the submission names a commit that exists on your machine alone. A recursive clone then fails. After `git clone --recurse-submodules` the submodule has a detached HEAD, so that commit may be on no branch at all, and the next `git submodule update` can move the folder away from it.

Departure therefore looks up each submodule commit that HEAD records in the cached remote branches of that submodule. [Receipt](commands.md#receipt) does the same for the commit on the server, and [sweep](sweep.md) for the current commit. The submodule_uncached line appears only when there is something to report, once for all submodules and without a path:

| Status | Detail | Meaning |
| --- | --- | --- |
| WARNING | `recorded submodule commit not found on a cached remote branch` | The submodule here has the commit, but none of its cached remote branches contains it. |
| UNKNOWN | `submodule history may be incomplete, recorded commit not compared` | The submodule is a shallow clone, the commit is on no cached remote branch, and the missing history could hide it. Nothing shows that [the current address sent it](#shallow-submodules) either. `git fetch --unshallow` inside it retrieves the history. |
| UNKNOWN | `submodule without a cached remote branch, recorded commit not compared` | The submodule has no remote, was never fetched, or its only remote is that same repository. |
| UNKNOWN | `recorded submodule commits not compared with cached remote branches` | A Git query failed or timed out, a remote [could not be compared](#remotes-without-an-address), or a limit was reached. |
| SKIPPED | `recorded submodule commit not in its checkout, not compared` | The submodule here does not have the commit, for example after a pull that did not fetch it. Its folder is then a staged or modified entry as well. |

First find the recorded commit. It can differ from what the submodule has checked out, for example after `git checkout main` there, and then `j departure` inside the submodule says nothing about it. Run these commands in the main project, with your own PATH, ID and branch NAME:

```sh
git submodule status --cached
git -C PATH branch -r --contains ID
git -C PATH push origin ID:refs/heads/NAME
```

The first prints the ID recorded for each submodule, which may be followed by a tag or branch name. The second prints nothing for the submodule concerned. The third publishes that commit under a new branch name and clears the warning. Push only to a repository that is yours to change, and check that others can fetch from the url in `.gitmodules`.

No server is contacted, so a WARNING does not prove that the server lacks the commit. Run `git fetch` in the submodule if someone else pushed it. A submodule cloned with `--single-branch`, or with `--depth` together with the project, can be limited to one branch, and then neither `git fetch` nor `git fetch --unshallow` brings the others. A push of the commit answers `Everything up-to-date` if it is already published, and the warning stays. When the fetch settings of a remote of the submodule leave branches out like this, the hint in departure and receipt therefore starts with these commands, with your own PATH and remote:

```sh
git -C PATH remote set-branches origin '*'
git -C PATH fetch origin
```

If the warning stays after both, nothing shows that the commit was pushed: push it as above.

A submodule pinned to a commit that only a tag or a merge request holds gives the same WARNING, because a local tag does not show that it was pushed. For a tag `v1`, this asks the server for it and keeps the answer as a remote branch name:

```sh
git -C PATH fetch origin refs/tags/v1:refs/remotes/origin/v1
```

For a merge or pull request, use the ref name of your server in the same way, such as `refs/merge-requests/12/head` or `refs/pull/12/head`. The name exists in this clone only, and a later `git fetch --prune` can remove it.

### Shallow submodules

In a shallow submodule, `git submodule update` can fetch the recorded commit by its ID when no branch leads to it any more. If it fetched with a depth, as after `git clone --shallow-submodules`, Git lists the commit in the `shallow` file of that repository, where a commit made on your machine never appears. The list proves that some server sent the commit, but not which one, and it survives a change of address. A listed commit therefore counts as found only if it came with the clone of the submodule, from the address that one of its remotes still has. Jalonne reads both from Git's log of HEAD: the clone, and the first checkout after it. An address changed through `url.*.insteadOf` alone goes unnoticed. Git can drop log entries after 90 days, and a commit fetched by its ID later has no such proof. The result is then UNKNOWN until you run `git fetch --unshallow` in that submodule.

If the address of a shallow submodule changed, get the branches and history of the new server with your own PATH:

```sh
git submodule sync
git -C PATH fetch --unshallow --prune
```

If the new server lacks the commit, the submodule stays shallow after that, but its cached remote branches have their complete history. The result is then the WARNING, and no longer UNKNOWN. A server can refuse the push from a shallow submodule with `shallow update not allowed`. Fetch the missing history from the address that sent the commit, then push:

```sh
git -C PATH fetch --unshallow OLD-ADDRESS
git -C PATH push origin ID:refs/heads/NAME
```

With `shallow = true` in `.gitmodules`, Git fetches a commit behind the branch tip without a depth and leaves no such trace. The result is then UNKNOWN in a fresh clone although you did nothing wrong, until you run `git fetch --unshallow` in that submodule.

### Submodule commits that other branches record

Another branch can record such a commit too. After `git switch main` and `git submodule update`, nothing in the checkout shows it any more, and a commit made on a detached HEAD is then only in the log of the submodule. Departure therefore compares the last commit of each other local branch with HEAD and looks up every submodule commit that only they record. The other_submodules line appears when there is something to report, once for all branches and without a name:

| Status | Detail | Meaning |
| --- | --- | --- |
| WARNING | `another local branch records a submodule commit on no cached remote branch` | The submodule here has the commit, but none of its cached remote branches contains it. |
| UNKNOWN | `submodule commits of other local branches not compared` | A Git query failed, a remote could not be compared, or a limit was reached. Switch to each branch that matters, then run `git submodule update` and departure. |
| UNKNOWN | The details for a [shallow submodule](#shallow-submodules) or one without a cached remote branch | As in the table above, with the same next step. |

To find the commit, list what each branch records, with the ID and the path of each submodule:

```sh
git for-each-ref --format='%(refname:lstrip=2)' refs/heads |
while read -r branch; do
    echo "$branch"
    git ls-tree -r --full-tree "refs/heads/$branch" | grep '^160000'
done
git -C PATH branch -r --contains ID
git -C PATH push origin ID:refs/heads/NAME
```

The second command prints nothing for the commit concerned, and the third publishes it. Do this soon if no branch of the submodule holds the commit, because Git can delete it once its log entry expires.

The warning can also come from an old branch, for example when the server squashed the submodule work and deleted its branch. Pushing the commit would then put an obsolete branch back on that server. If you no longer need your local branch, compare the commit with the main branch of the submodule first, here `main`, then delete your branch in the main project:

```sh
git -C PATH fetch origin
git -C PATH diff origin/main ID
git branch -d BRANCH
```

In the second command, lines with `+` exist only in your commit, or were changed on the server since. If one is work that you still need, push the commit instead. `git branch -d` does not look inside the submodule, so it does not replace this check. It compares the branch only with its cached upstream, or with the current branch if there is none. If it refuses, look at `git log origin/main..refs/heads/BRANCH` before you use `-D`.

A commit that the submodule here does not have adds no line: it may be a teammate's, and nothing here could publish it. Only submodules that the current index declares and that are checked out are compared, and only the last commit of each branch. [Embedded repositories](#embedded-git-repositories) and [links that leave the repository](#links-that-leave-the-repository) are still checked for the current branch only, so run departure on each branch for those. Receipt and sweep do not look at other branches.

The number of Git processes does not follow the branches. A project without submodules needs none, and one without another branch tip needs one more. Otherwise it takes four, plus four for each submodule for which another branch records a different commit, and a few more for a commit that is not found. Each different commit is looked up once. Departure compares up to 4096 branch tips and 6144 different commits. Beyond that the result is UNKNOWN, unless a compared commit already gives the WARNING.

### What the submodule check covers

A submodule that is not checked out adds no line, and neither does a link without a usable declaration, which is an [embedded repository](#embedded-git-repositories). A branch of any remote of the submodule counts, such as your own fork, even if the url in `.gitmodules` names another repository: check that others can fetch the commit from that url. A remote on a local path counts too, as it does for your own branches. The submodules inside a submodule belong to that one: run departure there. The check needs every `.git` to be usable, see [above](#submodule-folders-without-a-usable-git).

Git runs in a submodule for this check only, after its `.git` was found to lead to a repository. Jalonne names that `.git`, so Git never searches the outer project, and clears the inherited variables that select another repository, as Git does itself. Every protection of the other Git calls applies: no hook, filter, file system monitor or fetch can start, whatever the submodule configures. A submodule with one hosted remote takes three short Git processes. A commit that is not found at first takes one more, so that [wrong commit dates](#before-switching-machines) cause no alert, and a few more in a shallow submodule. Each can take 32 at most and all of them together 4096, enough for about 1300 such submodules. The search ends at the first commit that is not found, and after a query that times out.

## Submodules left behind by a pull

When a teammate updates a submodule, a plain `git pull` changes the commit that the main project records but leaves the submodule folder on the old one. Departure then counts a modified path although you edited nothing. The submodule_changes line, always SKIPPED, says how many of the modified entries are submodules, for example `1 of the modified entries is a submodule`. This includes a submodule folder that was deleted. An unmerged submodule only counts as a conflict. The line is absent without one, and says `cannot tell how many modified entries are submodules` if Git cannot list them.

Before you commit, find out which side is newer:

```sh
git diff HEAD --ignore-submodules=none --submodule
```

- Lines that start with `<`, and `(rewind)` after the commit IDs, mean that your checkout is older than the recorded commit. This is normal after a pull.
- Lines that start with `>` are commits that your checkout has and the recorded one lacks, usually your own work. Push them from the submodule, then record them with `git add`.
- `(commits not present)` means that the submodule has not fetched the recorded commit yet.

**Do not run `git commit -a` on an old checkout.** It records the old commit again and undoes your teammate's update, and later checks find nothing wrong with the result. `git submodule update` moves the folder to the recorded commit instead. Run `j departure` inside the submodule first and use the update only if it has no edits and no unpublished commits, because the update can leave such commits on no branch.

If `git submodule update` fails with `did not contain` and the ID of the commit, there are two usual causes:

- The url in `.gitmodules` changed. An existing clone keeps the old address, so run `git submodule sync`, then `git submodule update` again.
- The commit was never pushed. Ask the person who recorded it to [push it from the submodule](#submodule-commits-that-others-cannot-fetch). Nobody else can.

## When changes are unknown

Departure, receipt, sweep, pause, resume and the dashboard use the same words when Jalonne could not count the changes. Each suggested command works from any directory of the worktree. Filter names and paths are never shown.

| Cause | Next step |
| --- | --- |
| Git filters block the scan | A path selects a [clean or process filter](commands.md#git-lfs-and-other-filters), such as Git LFS. Jalonne never starts it. If you trust the filter, run `git status` yourself. |
| Path list over 8 MiB | A filter is configured, and there are too many paths to [check that none selects it](commands.md#git-lfs-and-other-filters). No filter is known to be in use. If you trust your filters, run `git status` yourself. An untracked dependency or build folder can be the reason: add it to `.gitignore`. |
| Index flags may hide edits | Look for lowercase letters and S in `git ls-files -v :/`. |
| Files outside the sparse checkout | Run `git status`. |
| Git scan timed out | Raise the [Git time limit](commands.md#git-time-limit) with `JALONNE_GIT_TIMEOUT`. `git status` shows whether Git itself is slow. |
| Git process was killed, Git could not start | The machine may be short of memory or processes. Try again, then run `j doctor`. |
| Git scan failed | Run `git status` to see the error or warning. |

The dashboard and the interactive sweep shorten the cause when the terminal is narrow. If an edited file has the skip-worktree flag, they count it but suggest `git ls-files -v :/`, because a plain `git status` can omit it.

## When a clone has no index

If the checkout at the end of `git clone` fails, for example because a Git LFS download failed, Git keeps the repository but writes no index. It then counts every file of HEAD as a staged deletion, although you staged nothing. Departure and receipt keep that count and add a hint under staged: `Do not commit, it would delete every file: Git has no index here, as after a failed checkout`. When the changes could not be counted, for example because of a filter, the hint follows that cause instead.

1. Do not commit. The commit would record the deletion of the whole project.
2. If you already created or edited files in this folder, copy them to another place. The next command replaces files that have the same name as one in HEAD.
3. Run `git restore --source=HEAD --staged --worktree :/`. It writes the files and the index. The shorter command that Git suggests after the failed clone, `git restore --source=HEAD :/`, writes no index, so the alert would stay.

If the command fails too, the cause is still there: repair the filter or the download that Git names, then run it again. A project that holds a name that Windows does not allow may fail in the same way there. This was not checked on Windows.

A clone or a linked worktree made with `--no-checkout` has no index either and gets the same hint. A project where you staged the deletion of every file has an index and gets no hint. Neither does a branch without a commit, or a command run with `GIT_DIR`, `GIT_WORK_TREE` or `GIT_INDEX_FILE` set. After `git add` in such a clone, an index exists, so the hint disappears but the other files still count as deleted: the same three steps apply.

## When Git does not finish

When the Git call of a check times out, is killed or cannot start, the detail says so: `Git check timed out, see JALONNE_GIT_TIMEOUT`, `Git process was killed` or `Git could not start`. After a timeout, raise the [Git time limit](commands.md#git-time-limit). Comparing branches and tags with cached remote branches walks the history, so it can take longer than the scan for changes. If that comparison fails, the cause follows the counts of other_branches. The same holds when Git does not finish looking for a gone upstream: the remaining branches then count as `without cached upstream`. A snapshot detail speaks of a change only when Git could read the worktree both times. A list of commits from Git that is cut short leaves the branches it covers UNKNOWN. A cut list of settings, remotes or ignored files does the same to the checks that need it, even if Git reports success.

## When every text file looks modified under WSL

If you cloned with Git for Windows and run `j departure` in WSL, the modified count can include every text file, even before you edit anything. Git for Windows may have written CRLF line endings with `core.autocrlf=true`. Git in WSL uses its own configuration and may see those line endings as changes. Check `git status` and run `git ls-files --eol` in WSL. A row with `i/lf` and `w/crlf` means the index uses LF and the working copy uses CRLF.

Review and save any real edits first. Do not commit line-ending changes just to clear the warning. Use one Git installation per checkout. For work in WSL, make a separate clone with Git inside your Linux home directory and keep the Windows checkout for Git for Windows.

## Embedded Git repositories

If you create or clone a repository inside another one, `git add` records only a link to its current commit, without its files. The outer repository then looks clean and can be pushed while that work stays on this machine. When the index holds such a link and the recorded `.gitmodules` declares no usable submodule at that path, the report adds embedded_repos WARNING. A clone needs both a path and a nonempty url, read the way Git reads them. It prints no path. Use `git ls-files --stage :/` and look for mode 160000.

To put the files in the outer repository, run `git rm --cached DIR`, move the inner `.git` directory outside the project, then add the directory again. To keep two repositories, publish the inner one and declare it with `git submodule add`.

This check reads the index and never runs Git in the inner repository. Of the others, one asks whether the [HEAD there leads to a commit](#submodule-repositories-without-a-commit). A submodule declared in `.gitmodules` with an address on another machine adds no line, and the files inside it stay outside scope. Its recorded commit is [looked up in its cached remote branches](#submodule-commits-that-others-cannot-fetch). An unreadable, unmerged or malformed recorded `.gitmodules` gives embedded_repos UNKNOWN, and so does one that a [partial clone has not fetched](#objects-that-a-partial-clone-has-not-fetched). The size of the index does not matter as long as each Git command finishes within the Git time limit. With a sparse index, links inside collapsed directories are found too, without expanding the index.

## Submodules on this machine

A declared submodule can still have a url that only works here. When the index links to a submodule whose recorded url is a path, such as `/home/me/lib`, `C:/Users/me/lib`, `lib` or `file:///home/me/lib`, the report adds local_submodules WARNING without showing the url. Publish that repository and run `git submodule set-url PATH URL` with its address. Then run `git -C PATH fetch --prune` and check again: the cached branches still describe the old address until that fetch, and could hide a commit that the published copy lacks.

A url that starts with `./`, as after `git submodule add ./DIR`, is a WARNING too. It names a place inside your repository's own address, where a push puts nothing. Git resolves a url that starts with `../` from the address of the remote. It adds no line with an SSH or HTTPS remote, and is a WARNING with a remote that is a local path or without any remote. A remote address such as `C:/Users/me/app` adds no line here. If several remotes give different answers for it, the check is UNKNOWN. The check reads the configured remotes and contacts none.

## Links that leave the repository

Git records a symbolic link as text, without the files it leads to. After `ln -s ~/libs/libft libft` and `git add libft`, the project still builds here, but a clone on another machine gets a link to nothing. When the current commit holds a link whose target is an absolute path, or climbs above the repository root, the report adds outside_links WARNING. A path that leaves the repository and comes back, such as `../project/file`, counts too, because it depends on the folder name. No path or target is printed. Find mode 120000 with `git ls-tree -r --full-tree HEAD`, then replace the link with the files themselves or with a declared submodule. A deliberate link to a system path such as `/usr/share` also warns.

A Windows path counts on every system: a target that starts with a drive letter, a colon and a slash or backslash (`C:/Users/me/data.txt`, `C:\Users\me\data.txt`), one that starts with a backslash (`\\server\share\data.txt`), or one that climbs above the root with backslashes (`..\..\data.txt`). On Linux and macOS such characters are allowed in names. A link into a folder of your project that is really named `C:`, or that starts with a backslash, therefore gets a wrong warning: you can ignore it. These forms were tested as recorded text on Linux. The exact text that Git for Windows records for a link was not checked. A backslash path that stays inside the project adds no line, although Linux and macOS cannot follow it.

Only the commit counts, not the index or the worktree: a new link appears under staged or untracked until you commit it. Jalonne reads the text of the links from local objects and never opens a target. Links that stay inside add no line, even if their target does not exist. An empty target adds none either. As in a checkout, the text ends at its first NUL byte.

Each `..` is applied to the text, starting from the folder that holds the link. If one link goes through another link to a folder and then uses `..`, the system can end up elsewhere. That rare case can be missed or reported by mistake.

outside_links is UNKNOWN when the commit cannot be listed, when it holds more than 16,384 links, or when the text of a link has 4096 bytes or more or is missing locally. In a [partial clone](#objects-that-a-partial-clone-has-not-fetched), the report says so and names a command that fetches the text. Jalonne fetches nothing. It can appear next to the warning when another link certainly leaves the repository. [Sweep](sweep.md) does not make this check.

## Objects that a partial clone has not fetched

A clone made with `--filter=blob:none` leaves out file contents until Git needs them. With a sparse checkout, that includes the text of symbolic links outside your folders, and `.gitmodules` if a non-cone pattern leaves it out. Jalonne never fetches, so outside_links or embedded_repos is UNKNOWN and the exit code is 2. `git fetch` leaves the text of links out again. It can fetch `.gitmodules` while it looks for submodules, but do not count on it. These commands contact the server and fetch only what is missing, without changing your files:

```sh
# symbolic links not fetched by this partial clone
git ls-tree -r --full-tree HEAD | awk '/^120000/{print $3}' | git cat-file --batch-check

# .gitmodules not fetched by this partial clone
git show HEAD:.gitmodules
```

Then run departure again. For [receipt](commands.md), replace HEAD with the ID in its remote_commit line if your current commit is another one. For [sweep](sweep.md), only the second command matters. Run it in the project of that row. Git fetches the links one at a time, so many of them take a while.

The report says `not fetched` only when Git confirms that a server promised every object that is missing. An object that is damaged, or that was made here and then lost, keeps the text `unreadable` or `unavailable`: run `git fsck` in that case. The confirmation reads the objects received from that server, once for the links and once for `.gitmodules`. In a very large clone it can reach the [Git time limit](commands.md#git-time-limit), which the report then names. A treeless clone (`--filter=tree:0`) that lacks whole folders also keeps the general text.

## Ignored directory

Git uses the nearest repository above the current directory. If your project has no `.git` of its own and that repository ignores it, for example in a dotfiles or coursework repository, none of its files are recorded there. The report adds directory WARNING and exits at least 1, even when the surrounding repository is clean. The [dashboard](commands.md) warns there too and suggests `j departure`.

The same warning covers a repository that ignores everything and reopens directories, with `*` then `!*/`, so that chosen files deeper down can be tracked. Git then ignores every file of your project but not its directory. It appears when the current directory holds files, Git lists none of them and an arbitrary new name there would be ignored too. A directory below such a repository that holds only compiled files (`.o`, `.obj`, `.a`, `.so`, `.d`) adds no line. One with other build output, such as a program, does.

Run the `git check-ignore` command from the report to see the rule. For a reopened directory it asks about `any-name`, a stand-in for any new file, because `.` would show the rule that reopens the directory. Then choose one:

- To keep the files in the surrounding repository, edit that rule, then add and commit them.
- If the project needs its own repository, run `git init` in the project directory, commit, add its remote and push.
- If the directory holds only build output, run the check again from the project root.

A directory with a tracked file, or with a file Git would list as untracked, adds no line, even if rules ignore other files in it: `git status --ignored .` lists those. Neither does the repository root, an empty directory that is not ignored itself, or one whose files match only rules for some names, such as `*.o`. If Git cannot answer, directory is UNKNOWN. A check with `--project` starts from the saved root and omits this line. `j receipt` adds the same WARNING or UNKNOWN and exit code. `j pause` prints a warning without changing its exit code.

## Changes shelved by a JetBrains IDE

CLion and the other JetBrains IDEs can shelve changes. This is not a Git stash: the edits leave your files and become patch files that only the IDE knows as pending work. The IDE can also shelve by itself, for example while it updates a project or switches branches. By default the shelf is usually `.idea/shelf` in the project folder. The `.gitignore` that the IDE creates in `.idea` ignores it, so `git status` and `git stash list` show nothing and a push does not send it.

Before you leave, open the Shelf tab in the IDE. It is in the Commit or Version Control tool window, depending on the version and settings. For what you still need, choose Unshelve, then commit and push. To take changes with you without committing them, export them as a patch file and copy that file.

Departure adds ide_shelf when at least one regular file with a name ending in `.patch` is below `.idea/shelf` at the top of the worktree. The check is SKIPPED and does not change the exit code: the IDE keeps changes that were already unshelved until you delete them, so a patch does not prove that work is missing from your files. Departure follows no link, opens no patch and prints no file name. It does not see a shelf that you moved elsewhere in the IDE settings, nor the `.idea` folder of a project opened in a subfolder. If a folder there cannot be read, or the search passes 2,000 entries or 8 folder levels before it finds a patch, the same row says that the search is incomplete. Receipt, sweep and pause do not look at the shelf.

## Borrowed history

A clone made with `git clone --reference` or `--shared` borrows objects from another repository, listed in `.git/objects/info/alternates`. When that object store has moved or its disk is not mounted, branch tips can still match while older commits and files are unreadable. Departure then adds objects UNKNOWN, with a fixed message that omits the path, and exits 2. The check is absent otherwise. [Doctor](doctor.md) reports the same check and [sweep](sweep.md) marks the project UNKNOWN. Restore the store or correct its path before you copy or delete either checkout.

The check opens each listed store and its pack directory. It includes nested stores and those named by `GIT_ALTERNATE_OBJECT_DIRECTORIES`. It never walks the history, so its cost does not grow with the number of commits. More than 256 entries, or nesting deeper than Git follows, also leaves the evidence incomplete. A stale entry is reported even if the clone no longer needs it. If `git fsck --connectivity-only` succeeds, you can remove that line.

Healthy partial and shallow clones never cause this check to appear, since Git leaves out their missing objects on purpose. Other missing objects are outside its scope: objects pruned from a store that still exists, unreadable pack files inside it, an empty or different repository at the same path, and damaged or deleted files in the clone's own store. Use `git fsck --connectivity-only` for those. It can take a long time on a large history.

## Automation

`j departure --json` uses schema 1 with an ordered checks array and exit_code. The live_remote check is always SKIPPED. The operation check is PASS with `none`, WARNING with a fixed description of the unfinished operation, or UNKNOWN when its state cannot be read. Reports omit paths, ref names, messages, credentials and URLs. The plain report is also suitable for a pipe. An unsuccessful named selection adds a project check with FAIL for an absent or ambiguous name and UNKNOWN for inaccessible history or inherited overrides. The override detail names one [refused variable](privacy.md#saved-sessions), never its value. An unavailable worktree, a branch whose commit cannot be read or a worktree whose saved identity changes during inspection yields repository UNKNOWN. When only the branch or commit is unreadable, the report still lists conflicts, branches, stashes and worktrees so you can find surviving work. The edit counts are UNKNOWN, and a branch or stash check that finds nothing to review is UNKNOWN instead of PASS because Git can skip damaged refs. A persistent change between the opening and closing snapshots adds snapshot UNKNOWN. When Git omits a branch it cannot read, the other_branches detail ends with `list incomplete`. The tags check reports the total, the number outside cached remote branches and the number without a commit. Either of the last two makes it WARNING. It is UNKNOWN when Git cannot answer, when a tag is missing from its list or when the list exceeds the 1 MiB reply limit, which takes more than 10,000 tags. The number of commits does not matter.

### Check reference

The JSON object has four fields: `schema` (always 1), `checks`, `exit_code` and `academic_acceptance`. The last one is always null, because Git evidence cannot confirm that a submission was accepted. Each check has three strings: `id`, `status` and `detail`. A check with advice in the plain report also has a fourth one, `hint`, as in receipt and doctor. It holds the same words. When the plain report prints several lines of advice under one check, `hint` holds them all in the same order, separated by a newline (`\n` in JSON).

Scripts should find a check by its `id`, then read its `status`. New versions can add IDs. Accept an unknown ID, but still use its status and `exit_code`. The `detail` and `hint` texts are written for people and can change, except for the counts of `staged`, `modified` and `untracked`. A hint is fixed text: capital words such as REMOTE, BRANCH or NAME stand for your own names, and it never contains a path, ref or address of yours. Show it, but do not run it as a command. Its absence does not mean that there is nothing to do.

PASS and SKIPPED leave the exit code unchanged. WARNING and FAIL give 1. UNKNOWN gives 2, even with other alerts.

| ID | Possible statuses | What the detail says |
| --- | --- | --- |
| `live_remote` | SKIPPED | No server was contacted. Always the first check. |
| `scope` | SKIPPED | Which files are not inspected. |
| `runtime` | UNKNOWN | Not enough memory. Nothing was inspected. |
| `project` | FAIL, UNKNOWN | Why `--project` could not select a project. Absent when the selection works. |
| `repository` | UNKNOWN | Git is missing or older than 2.45, cannot start, [did not finish](workspace.md#when-git-does-not-finish), the worktree is unavailable, its commit cannot be read, or it was replaced during the check. Absent otherwise. When a `.git` entry is there and Git refuses to open it, for example because another user owns the checkout, the hint points to [`j doctor`](doctor.md). The plain output of `j receipt` and `j spec check` and the `j pause` error do the same. |
| `directory` | WARNING, UNKNOWN | The surrounding repository [ignores the current directory](#ignored-directory) or every file in it, or this could not be checked. Absent otherwise. |
| `staged` | PASS, WARNING, UNKNOWN | Number of staged paths, or why they could not be counted. A hint says when the clone [has no index](#when-a-clone-has-no-index). |
| `modified` | PASS, WARNING, UNKNOWN | Number of paths with unstaged changes, or why they could not be counted. |
| `untracked` | PASS, WARNING, UNKNOWN | Number of untracked paths, or why they could not be counted. |
| `conflicts` | PASS, FAIL, UNKNOWN | Whether the index has unresolved conflicts. |
| `submodule_changes` | SKIPPED | How many of the modified entries are [submodules](#submodules-left-behind-by-a-pull). Absent without one. |
| `embedded_repos` | WARNING, UNKNOWN | The index links to an [embedded repository](#embedded-git-repositories) without its files, or this could not be checked. Absent otherwise. |
| `local_submodules` | WARNING, UNKNOWN | A declared submodule has a url that [only works on this machine](#submodules-on-this-machine), or the remotes leave that open. Absent otherwise. |
| `submodule_files` | UNKNOWN | A [submodule folder](#submodule-folders-without-a-usable-git) holds files but no usable `.git`, or the folders could not be read. Absent otherwise. |
| `submodule_uncached` | WARNING, SKIPPED, UNKNOWN | A submodule commit that HEAD records is [on no cached remote branch](#submodule-commits-that-others-cannot-fetch) of that submodule, or could not be compared. Absent otherwise. |
| `other_submodules` | WARNING, UNKNOWN | Another local branch records a submodule commit that is [on no cached remote branch](#submodule-commits-that-other-branches-record) of that submodule, or this could not be compared. Absent otherwise. |
| `outside_links` | WARNING, UNKNOWN | The current commit has a symbolic link that [leads outside the repository](#links-that-leave-the-repository), or this could not be checked. Both rows can appear. Absent otherwise. |
| `branches` | UNKNOWN | Branches could not be listed. Replaces the next two checks. |
| `current_branch` | PASS, WARNING, UNKNOWN | Current branch compared with its cached upstream, or with the cached branches of every configured remote. |
| `other_branches` | PASS, WARNING, UNKNOWN | Counts of the other local branches: total, ahead or divergent, behind, without cached upstream, whose cached upstream is gone, whose upstream is [not a branch on the server](#branches-that-follow-a-pull-or-merge-request), [left out by the fetch settings](#branches-that-a-clone-does-not-cache), whose cached upstream may be [only a local rewrite](#rewritten-history), updated by fast-import, [not naming a commit](#other-branches-and-incomplete-lists), on a cached remote branch, matching only this same repository. The last eight appear only when they are not zero. |
| `upstream_remote` | SKIPPED, UNKNOWN | The current branch relies on a remote whose fetch address or a push address is a local path, or the address cannot be read or compared with this repository. Absent otherwise. |
| `push_addresses` | SKIPPED | The current branch matches the cached upstream of a remote with [several push addresses](#several-push-addresses). Absent otherwise. |
| `other_remotes` | SKIPPED | How many other branches without an alert rely only on a remote with such a local path, or on an unreadable address. Absent otherwise. |
| `history` | UNKNOWN | History is shallow or could not be checked. Absent otherwise. |
| `objects` | UNKNOWN | An object store this clone [borrows from](#borrowed-history) is unavailable. Absent otherwise. |
| `stash` | PASS, WARNING, UNKNOWN | Whether there is a stash. |
| `operation` | PASS, WARNING, UNKNOWN | The unfinished merge, rebase or similar operation, or `none`. |
| `ide_shelf` | SKIPPED | A JetBrains IDE has [shelved changes](#changes-shelved-by-a-jetbrains-ide), or its shelf could not be searched completely. Absent otherwise. |
| `tags` | PASS, WARNING, UNKNOWN | Counts of local tags: total, outside cached remote branches, without a commit. |
| `worktrees` | PASS, WARNING, UNKNOWN | Whether there are other linked worktrees. |
| `submodule_commit` | UNKNOWN | A submodule repository has [no commit that Git can read](#submodule-repositories-without-a-commit). Absent otherwise. |
| `letter_case` | WARNING, UNKNOWN | A tracked file or folder was [renamed by letter case only](#names-that-differ-only-by-letter-case), or this could not be checked. Absent otherwise. |
| `snapshot` | UNKNOWN | The worktree changed or a branch got unpublished commits during the check, or they could not be read again. Absent otherwise. |

A check that cannot run is absent. `repository` can appear twice. [`j receipt`](specifications/receipt.md#check-reference) reports the same unstaged changes under the ID `unstaged`, without a count. Both names are kept so that existing scripts still work.

### Exit codes

| Exit | Meaning |
| --- | --- |
| 0 | No local alerts in the inspected scope |
| 1 | Review an ignored directory, local changes, conflicts, embedded repositories, local submodules, submodule commits on no cached remote branch, links that leave the repository, branches, stashes, tags, unfinished operations or other checkouts, or check the project name |
| 2 | Evidence incomplete, possibly alongside other alerts |
| 64 | Invalid arguments |

Run `python3 -B tests/departure.py ./j` after building to exercise disposable repositories, including a disconnected remote, a divergent history and a merge conflict seen from a nested directory.
