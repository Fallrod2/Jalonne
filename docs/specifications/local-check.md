# Local checklist schema 1

Run `j spec check FILE --json` for one JSON object. Require `schema` equal to 1 and `scope` equal to `local_commit`. The source is `HEAD` by default or `explicit` with `--commit OID`. The result makes no claim about a server, work in progress or academic acceptance. Follow the [schema 1 compatibility rules](../commands.md#json-compatibility): ignore unknown additional members and accept new check IDs while still reading their status and the process exit code.

For a two-line checklist with the header followed by `require Makefile`, a missing file produces a report like this one. The example uses a synthetic commit ID.

```json
{
  "schema": 1,
  "scope": "local_commit",
  "source": "HEAD",
  "checks": [
    {"id": "commit", "status": "PASS", "detail": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
    {"id": "required_file", "status": "FAIL", "detail": "Makefile", "line": 2}
  ],
  "exit_code": 1
}
```

To inspect a bare repository, name it explicitly with `GIT_DIR`, for example `GIT_DIR=. j spec check FILE --json` from inside the bare repository. If Git cannot discover another repository and `GIT_DIR` is unset, the commit check reports `UNKNOWN` with detail `Git worktree unavailable`, every rule check is `UNKNOWN`, and the command exits 2. See the [repository discovery rules](../privacy.md).

## Check reference

| ID | Possible statuses | What the detail says |
| --- | --- | --- |
| `commit` | PASS, UNKNOWN | Full ID of the checked commit, or why there is none. Always the first check. |
| `required_file` | PASS, FAIL, UNKNOWN | The path from a `require` rule. |
| `executable_file` | PASS, FAIL, UNKNOWN | The path from an `executable` rule. |
| `forbidden_path` | PASS, FAIL, UNKNOWN | The path or pattern from a `forbid` rule. |
| `tree_listing` | UNKNOWN | Why the files could not be listed. Absent otherwise. |
| `snapshot` | UNKNOWN | What changed during the check, or why Git did not finish checking it. Absent otherwise. |
| `submodules` | SKIPPED | Files inside submodules are not inspected. Absent without a submodule. |

## Details

The first check identifies the commit on success or reports `UNKNOWN`. Its detail is then `Git 2.45 or newer required` when Git is missing or refuses a required option, `Git timed out, see JALONNE_GIT_TIMEOUT`, `Git was killed before it finished` or `Git could not start, retry or run j doctor` when Git did not finish, `Git cannot start, run j doctor` when the version probe fails in another way, `Git worktree unavailable` when no repository is found, or `local commit unavailable` otherwise. It is also `UNKNOWN` when Git passed over a damaged `.git` and selected a repository above it, and every rule check is then `UNKNOWN`. The same applies in a [submodule folder that holds files but no `.git`](../departure.md#submodule-folders-without-a-usable-git), with the detail `submodule folder without a usable .git, Git only sees the outer project`, even with `--commit`. The detail is `submodule folders unavailable` when the command starts below the top of the worktree and the index cannot be read. Setting `GIT_DIR` selects a repository explicitly and skips both comparisons. The rule checks follow in checklist order. Each has a one-based physical `line` including blank lines and comments, an operand in `detail`, and an ID of `required_file`, `executable_file` or `forbidden_path`. Byte escaping follows the [receipt encoding](receipt.md). Repeated IDs are significant.

With `--show-paths`, failed rule checks gain optional fields. A `required_file` or `executable_file` check has `observed`, one of `absent`, `mode 100644`, `symlink`, `directory` or `submodule`. A `forbidden_path` check has `matches`, an array of at most 10 committed paths in the same byte encoding, and `match_count`, the number of matching entries including those not listed. A path longer than 4,095 bytes is counted but not listed, so `matches` can be empty. Other checks and reports without the option never contain these fields.

A failed `required_file` or `executable_file` check can have an optional string `hint`: `this revision has the path with different letter case`, `this revision has the path with its accented letters stored in another form`, `in the working tree, but ignored by Git and not in this revision` or `in the working tree, but not in this revision`. The first two need a complete tree listing. The first compares ASCII letters. The second compares the composed and decomposed spellings of the letters from U+00C0 to U+017F and is used only when no entry differs by letter case. The other two look at names in the current working tree without reading any file. When the commit has the exact name as something that cannot satisfy the rule, the hint is instead `this revision has a directory with this name; require a file inside it`, `this revision has a symbolic link with this name, not a regular file`, `this revision has a submodule with this name, not a regular file` or, for `executable_file` only, `this revision has the file without the executable bit`. These come from the validated tree listing alone, so they also appear in a bare repository. When a parent of the path is a submodule or a symbolic link in a complete listing, the hint is `this revision has a submodule at a parent of this path, not a folder` or `this revision has a symbolic link at a parent of this path, not a folder`. Every hint above takes priority over these two. When a complete listing has no entry at the required path but has a regular file whose path ends with a slash and the whole required path, and no other hint applies, the hint is `this revision has this path only in a subfolder; paths start at the repository root`. It does not name the folder. A `forbidden_path` check with status `PASS` can have the hint `this revision has a match in different letter case` when a complete listing has at least one entry that the rule would match without regard to the case of ASCII letters, or else `this revision has a match with its accented letters stored in another form` when an entry would match in the other spelling. Neither names the entry. An `executable_file` check with status `PASS` can have the hint `first line ends with a carriage return; the script may not start on Linux or macOS` when the file in the commit is under 65,536 bytes, starts with `#!` and has a first line that ends with CR LF. Its hint is `first line not checked for a carriage return: file too large, or a Git object unreadable` when the file is not smaller than that, or when it or another file read in the same group of 16 is unavailable locally or cannot be read. Only local objects are read, with at most two Git calls for every 16 passing `executable` rules, and no content is reported. `UNKNOWN` and `SKIPPED` checks never have a hint. A hint never changes `status`, `detail` or `exit_code`. It is omitted when no reason is certain, when a lookup fails, and, for the working tree, in a bare repository, when the environment sets repository paths such as `GIT_DIR` or the repository uses a sparse index, where the lookup could make Git write objects. Its absence proves nothing. All missing paths are looked up together, so one failed lookup removes every hint that depended on it, and no further lookup follows one that timed out.

If HEAD changes or becomes unavailable during inspection, a `snapshot` check after the rule checks reports `UNKNOWN`. If Git did not finish that last query, its `detail` names the cause as for the first check. The listed results still refer to the first commit. A missing tree or an incomplete listing makes all rule checks `UNKNOWN`. A `tree_listing` check with status `UNKNOWN` then follows them, before any `snapshot` check. It has no `line`. Its `detail` is `Git tree listing incomplete`, followed by `: timed out, see JALONNE_GIT_TIMEOUT`, `: Git was killed` or `: Git could not start` when that is the cause. After a timeout, HEAD is not read again and the `snapshot` check says so. The number of files and the size of the listing are not limited. A `forbidden_path` check is also `UNKNOWN` when its operand is inside a submodule, whose contents are never listed. Other rules keep their results.

When a complete tree listing contains a submodule entry (gitlink), a last check with ID `submodules`, status `SKIPPED` and detail `not inspected` follows all other checks. It has no `line` and does not change the exit code. Rule results say nothing about files inside submodules. Without a complete listing this check is absent, which does not show that there are no submodules.

The checks cover the listed rules only. This report never contains the `embedded_repos`, `outside_links` or `lfs_content` checks of the [receipt](receipt.md#check-reference), so their absence proves nothing about the commit. See [what a pass does not tell](../rules.md#what-a-pass-does-not-tell).

Exit 0 means all rules passed. Exit 1 means at least one failed. Exit 2 takes precedence when evidence is incomplete. Output or allocation failure can also return 2 without a usable report. Invalid arguments or checklist input return 64 with an empty stdout. The message on stderr names the refused option and the expected form, never the supplied value. Its wording is not part of this contract. Always check the process status.
