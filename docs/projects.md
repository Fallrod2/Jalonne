# Find a checkout without searching the disk on every jump

Pick one trusted parent directory containing your repositories. A scan replaces your previous index, including when the new root has no projects.

    j scan ~/dev
    j find api
    j find tmap
    j go team/api

The standalone executable prints one absolute path for `j go`. It cannot change a parent shell's working directory. With no shell integration, use the following in a POSIX shell.

    destination=$(j go team/api) && cd -- "$destination"

## Matching

`j find` lists all saved paths. With a query, results are ranked by exact absolute path or, for a query containing a slash, whole trailing components of the saved path, then exact directory name, then matches on directory names followed by relative paths. A query such as `team/api` matches `school/team/api` as a whole suffix, but not `steam/api` or `team/api-old`. An exact-case suffix comes first, then a suffix that differs only in ASCII case, so `Team/API` selects `school/team/api` over `team/api-old`. Suffixes may include components of the scan root or above it. Other matching allows gaps between letters and ignores ASCII case. Prefixes outrank matches with gaps. Non-ASCII names retain their filesystem byte spelling. Equal ranks sort by path.

If both `team/api` and `labs/api` exist, `j go api` refuses to guess. Supply a longer path. The same applies when two saved paths end in the same `team/api` components, including one that is exactly `team/api` below the scan root. If no longer suffix separates them, use the absolute path. A leading dash is reserved for switches, so use an absolute path for those names. Jump checks every directory component again and refuses symlinks, missing markers, malformed text and control characters. Directories above a project need only search permission, with the [platform limit noted for state](privacy.md). Rescan after moving or renaming projects. Directory replacement at the same path can change the project. A match does not establish trust.

## Discovery limits

Scanning checks for a directory or regular file named `.git`, including linked worktrees. It reads no file contents and runs no Git commands. The marker is a hint, not an integrity check. Scanning stops at each detected root. Bare repositories and subprojects under a detected root are outside the search. Choose a narrower root to inspect these subprojects.

Use a dedicated local directory, not the filesystem root or a folder containing Jalonne state. Scan resolves the specified root to an absolute path. It skips symbolic links during traversal, dot-prefixed entries, node_modules, vendor, target, build, dist and __pycache__. A scan can visit up to 200,000 directory entries, descend 32 levels and store up to 8,192 projects in 4 MiB. Paths must fit in 4,095 bytes. An unreadable directory, traversal limit or storage failure before replacement preserves the previous index.

## Local data and scripting

Only the root and absolute project paths are saved. They may disclose private names. The index is an unencrypted mode 0600 file named `projects.v1` in the same private directory as [workspace state](workspace.md). Readers see a complete old or new snapshot. The last successful writer wins. Run `j scan --clear` to remove the index without affecting projects or paused sessions. Neither startup nor search triggers a fresh scan.

Both scan and find accept `--json`. A successful lookup has schema 1 with `root` and `projects`. An uninitialized index has a null root and an empty array. Exit 0 means success, 1 means no match or an ambiguous or unavailable jump, 2 signals an index or scan problem and 64 indicates invalid usage. Search results are cached and need not still exist.
