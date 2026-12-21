# Architecture

The CLI parses arguments into borrowed pointers. It allocates a single 1 MiB scratch buffer for captured Git output and frees it before exit. src/git.c owns subprocesses and file descriptors. src/receipt.c evaluates independent checks, copying evidence that must survive the next invocation. src/report.c emits text or JSON incrementally and accumulates the exit status.

Use the Git CLI for transport and repository semantics. No database or daemon is needed. A future history feature should start with explicit private files. Evaluate SQLite when indexing, transactions or several writers justify it.

The report reflects successive observations. A second HEAD lookup detects many concurrent commits, but the result is never an atomic snapshot. See [the receipt contract](specifications/receipt.md).

The command router in src/main.c keeps the receipt contract separate from workspace operations. src/snapshot.c shares the passive status parser across commands. src/workspace.c presents context and src/store.c owns [bounded local storage](decisions/002-session-storage.md).
