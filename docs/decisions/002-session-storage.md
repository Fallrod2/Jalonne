# 002. Bounded local session history

Use a private versioned file for at most 32 entries. Reading and replacing a few hundred KiB requires neither an index nor a background service. Revisit SQLite if project queries or history grow beyond this model.

The format includes a magic header, bounded NUL-delimited strings, big-endian integers and a checksum for accidental corruption. A process lock serializes changes. Writers sync a private temporary file and rename it in the same directory. Readers see a complete old or new snapshot. A file replaced or removed just after a reader opened it has no remaining name and still holds the complete old snapshot, so reads accept a link count of zero. A file with more than one hard link is always refused, and lock and temporary files must have exactly one name. If a filesystem quota or file-size resource limit prevents an update, the state-writing command returns 2, preserves the previous snapshot and removes the private temporary file created for that attempt. This does not change the on-disk format. The checksum provides no authentication. Permissions protect ordinary access. The file is unencrypted.

A forced stop can leave a PID-named temporary file. On a later name collision, try a bounded sequence of suffixed names with exclusive creation instead of removing or reusing the existing object. Retry only when a candidate already exists, validate every newly created private file and clean up only that file after an error. This preserves the old complete state and avoids following or deleting a symlink, directory, FIFO or temporary file that another process may still own. The bounded sequence fails closed when every candidate is occupied. Orphans remain until a successful `forget` or manual removal. No other command collects them.

After renaming or removing the session file, writers sync the state directory so that the change survives a power loss. They also sync each parent in which they create a missing directory. A parent that grants search but not read permission cannot be opened for syncing; the save continues, and the durability of that new directory depends on the filesystem. If the final sync fails, the change is already visible but its durability is unknown. As with a late close failure, the command returns 2 and keeps the change; check `j recent` before retrying. A filesystem that reports directory sync as unsupported (EINVAL or ENOTSUP) does not cause a failure, and durability there depends on that filesystem. On macOS, fsync hands data to the drive without forcing the drive to flush its own cache, so a power loss can still discard a recent change. Jalonne does not request the slower F_FULLFSYNC. The project index can be rebuilt by a scan, so its writer syncs the file but not the directory.

Writers poll for the lock every 10 ms and give up after 10 seconds of monotonic time, the same bound as a Git subprocess. A stopped process or stalled storage then produces exit 2 instead of a silent hang. Jalonne never breaks a lock because it cannot tell a slow writer from a stuck one. Polling needs no signal timer, but the kernel does not queue waiting writers, so their order is unspecified and a writer can time out under sustained contention.

A pause within the same root intentionally replaces the previous snapshot. Refuse to overwrite corrupt or unsafe state. The file is local to one user and device. An absolute path alone cannot authenticate a replacement repository.

## Symlinks above the state directory

Some systems and network homes reach `HOME` through a link, such as `/home` to `/var/home`. Refusing every link made saving impossible there. Jalonne follows a link in the `XDG_STATE_HOME` or `HOME` path only when all of these hold:

- Root or the effective user owns the link.
- The directory holding it is owned by root and not writable by group or others, even with the sticky bit. No unprivileged account can then swap the link.
- The link is not the final `jarvis` component. That directory, the session file, the lock, the index and temporaries still refuse links.

The walk opens the target one component at a time, applies the same rule to further links and stops after 8 of them. The worktree containment check therefore compares the directories actually traversed. A target containing `..` is refused. A missing target is an error instead of an empty history, and nothing is created through it.

The archive installer applies the same rule to links above its `bin` directory, which, like `j`, must not be a link.

A link you placed in your own directory stays refused; set `XDG_STATE_HOME` to the physical path instead. Where root ownership is not visible, as in some user namespaces, links stay refused. Access control lists that do not appear in the mode bits, as on macOS, are not inspected.

## Reading context at startup

The dashboard scans the current worktree only. It displays the latest saved counts for other projects, without contacting remotes or reopening each project. Showing an individual note requires an explicit action. Browsing uses POSIX terminal handling and a separate screen, so there is no UI runtime dependency.

## Presentation and compatibility

Jalonne keeps the existing state directory, session and index signatures, checklist header and command name across the display name change. Switching between 0.2.0 and 0.3.0 therefore needs no migration. Human-readable banners identify the build. Automation should consume the documented JSON fields.

## Named selection and note updates

Use exact component suffixes over the at most 32 saved roots. Session numbers change when users pause another project. Only a unique saved name or path may trigger inspection. A missing worktree still counts when detecting ties. There is no new identifier, fuzzy fallback, filesystem search or change to the on-disk format.

Resolve `--keep-note` inside the writer lock so a concurrent save cannot be overwritten with a stale note read earlier. Complete bounded standard input before accessing Git or taking a lock. Reject an empty stream to protect the old note against an accidentally empty producer. An explicit plain pause remains the way to clear a note while keeping a session.

## Removing a session by name

A session number from a previous read can identify a different project by the time the writer acquires its lock. Resolve names against the freshly loaded history under that lock. An ambiguous or absent name returns before any rewrite. Reserve removal of all entries for an explicit `--all`. Share component matching with resume and keep stale paths eligible without probing the filesystem.

## Removing everything

`forget --all` is a request to erase saved context, so it also covers what a stopped writer left behind. Under the writer lock it removes regular files owned by the user, with exactly one link, named `.sessions.PID` or `.sessions.PID.N` with N from 1 to 63. Session writers create these names only while holding that lock. It removes no other object. A matching symlink, directory, special file, hard link or another user's file stays, the command says so without printing names, and still returns 0 because the history is gone. Project index temporaries belong to a different writer and stay. A removal failure returns 2 before the history file is touched.

The same command decodes the history it removes only to report how many entries it held, and removes it even when that fails. This is the only way the CLI discards a damaged or incompatible file, including one written by a newer format. The file must still pass the ownership, type, mode and link checks. Every other command refuses it and leaves its bytes unchanged.

## Removing one session erases leftover copies

This replaces the earlier decision that only `forget --all` collects leftover session temporaries. A temporary left by a stopped writer is a copy of the whole history, so it could still hold a note after `forget N` or `forget --project` reported that its entry was removed.

Forgetting one entry now removes the same files as `forget --all`, under the same writer lock and with the same owner, type, link and name checks. It keeps the history entries of every other project, and entries that fail the checks stay with the same warning. The copies go only once the selected entry is found, and before the history is rewritten. If one cannot be removed, the command returns 2 and the entry stays listed. A number or name without a match, or unreadable history, removes nothing.

Every leftover goes, not only those holding the selected entry. A partly written copy cannot be decoded to find out, and a rewritten copy would serve no purpose because no command reads these files. The cost is that a note from an interrupted pause of another project, which was never reported as saved, is erased too. Pause still collects nothing: it was not asked to erase anything.

## Inherited Git settings

Changing directories with Git's `-C` cannot isolate a saved worktree from a hook's index, repository or object store. Refuse ambiguous inspections before calling Git for a saved session. Preserve alternate indexes for commands explicitly targeting the current directory. Drop `GIT_CONFIG` in the Git child so filter detection reads configuration consistently with status.
