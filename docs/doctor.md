# Check your setup

Run `j doctor` from any directory to check the Git executable and Jalonne session storage. Run it in a trusted clone for additional worktree checks. It does not initialize directories, change permissions, open notes for display, compare files for changes, prompt for credentials or test network connectivity.

| Check | What to do if it needs attention |
| --- | --- |
| git | Ensure Git 2.45 or newer is available in an absolute PATH entry. [Relative and empty entries are skipped](privacy.md). The check runs the same Git flags used by passive inspections. FAIL names the version of an older Git, which hides any newer one later on PATH: put the [newer Git first](distribution.md#git-older-than-245-on-macos). It says when no Git was found. A Git that refuses one of the required options and gives no readable older version gets a general message. Any other failure of this check, such as a syntax error in your Git configuration, says that Git cannot start: run `git version` to see why and check your user configuration. |
| worktree | Outside a clone this is optional and skipped. UNKNOWN means a repository seems to be present but Git cannot open it. Check its ownership and that you trust its metadata, then run `git status` there to see why. If Git reports an unknown repository extension or version, a newer Git may have written it. For example, Git 2.48 and later can set `extensions.relativeWorktrees`. Use a newer Git there instead of editing the configuration. UNKNOWN also means that you are in a [submodule folder without its `.git`](#submodule-folders), that [the current folder was deleted](#deleted-current-folder), or that [a setting hides the checkout](#settings-that-hide-a-checkout). FAIL means the nearest `.git` is unusable, as explained below. |
| metadata | Git cannot read the index or the HEAD tree, so departure, sweep and receipt cannot inspect this clone. Run `git status` there to see the Git error. Keep a copy of the clone, including uncommitted files, before repairing anything. UNKNOWN means the inspection did not finish, or that a partial clone has not fetched the HEAD trees yet. Doctor never fetches them. It also means that Git printed an error but could continue, often because of a [damaged cache file](#damaged-cache-files). |
| filters | External clean or process filters, including global Git LFS configuration, prevent a passive status scan in clones where a path [selects one](commands.md#git-lfs-and-other-filters). When filters are configured, doctor asks Git for the `filter` attribute of every tracked and untracked file, as departure does before its scan, and starts no filter. PASS means that none is configured, or that no file here uses one. WARNING means that a file selects one or that this cannot be proven, for example in a sparse index. With a path list over 8 MiB it names that limit instead. If you trust the filter, run `git status` yourself to see your changes. Inspect your own Git configuration before changing anything. |
| clone | Shown only for a shallow clone or when Git cannot tell. Sweep, departure and the dashboard can confirm equal commits, but not ahead or behind counts. The detail names `git fetch --unshallow`, which contacts the remote and retrieves the full history. In a clone that [writes outside `refs/remotes`](departure.md#clones-that-write-outside-refsremotes), it names a fetch that leaves your local branches alone. If the fetch settings cannot be read, it names no command. |
| remotes | A remote without a URL does not count, even if Git lists it because of another setting such as a global `remote.origin.prune`. With a single remote that has a URL, this is WARNING when the current branch has a usable upstream but plain `j receipt` still [cannot choose a target](#one-remote-that-plain-receipt-does-not-choose). Several remotes pass when the current branch has a usable upstream on a remote with a URL and no different push remote: plain `j receipt` then follows that upstream. In both cases, [several or different addresses](#several-or-different-addresses) of that remote give WARNING. Otherwise check the intended destination with the repository owner and use `j receipt --remote NAME --branch BRANCH`, or `--tag TAG`. `--remote` alone ignores the upstream branch name and looks for the current local branch name. |
| upstream | Check tracking configuration. A detached HEAD, unborn branch or missing cached ref can leave this unavailable. It is also WARNING when a [negative refspec excludes the branch](departure.md#branches-that-a-negative-refspec-excludes), because no fetch updates its cached copy: the hint gives the commands that end this. An explicit target lets receipt query a remote independently. |
| environment | Shown only when Git repository path overrides such as `GIT_DIR` or `GIT_INDEX_FILE`, or `GIT_CONFIG`, `GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_KEY_*` or `GIT_CONFIG_VALUE_*` are set, even empty. Resume, sweep and `departure --project` refuse them, and pause refuses those that [do not match the current worktree](workspace.md#pause-from-a-git-hook). Unset them or leave the Git hook. Worktree checks in the same run follow any override Git honors, so they may describe another repository. |
| objects | Shown only when an object store this clone [borrows from](departure.md#borrowed-history) is unavailable. Restore it or correct `.git/objects/info/alternates` before you copy or delete the clone. |
| state | Check that the [state directory](privacy.md) belongs to you, has mode 0700 and is reached without an [untrusted symlink](decisions/002-session-storage.md#symlinks-above-the-state-directory). If you created that symlink yourself, set `XDG_STATE_HOME` to the physical path that `cd ~/.local/state && pwd -P` prints. `HOME` or `XDG_STATE_HOME` must be an absolute path. You need write and search permission on the directory, or on its closest existing parent before the first save. An existing `.lock` must be a regular file you own with mode 0600 and a single link. Doctor also takes and releases a read lock on it without waiting. FAIL means that [the filesystem does not support locks](workspace.md#when-storage-fails). Before the first save there is no `.lock` to try, so PASS does not cover this. A missing directory that can be created is normal before the first save. Doctor checks this without creating or changing anything. FAIL also means the state directory is inside the current worktree, for example when your home directory is itself a Git repository. Pause refuses to save there. Set `XDG_STATE_HOME` to an absolute directory outside the worktree, and keep the same value for later commands. Run doctor in each project, because this depends on the worktree. UNKNOWN means Git did not give the worktree path needed for this comparison. A full disk or a quota can still refuse a save. |
| history | The detail says which problem it is and where `sessions.v1` is, in a fixed text without your real path. Back up that file before troubleshooting. An unsafe one must be a regular file you own, with mode 0600 and a single link. A truncated, modified or incompatible one fails validation. See [recover damaged history](workspace.md#recover-damaged-history). |

The storage check reads existing session metadata and validates its format. It cannot confirm future writes will succeed. It does not inspect the project search index. When Git cannot open a repository, the worktree probe looks for a `.git` entry in the current directory and its parents, within the ceiling and filesystem limits Git uses. If one exists, or a parent cannot be inspected, the check is UNKNOWN and the command exits 2. Otherwise it is skipped. An empty `.git` directory does not count, as in Git. A bare repository has no `.git` entry of its own, so without one in its parents it is skipped even when damaged. A cached upstream can be stale even with a passing check.

## One remote that plain receipt does not choose

Doctor asks the same question as `j receipt` without options. With one remote and a usable upstream, the remotes check is WARNING and doctor exits 1 when one of these settings leaves the target open:

- `remote.pushDefault` or `branch.NAME.pushRemote` names another remote. A global `remote.pushDefault=fork` has this effect in every clone that only has `origin`.
- `branch.NAME.merge` has several values, or one that is not a branch.
- A `remote.NAME.push` refspec sends the current branch to another ref than its upstream.
- `push.default` is `current` or `matching` and the upstream branch has another name.
- The remote has a name that receipt does not accept, such as `me/fork`. `--remote` refuses it too: rename it with `git remote rename me/fork NAME`.

The other settings can be intentional. Pass the destination yourself with `j receipt --remote NAME --branch BRANCH`, or `--tag TAG`. To find the setting, run `git config --show-origin --get-regexp 'push|merge'` in the clone. A branch without a usable upstream and a detached HEAD only get the upstream warning, except when the branch is configured to follow a remote that has no URL, for example after `branch.NAME.remote` kept an old name. Receipt refuses that branch, so remotes is WARNING too, with the advice to use `--remote`. If a setting cannot be read, the remotes check is UNKNOWN and doctor exits 2.

### Several or different addresses

Receipt compares one address, so it refuses a remote that has several, or that pushes elsewhere because of `remote.NAME.pushurl` or a `pushInsteadOf` rule. Doctor then reports remotes WARNING with `multiple or different fetch and push URLs`, with or without a usable upstream, and exits 1. Its hint is the one receipt gives: [add the push address as a second remote](commands.md#different-fetch-and-push-addresses). It is also WARNING when that remote exists only in your global Git configuration, because receipt needs one in the clone: add it with `git remote add`. If the addresses cannot be read, the check is UNKNOWN and doctor exits 2. No address is printed.

## Bare repository layout

Jalonne [does not open a bare repository from its files](privacy.md): name it with `GIT_DIR`. When Git refuses the current directory, Jalonne looks from there upwards, before any `.git` entry, for a folder with a `HEAD` file that holds a ref or a commit ID, an `objects` directory and a `refs` directory. It reads the start of `HEAD`, runs no Git command on that folder and reads none of its configuration. If it finds one, plain `j spec check`, the doctor worktree row and the dashboard text say so. The doctor row appears when a `.git` entry exists further up, as beside a `.bare` directory. Statuses, exit codes and JSON fields do not change.

The layout proves nothing about the folder. It can be damaged, or be ordinary files that someone committed to a project. Set `GIT_DIR` only for a repository you trust, because Git then follows its configuration, which can run commands. A folder that lacks one of these entries keeps the usual message.

## Settings that hide a checkout

Git can open a repository and still treat your files as outside it. Departure, receipt and pause then refuse to work. Doctor reports worktree UNKNOWN, and the [dashboard](commands.md#dashboard) suggests `j doctor`. Both exit 2 in two cases:

- `core.worktree` names a directory that does not contain the current one, as in a copy of a checkout that still names the original.
- `core.bare` is true but the repository still has an index, as in an ordinary clone that someone marked as bare.

Run the `git config --show-origin` command from the detail to see the value and the file that sets it. Keep a copy of the directory, including `.git`, before changing the setting. Until `core.worktree` is corrected, Git commands that write files can change the directory it names instead of this one.

Neither case applies inside a Git directory, in a bare repository without an index, in a repository directory named `.bare` even with an old index, and when `GIT_DIR` or `GIT_WORK_TREE` is set.

## Git does not finish

When Git times out, is killed or cannot start during a check, the detail names that cause instead of advice about the clone. After `Git check timed out, see JALONNE_GIT_TIMEOUT`, raise the [Git time limit](commands.md#git-time-limit) and run doctor again. The metadata check reads the whole index and HEAD tree, so it can be the slowest one.

## Deleted current folder

A terminal can stay in a folder that was removed, for example after you delete a project and clone it again at the same path from another window. Entering the path again with `cd` reaches the new folder. When the system confirms that the current folder no longer exists, doctor says so in the worktree row, and departure, receipt, `spec check`, pause and the dashboard replace their usual advice about Git with the same message. Statuses, exit codes and JSON fields do not change, and no path is printed. In departure, receipt and `spec check` the advice appears in plain output only.

The metadata probe compares the index with the HEAD tree through Git and ignores any differences. It reads no worktree file. A branch without commits has no tree, so only its index is read. A passing check is not a full integrity check: Git can skip unchanged subdirectories, and file contents and older commits are not read. Use `git fsck` for that.

When a `.git` entry is damaged, Git can silently pass over it and use a repository in a parent directory. Every Git command run there then describes that outer project. Doctor compares the repository Git selected with the `.git` entries from the current directory upwards. If a nearer one is unusable, worktree is FAIL, the exit code is 1 and the metadata, filters, remotes and upstream checks are omitted because they would describe the wrong project. The other Jalonne checks refuse that directory too. Keep a copy of the whole directory, including `.git`, before repairing or cloning again. An empty `.git` directory is not reported. The comparison is skipped when `GIT_DIR` is set, because that names the repository explicitly. Doctor reads only the type and identity of each entry and whether a directory is empty. It never prints a path or any content.

## Damaged cache files

Git keeps optional files that only make it faster: the commit-graph in `.git/objects/info` and the multi-pack-index in `.git/objects/pack`. When one is empty or cut short, Git prints an error, ignores the file and continues. Jalonne cannot tell what Git left out after an error, so departure, receipt and sweep report UNKNOWN. Doctor then reports metadata UNKNOWN with `Git printed an error but could continue, see git status` and exits 2. Another unexpected Git error or warning gives the same result, while warnings known to be harmless do not.

Run `git status` in the clone to see the error, which often names the file. Keep a copy of the whole clone first, including `.git` and uncommitted files, because the cause can be a full or failing disk that also damaged other files. Git can rebuild both files from the commits and packs. In the clone, move the damaged file out of `.git`, or both when the error names neither, then run `git commit-graph write --reachable` or `git multi-pack-index write`. The clone also works without them. Run `git fsck` to check the rest, then `j doctor` again.

## Files beginning with `._` in `.git`

On an exFAT or FAT disk, such as a USB disk, macOS can store extra attributes in a second file whose name starts with `._`. Beside a pack, `.git/objects/pack/._pack-ID.idx` looks to Git like another index. Git prints `error: non-monotonic index` with that name, and departure, sweep and the doctor metadata check report UNKNOWN. These `._` files hold no Git data. The pack files are the ones without the prefix.

Keep a copy of the whole clone first. From the top of the clone, list the files and check the one that Git names, with its real name in place of `ID`:

```sh
ls -a .git/objects/pack
od -A n -t x1 -N 4 '.git/objects/pack/._pack-ID.idx'
```

Such a file starts with `00 05 16 07`. Move it out of `.git`, here to the folder above the clone, and do the same for each other `._pack-` file that starts with these bytes:

```sh
mv -n '.git/objects/pack/._pack-ID.idx' ..
```

Leave the files without `._` where they are. A file with other first bytes is something else: keep it and check the disk. Then run `git status` and `j doctor` again. The files can come back while the clone stays on that disk, so work in a clone on the internal disk.

Also avoid a clone in a folder that iCloud Drive or another service synchronizes, such as Desktop or Documents when macOS synchronizes them. The service can add [second copies of branch or tag files](departure.md#second-copies-of-a-branch-or-tag-file) inside `.git`. Move work between machines with `git push` and `git pull` instead.

## Submodule folders

In a submodule folder that holds files but no `.git`, Git describes the outer project. Doctor then reports worktree UNKNOWN with `submodule folder without a usable .git, Git only sees the outer project`, omits the checks that would describe that project and exits 2. See [what to do first](departure.md#submodule-folders-without-a-usable-git). An empty folder, as left by a clone without `--recurse-submodules`, is part of the outer project and keeps its usual result. If the index cannot be read from a subdirectory, nothing tells whether it is such a folder: worktree is UNKNOWN and the other checks still run. Started at the top of the project, doctor does not look for these folders. Run `j departure` for that.

Each Git probe accepts only complete records in its expected format, each ended by a newline or, for settings and file names, by a NUL byte. A truncated reply, missing terminator or malformed record makes the affected check UNKNOWN and the command exit 2. Doctor reports a generic detail instead of relaying the rejected Git output, which can contain private repository data.

## Automation

`j doctor --json` emits one schema 1 object with `checks` and `exit_code`. Each check includes `id`, `status` and `detail`. An upstream left out by the fetch settings and a remote with several or different addresses add `hint`, a fixed text with the next step. [Departure](departure.md#check-reference) uses the same field for the advice of its plain report, where it can hold several lines. Check the status by ID. Tests that require an unavailable prerequisite may be omitted. The objects check appears only as UNKNOWN. Results omit paths, URLs, refs and notes. Reply validation adds no fields or status values.

Scripts should find a check by its `id`, then read its `status`. New versions can add IDs. Accept an unknown ID, but still use its status and `exit_code`. The `detail` text is written for people and can change. Unlike departure and receipt, doctor has no `academic_acceptance` field.

| ID | Possible statuses |
| --- | --- |
| `git` | PASS, FAIL, UNKNOWN |
| `worktree` | PASS, FAIL, SKIPPED, UNKNOWN |
| `metadata` | PASS, FAIL, UNKNOWN |
| `filters` | PASS, WARNING, UNKNOWN |
| `clone` | WARNING, UNKNOWN |
| `remotes` | PASS, WARNING, UNKNOWN |
| `upstream` | PASS, WARNING, UNKNOWN |
| `environment` | WARNING |
| `objects` | UNKNOWN |
| `state` | PASS, FAIL, SKIPPED, UNKNOWN |
| `history` | PASS, FAIL, SKIPPED, UNKNOWN |

The `worktree` check needs a supported Git. The `metadata`, `filters`, `clone`, `remotes`, `upstream` and `objects` checks need `worktree` to pass. They are absent otherwise. Exit codes are the same with and without `--json`.

- 0 means no alerts, including optional skipped checks.
- 1 means at least one warning or failure needs review.
- 2 means an inspection was incomplete or output failed.
- 64 means invalid arguments.
