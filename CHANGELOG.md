# Unreleased

- Initial C17 j receipt implementation with text, JSON, offline inspection, explicit branch or tag selection and required regular files.
- Added deterministic checks and a local-only Git integration suite. See docs/audit/performance.md for validation limits.
- Added pause, resume, recent and forget with private local snapshots, changes since pause and JSON output. Shared passive worktree inspection with receipt.
- Running j now shows the offline dashboard. Use j --help for the command list, j -i for interactive browsing and j --json for automation.
