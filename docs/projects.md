# Find a checkout without searching the disk on every jump

Pick one trusted parent directory containing your repositories. A scan replaces your previous index, including when the new root has no projects.

    j scan ~/dev
    j find api
    j find tmap
    j go team/api

The standalone executable prints one absolute path for `j go`. It cannot change a parent shell's working directory. In a POSIX shell, use `command j go` to get the path whether or not the shell function is loaded.

    destination=$(command j go team/api) && cd -- "$destination"

## Matching

A query starting with `/` must match the complete physical path saved by `j scan`. If you reached a checkout through a symbolic link, use `j go "$(pwd -P)"` from that checkout or search by folder name with `j find`.

`j find` lists all saved paths. With a query, results are ranked by exact absolute path or, for a query containing a slash, whole trailing components of the saved path, then exact directory name, then matches on directory names followed by relative paths. A query such as `team/api` matches `school/team/api` as a whole suffix, but not `steam/api` or `team/api-old`. An exact-case suffix comes first, then a suffix that differs only in ASCII case, so `Team/API` selects `school/team/api` over `team/api-old`. Suffixes may include components of the scan root or above it. Other matching allows gaps between letters and ignores ASCII case. Prefixes outrank matches with gaps. Trailing slashes in a query, which shell path completion adds, are ignored. Equal ranks sort by path.

An accented letter has two Unicode spellings that look the same: one character, as most keyboards type it, or a plain letter followed by a combining accent, as Finder often creates it. `j find` and `j go` compare bytes first. Only when nothing matches do they accept the other spelling, for the accented Latin letters from U+00C0 to U+017F, which include every French one. A query that has byte matches never lists a project saved in the other spelling. Two folders that differ only by spelling stay ambiguous for a query that matches neither exactly: copy the path you want from the `j find` output. The other spelling must have the same case, so `É` does not stand for `é`. Results print the name as the filesystem stores it.

If both `team/api` and `labs/api` exist, `j go api` refuses to guess. Supply a longer path. The same applies when two saved paths end in the same `team/api` components, including one that is exactly `team/api` below the scan root. If no longer suffix separates them, use the absolute path. A leading dash is reserved for switches, so use an absolute path for those names. Jump checks every directory component again and refuses symlinks, missing markers, malformed text, control characters and bidirectional controls. Directories above a project need only search permission, with the [platform limit noted for state](privacy.md). Rescan after moving or renaming projects. Directory replacement at the same path can change the project. A match does not establish trust.

## Discovery limits

Scanning checks for a directory or regular file named `.git`, including linked worktrees. It reads no file contents and runs no Git commands. The marker is a hint, not an integrity check. Scanning stops at each detected root. Bare repositories and subprojects under a detected root are outside the search. Choose a narrower root to inspect these subprojects.

One layout is an exception. A directory with a `.git` file and a `.bare` repository (a `.bare` directory holding `HEAD` and `objects`) is a container, not a checkout. It is not saved. Scanning continues into it with the usual rules, so checkouts such as `lab/main` or `lab/feature/topic` are found, and submodules inside them stay hidden. An `index` in `.bare`, as after `git clone --separate-git-dir=.bare`, or a `.gitmodules` file beside it shows that files are checked out there, so it stays a detected root. Only names and file types are checked. A bare repository under another name, or a `.git` directory configured as bare, still records the container. Rescan an older index to replace a saved container.

Use a dedicated local directory, not the filesystem root or a folder containing Jalonne state. Scan resolves the specified root to an absolute path. It skips symbolic links during traversal, dot-prefixed entries, node_modules, vendor, target, build, dist and __pycache__. A scan can visit up to 200,000 directory entries, descend 32 levels and store up to 8,192 projects in 4 MiB. Paths must fit in 4,095 bytes. An unreadable directory, traversal limit or storage failure before replacement preserves the previous index. An entry removed while the scan is running is skipped. An entry renamed or moved during a scan can be missed, so rescan once the tree is quiet.

## When a scan or lookup fails

The message on standard error names the check that stopped the command. It does not print private paths. The exit code is 2.

| Message | Recovery |
|---|---|
| Invalid root | Pass an existing directory that is not a symbolic link and not `/`. |
| Jalonne state is inside the root | Scan a narrower directory, such as `~/dev` instead of `~`. |
| Directory unreadable | Restore your read and search permission on the root and its subdirectories, or choose a root that excludes the unreadable one. On macOS, the terminal also needs access to Desktop, Downloads or Documents in System Settings, Privacy & Security, Files & Folders; `chmod` does not change this. |
| An entry changed during the scan | Run the scan again. |
| Directory read failed | Check the disk, then retry. |
| Limit reached | The message names the limit. Choose a narrower root. For open files, raise the limit or close other programs. |
| No usable state location | Set `HOME` or `XDG_STATE_HOME` to an absolute path without `..`. |
| A symbolic link is in the state path | Point `XDG_STATE_HOME`, or `HOME` if you use the default location, to the physical path. |
| Unsafe or unwritable state | Make the `jarvis` state directory your own and run `chmod 700` on it. |
| Cannot open the private state directory | Check the state path and the disk. |
| Unsafe index permissions or type | For `projects.v1` in the state directory, run `chmod 600`, or remove the file (or link) yourself and scan again. `j scan --clear` refuses to touch it. |
| Invalid projects.v1 | Run `j scan --clear`, then scan again. |
| Cannot read, remove or write projects.v1 | Check the disk, free space, file size limits and the state directory, then retry. |

The message about unsafe permissions gives this location in a fixed form, never your real path. The state directory is `$XDG_STATE_HOME/jarvis` when `XDG_STATE_HOME` is absolute, otherwise `~/.local/state/jarvis`.

## Local data and scripting

Only the root and absolute project paths are saved. They may disclose private names. The index is an unencrypted mode 0600 file named `projects.v1` in the same private directory as [workspace state](workspace.md). Readers see a complete old or new snapshot. The last successful writer wins. Run `j scan --clear` to remove the index without affecting projects or paused sessions. Neither startup nor search triggers a fresh scan.

Both scan and find accept `--json`. A successful lookup has schema 1 with `root` and `projects`. An uninitialized index has a null root and an empty array. Text output says whether there is no index yet, the last scan found nothing, no project matches or several do. Exit 0 means success, 1 means no match or an ambiguous or unavailable jump, 2 signals an index or scan problem and 64 indicates invalid usage. Search results are cached and need not still exist. On exit 2 they print an [error object](#json-errors).

Paths need not be valid UTF-8. In `root` and `projects`, each invalid byte appears as `\u00NN`, which decodes like the character U+00NN. If the root is not valid UTF-8, the object also has `root_hex`, its exact bytes as lowercase hexadecimal. If any listed path is not valid UTF-8, it also has `projects_hex`, an array in the same order as `projects` holding the hexadecimal bytes for those paths and `null` for the others. Both members are absent otherwise. `j go` reports such a path, or one with control characters, as an unsupported name; scanning again does not change that.

### JSON errors

If a scan fails or the index cannot be read, `j scan ROOT --json` and `j find --json` print this object and exit 2. The [cause](#when-a-scan-or-lookup-fails) goes to stderr.

```json
{"schema":1,"error":"index unavailable","error_code":"index_damaged"}
```

Check the exit code first, then read the [`error_code`](specifications/codes.md), such as `index_damaged` or `no_space`. The message is for people and can change. A search without a match is not an error: it exits 1 with the usual object and an empty `projects` array. Invalid arguments return 64 with an empty stdout, including `j scan --clear --json`. `j go` has no JSON output.
