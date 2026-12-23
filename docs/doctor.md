# Check your setup

Run `j doctor` from any directory to check the Git executable and Jalonne session storage. Run it in a trusted clone for additional worktree checks. It does not initialize directories, change permissions, open notes for display, scan files for changes, prompt for credentials or test network connectivity.

| Check | What to do if it needs attention |
| --- | --- |
| git | Ensure Git 2.45 or newer is available on PATH. The check runs the same Git flags used by passive inspections. |
| worktree | Outside a clone this is optional. If you expected a worktree, check that Git can open it and that you trust its metadata. |
| filters | External clean or process filters, including global Git LFS configuration, prevent a passive status scan. Inspect your own Git configuration before changing anything. |
| clone | Shown only for a shallow clone or when Git cannot tell. Sweep, departure and the dashboard can confirm equal commits, but not ahead or behind counts. `git fetch --unshallow` contacts the remote and retrieves the full history. |
| remotes | Check the intended destination with the repository owner. Use `j receipt --remote NAME --branch BRANCH` when you have several options. |
| upstream | Check tracking configuration. A detached HEAD, unborn branch or missing cached ref can leave this unavailable. An explicit target lets receipt query a remote independently. |
| objects | Shown only when an object store this clone [borrows from](departure.md#borrowed-history) is unavailable. Restore it or correct `.git/objects/info/alternates` before you copy or delete the clone. |
| state | Check that the [state directory](privacy.md) belongs to you, has mode 0700 and uses no symlinks. A missing directory is normal before the first save. |
| history | Back up the private session file before troubleshooting. Check ownership and mode 0600. A truncated, modified or incompatible file can also fail validation. |

The storage check reads existing session metadata and validates its format. It cannot confirm future writes will succeed. It does not inspect the project search index. The worktree probe reports a missing or inaccessible Git context as skipped when Git cannot distinguish the two. A cached upstream can be stale even with a passing check.

Each Git probe accepts only complete LF-terminated records in its expected format. A truncated reply, missing terminator or malformed record makes the affected check UNKNOWN and the command exit 2. Doctor reports a generic detail instead of relaying the rejected Git output, which can contain private repository data.

## Automation

`j doctor --json` emits one schema 1 object with `checks` and `exit_code`. Each check includes `id`, `status` and `detail`. Check the status by ID. Tests that require an unavailable prerequisite may be omitted. The objects check appears only as UNKNOWN. Results omit paths, URLs, refs and notes. Reply validation adds no fields or status values.

- 0 means no alerts, including optional skipped checks.
- 1 means at least one warning or failure needs review.
- 2 means an inspection was incomplete or output failed.
- 64 means invalid arguments.
