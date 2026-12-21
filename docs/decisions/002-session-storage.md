# 002. Bounded local session history

Use a private versioned file for at most 32 entries. Reading and replacing a few hundred KiB requires neither an index nor a background service. Revisit SQLite if project queries or history grow beyond this model.

The format includes a magic header, bounded NUL-delimited strings, big-endian integers and a checksum for accidental corruption. A process lock serializes changes. Writers sync a private temporary file and rename it in the same directory. Readers see a complete old or new snapshot. The checksum provides no authentication. Permissions protect ordinary access. The file is unencrypted.

A pause within the same root intentionally replaces the previous snapshot. Refuse to overwrite corrupt or unsafe state. The file is local to one user and device. An absolute path alone cannot authenticate a replacement repository.

## Reading context at startup

The dashboard scans the current worktree only. It displays the latest saved counts for other projects, without contacting remotes or reopening each project. Showing an individual note requires an explicit action. Browsing uses POSIX terminal handling and a separate screen, so there is no UI runtime dependency.

## Presentation and compatibility

Jalonne keeps the existing state directory, session and index signatures, checklist header and command name across the display name change. Switching between 0.2.0 and the development build therefore needs no migration. Human-readable banners identify the build. Automation should consume the documented JSON fields.

## Named selection and note updates

Use exact component suffixes over the at most 32 saved roots. Session numbers change when users pause another project. Only a unique saved name or path may trigger inspection. A missing worktree still counts when detecting ties. There is no new identifier, fuzzy fallback, filesystem search or change to the on-disk format.

Resolve `--keep-note` inside the writer lock so a concurrent save cannot be overwritten with a stale note read earlier. Complete bounded standard input before accessing Git or taking a lock. Reject an empty stream to protect the old note against an accidentally empty producer. An explicit plain pause remains the way to clear a note while keeping a session.
