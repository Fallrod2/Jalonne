# Check your setup

Run `j doctor` from any directory to check the Git executable and Jalonne session storage. Run it in a trusted clone for additional worktree checks. It does not initialize directories, change permissions, open notes for display, scan files for changes, prompt for credentials or test network connectivity.

| Check | What to do if it needs attention |
| --- | --- |
| git | Ensure Git 2.45 or newer is available on PATH. The check runs the same Git flags used by passive inspections. |
| worktree | Outside a clone this is optional and skipped. UNKNOWN means a repository seems to be present but Git cannot open it. Check its ownership and that you trust its metadata, then run `git status` there to see why. |
| metadata | Git cannot read the index or the HEAD tree, so departure, sweep and receipt cannot inspect this clone. Run `git status` there to see the Git error. Keep a copy of the clone, including uncommitted files, before repairing anything. UNKNOWN means the inspection did not finish, or that a partial clone has not fetched the HEAD trees yet. Doctor never fetches them. |
| filters | External clean or process filters, including global Git LFS configuration, prevent a passive status scan. Inspect your own Git configuration before changing anything. |
| remotes | A remote without a URL does not count, even if Git lists it because of another setting such as a global `remote.origin.prune`. Several remotes pass when the current branch has a usable upstream on a remote with a URL and no different push remote: plain `j receipt` then follows that upstream. Otherwise check the intended destination with the repository owner and use `j receipt --remote NAME --branch BRANCH`, or `--tag TAG`. `--remote` alone ignores the upstream branch name and looks for the current local branch name. |
| upstream | Check tracking configuration. A detached HEAD, unborn branch or missing cached ref can leave this unavailable. An explicit target lets receipt query a remote independently. |
| environment | Shown only when Git repository path overrides such as `GIT_DIR` or `GIT_INDEX_FILE`, or `GIT_CONFIG`, `GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_KEY_*` or `GIT_CONFIG_VALUE_*` are set, even empty. Resume, sweep and `departure --project` refuse them, and pause refuses those that [do not match the current worktree](workspace.md#pause-from-a-git-hook). Unset them or leave the Git hook. Worktree checks in the same run follow any override Git honors, so they may describe another repository. |
| state | Check that the [state directory](privacy.md) belongs to you, has mode 0700 and is reached without an [untrusted symlink](decisions/002-session-storage.md#symlinks-above-the-state-directory). If you created that symlink yourself, set `XDG_STATE_HOME` to the physical path that `cd ~/.local/state && pwd -P` prints. `HOME` or `XDG_STATE_HOME` must be an absolute path. You need write and search permission on the directory, or on its closest existing parent before the first save. An existing `.lock` must be a regular file you own with mode 0600 and a single link. A missing directory that can be created is normal before the first save. Doctor checks this without creating or changing anything. FAIL also means the state directory is inside the current worktree, for example when your home directory is itself a Git repository. Pause refuses to save there. Set `XDG_STATE_HOME` to an absolute directory outside the worktree, and keep the same value for later commands. Run doctor in each project, because this depends on the worktree. UNKNOWN means Git did not give the worktree path needed for this comparison. A full disk or a quota can still refuse a save. |
| history | Back up the private session file before troubleshooting. Check ownership and mode 0600. A truncated, modified or incompatible file can also fail validation. See [recover damaged history](workspace.md#recover-damaged-history). |

The storage check reads existing session metadata and validates its format. It cannot confirm future writes will succeed. It does not inspect the project search index. When Git cannot open a repository, the worktree probe looks for a `.git` entry in the current directory and its parents, within the ceiling and filesystem limits Git uses. If one exists, or a parent cannot be inspected, the check is UNKNOWN and the command exits 2. Otherwise it is skipped. An empty `.git` directory does not count, as in Git. A bare repository has no `.git` entry, so it is skipped even when damaged. A cached upstream can be stale even with a passing check.

The metadata probe compares the index with the HEAD tree through Git and ignores any differences. It reads no worktree file. A branch without commits has no tree, so only its index is read. A passing check is not a full integrity check: Git can skip unchanged subdirectories, and file contents and older commits are not read. Use `git fsck` for that.

Each Git probe accepts only complete LF-terminated records in its expected format. A truncated reply, missing terminator or malformed record makes the affected check UNKNOWN and the command exit 2. Doctor reports a generic detail instead of relaying the rejected Git output, which can contain private repository data.

## Automation

`j doctor --json` emits one schema 1 object with `checks` and `exit_code`. Each check includes `id`, `status` and `detail`. Check the status by ID. Tests that require an unavailable prerequisite may be omitted. Results omit paths, URLs, refs and notes. Reply validation adds no fields or status values.

- 0 means no alerts, including optional skipped checks.
- 1 means at least one warning or failure needs review.
- 2 means an inspection was incomplete or output failed.
- 64 means invalid arguments.
