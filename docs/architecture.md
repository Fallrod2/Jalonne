# Architecture

The CLI parses arguments into borrowed pointers. It allocates a 1 MiB scratch buffer for Git output and frees it before exit. src/missing.c uses a second one, only after a required path failed. Replies are captured whole, except index listings, worktree status, the commits of several branches or tags and the recursive tree listing, which are evaluated as they are read. The paths to check for a configured filter are collected in a buffer that grows up to 8 MiB. src/git.c owns subprocesses and file descriptors. src/receipt.c evaluates independent checks, copying evidence that must survive the next invocation. src/report.c emits text or JSON incrementally and accumulates the exit status.

Use the Git CLI for transport and repository semantics. No database or daemon is needed. The local history uses one bounded file with a dedicated writer lock.

The report reflects successive observations. A second lookup of HEAD, branch and inferred target detects many concurrent changes, but the result is never an atomic snapshot. See [the receipt contract](specifications/receipt.md).

The command router in src/main.c keeps the receipt contract separate from workspace operations. src/snapshot.c shares the passive status parser across commands. src/changes.c compares pinned trees and holds at most 1 MiB of validated records while rechecking HEAD. src/workspace.c presents context and src/store.c owns [bounded local storage](decisions/002-session-storage.md).

The dashboard uses a single current snapshot plus stored entries. The terminal layer owns keyboard mode and restoration. Departure combines the current snapshot with cached local branch evidence. Every snapshot first asks Git about the repository and HEAD in one `rev-parse`. A reply that is not exactly one line per question proves nothing, and the separate queries then decide. Both operate offline. The rules module parses a bounded set of predicates and evaluates them over a single recursive Git tree listing, keeping one record at a time, of the advertised revision or a [pinned local commit](decisions/005-local-checklist.md).

## Module boundaries

| Area | Source | Ownership and invariants |
| --- | --- | --- |
| Dispatch | main.c, shell.c | Route commands, generate static shell helpers, check final output errors |
| Inspection | git.c, snapshot.c, letters.c, rewrites.c, shelf.c, alternates.c | Bounded synchronous process groups, NUL-delimited status parsing, cached upstream counts, borrowed object stores, tracked names on disk in another letter case, patches in an IDE shelf |
| Commit evidence | local_check.c, missing.c, receipt.c, lfs.c, links.c, modules.c, rules.c, report.c | Evaluate independent checks, compare recorded links with `.gitmodules`, find submodule urls that lead to this machine and submodule commits on no cached remote branch, judge symbolic links by their text, recognize Git LFS pointers and scripts whose first line ends with CR LF, batch literal path queries, preserve order and incomplete evidence |
| Storage | store.c, projects.c, names.c | Private session records and a separate marker index. Only explicit commands write state. Names compare by bytes, then by accent spelling |
| Workspace | workspace.c, changes.c, sweep.c, departure.c, doctor.c | Reopen trusted paths on request, distinguish changes from unavailable observations |
| Presentation | dashboard.c, overview.c, screen.c, terminal.c | Draw compact or interactive views, bound text and restore terminal state |

Read the [decision on discovery and evidence](decisions/003-discovery-and-evidence.md). Treat versioned CLI JSON as the integration boundary for editors and other tools. Pass an argument array, capture the exit status, validate the schema and ignore unknown additional fields. Preserve duplicate checks. Treat all output as private data and never interpret text as shell commands.
