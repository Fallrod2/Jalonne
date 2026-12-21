# Feature review for 0.2.0

| User decision | Delivered | Boundary |
| --- | --- | --- |
| Where is the project? | An explicit directory scan, offline fuzzy matching and optional shell navigation | One root, marker discovery, no automatic visits |
| What was I doing? | Pause, recent, resume and keyboard dashboard | Local snapshots with optional unencrypted notes |
| Can I leave this machine? | Sweep paused worktrees, then inspect one repository with departure | Cached upstreams can be stale. Ignored files and submodule contents are outside the evidence |
| What did the server advertise? | Receipt with exact refs, expected commit, literal paths and reviewed rules | Point-in-time Git observation. School acceptance remains outside scope |
| Can I integrate this? | Versioned JSON, help, static shell completions, setup diagnostics and local packaging | No public C ABI, hosting-provider API or automatic updater |

See [commands](../commands.md), [prioritization](../research/ecosystem.md) and [remaining work](../../ROADMAP.md). Preserve prior flag semantics, stdout, return codes, target precedence and JSON fields.
