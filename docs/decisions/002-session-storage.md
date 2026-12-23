# 002. Bounded local session history

Use a private versioned file for at most 32 entries. Reading and replacing a few hundred KiB requires neither an index nor a background service. Revisit SQLite if project queries or history grow beyond this model.

The format includes a magic header, bounded NUL-delimited strings, big-endian integers and a checksum for accidental corruption. A process lock serializes changes. Writers sync a private temporary file and rename it in the same directory. Readers see a complete old or new snapshot. A file replaced or removed just after a reader opened it has no remaining name and still holds the complete old snapshot, so reads accept a link count of zero. A file with more than one hard link is always refused, and lock and temporary files must have exactly one name. If a filesystem quota or file-size resource limit prevents an update, the state-writing command returns 2, preserves the previous snapshot and removes the private temporary file created for that attempt. This does not change the on-disk format. The checksum provides no authentication. Permissions protect ordinary access. The file is unencrypted.

A forced stop can leave a PID-named temporary file. On a later name collision, try a bounded sequence of suffixed names with exclusive creation instead of removing or reusing the existing object. Retry only when a candidate already exists, validate every newly created private file and clean up only that file after an error. This preserves the old complete state and avoids following or deleting a symlink, directory, FIFO or temporary file that another process may still own. The bounded sequence fails closed when every candidate is occupied. Orphans may remain until the user removes them; Jalonne performs no automatic garbage collection.

After renaming or removing the session file, writers sync the state directory so that the change survives a power loss. They also sync each parent in which they create a missing directory. A parent that grants search but not read permission cannot be opened for syncing; the save continues, and the durability of that new directory depends on the filesystem. If the final sync fails, the change is already visible but its durability is unknown. As with a late close failure, the command returns 2 and keeps the change; check `j recent` before retrying. A filesystem that reports directory sync as unsupported (EINVAL or ENOTSUP) does not cause a failure, and durability there depends on that filesystem. On macOS, fsync hands data to the drive without forcing the drive to flush its own cache, so a power loss can still discard a recent change. Jalonne does not request the slower F_FULLFSYNC. The project index can be rebuilt by a scan, so its writer syncs the file but not the directory.

Writers poll for the lock every 10 ms and give up after 10 seconds of monotonic time, the same bound as a Git subprocess. A stopped process or stalled storage then produces exit 2 instead of a silent hang. Jalonne never breaks a lock because it cannot tell a slow writer from a stuck one. Polling needs no signal timer, but the kernel does not queue waiting writers, so their order is unspecified and a writer can time out under sustained contention.

A pause within the same root intentionally replaces the previous snapshot. Refuse to overwrite corrupt or unsafe state. The file is local to one user and device. An absolute path alone cannot authenticate a replacement repository.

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

`forget --all` does not decode the history it removes. This is the only way the CLI discards a damaged or incompatible file, including one written by a newer format. The file must still pass the ownership, type, mode and link checks. Every other command refuses it and leaves its bytes unchanged.

## Inherited Git settings

Changing directories with Git's `-C` cannot isolate a saved worktree from a hook's index, repository or object store. Refuse ambiguous inspections before calling Git for a saved session. Preserve alternate indexes for commands explicitly targeting the current directory. Drop `GIT_CONFIG` in the Git child so filter detection reads configuration consistently with status.
