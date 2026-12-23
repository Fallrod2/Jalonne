# Changelog

## 0.6.0 — Unreleased

- Show help for all `spec` subcommands with `--help` or `j help spec SUBCOMMAND`; use `./--help` to validate a checklist with that name.

- Try `make demo-receipt` from source to see how a successful push to main can leave a submission tag without a required file.
- Press **c** in the dashboard to page through committed path changes for the highlighted pause. Try it in the [30-second demo](docs/demo/README.md).
- Remove a single saved session with `j forget --project NAME`. Resolve the name under the writer lock so a concurrent pause cannot change the selected position.
- Run `j departure --project NAME` from anywhere to inspect one trusted paused checkout offline.
- Select saved project names beginning with `-` through the unambiguous `--project=NAME` form.
- Pin named departure checks to the opened worktree and report incomplete evidence if its saved path changes during inspection.
- Recheck the departure snapshot before reporting success so a persistent branch, commit or worktree-count transition leaves evidence incomplete.
- Pin sweep and interactive review to each opened worktree so a path replacement cannot produce a clean result.
- Pin resume, path lookup and committed-path comparison to the opened saved worktree so a path replacement cannot mix or disclose evidence from another checkout.
- Keep `offline: true` in sweep JSON when session inspection cannot start.
- Keep session and project-index writes available when a crashed writer left its PID-named temporary file, without deleting the collision.
- Reject malformed, duplicate or branch-peeled remote-advertisement records instead of treating ambiguous target evidence as exact.
- Mark a live receipt incomplete if the resolved Git destination changes or disappears during inspection.
- Refuse saved-project inspections when inherited Git settings could select the wrong metadata. Keep Git configuration probes consistent with worktree checks.
- Refuse inline Git configuration overrides (`GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_*`, `GIT_CONFIG_VALUE_*` and `GIT_CONFIG_PARAMETERS`) before inspecting a saved worktree. Saved state, privacy behavior and JSON schemas are unchanged.
- Clarify in sweep and departure that the cached upstream may differ from the push destination.
- Preserve non-printable Unicode scalars above U+FFFF in JSON output by escaping them as UTF-16 surrogate pairs.
- Return exit 2 when standard output cannot be written, including when a pipe closes early, so `pipefail` can detect truncated output.
- Fail state updates with exit 2 under a filesystem quota or file-size limit, preserving the previous snapshot and removing the failed write's temporary file.
- Return exit 1 when a saved worktree selected by ordinary resume is absent or replaced, while keeping inspection, process and I/O failures at exit 2. Text, JSON and schemas are unchanged.
- Return exit 1 when `forget` selects no saved position or no unique project, without changing saved history or worktrees. Reserve exit 2 for storage and I/O failures.
- Recheck staged, modified and untracked counts after receipt inspection. Persistent drift adds an UNKNOWN snapshot and returns exit 2 without exposing the second sample.
- Build distribution snapshots from the repository containing the packager, ignoring replacement refs and inherited Git repository selectors while continuing to exclude staged and local changes. Disable lazy fetching and fail if a committed HEAD blob is missing locally.
- Require complete, well-formed Git replies in `doctor`. Truncated or malformed output produces UNKNOWN and exit 2 without relaying private Git bytes; schema 1 is unchanged.
- Accept cached upstream counts only from a complete `<ahead>\t<behind>\n` Git reply. Malformed output leaves the cache unknown without relaying private Git bytes; dashboard and sweep schemas are unchanged.
- Keep history and project reads working while another command saves or forgets, instead of reporting unsafe data (#81).
- Sync the state directory after replacing or removing history (#94).
- Save state and use `j go` below directories that grant search but not read permission (#95).
- Name the storage failure in pause, recent, resume and scan when it is known (#96).
- Warn when pause clears a note or drops the oldest saved project (#97).
- Rank a whole path suffix above partial matches in `j go` and `j find`, whatever its ASCII case (#84).
- Skip entries that vanish during a scan (#104) and name the check that stopped `scan`, `find` or `go` (#105).
- Index the checkouts beside a `.bare` repository instead of the directory that contains them (#197).
- Report UNKNOWN and exit 2 in `doctor` when a `.git` entry exists but Git cannot open the repository (#85).
- Fail in `doctor` when the state directory lies inside the current worktree (#96), or when an unwritable location or an unusable lock would stop a save (#106).
- Warn in `doctor` about inherited Git variables that saved-project commands refuse (#107).
- Complete file and directory arguments in Zsh (#108), and document a Bash setup that avoids process substitution (#109).
- Refuse to pause when inherited Git variables point at another repository, and leave history unchanged. Variables that match the current worktree, as in most hooks, still work (#183).
- Return exit 2 from `resume` when the current changes cannot be read, for example with a global Git LFS filter or a damaged index. The note and revision are still shown, and `--path` is unaffected (#184).
- Give up after 10 seconds with exit 2 when another process holds the history lock, instead of waiting silently (#142).
- Let `j forget --all` clear a damaged history (#133) and erase temporary files left by an interrupted save, which could keep notes on disk (#132).
- Name the project that `j forget` removed, report how many entries `--all` removed, and name the storage failure when a removal fails (#203).
- Suggest the next commands in `sweep` and `resume` when a branch or commit changed since the pause (#201).
- Name the compared project in `j resume --changes` (#202).

## [0.5.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.5.0) — 2026-12-21

- Add `j resume --changes` to compare committed paths offline by saved project name or number. It omits notes, file contents and uncommitted changes.
- Report the two full commit IDs and path statuses with `--changes --json`. Keep the existing resume output and session file format compatible.
- Cover the exact byte and rule limits of a checklist. Thanks to [dantebo3010](https://github.com/Fallrod2/Jalonne/pull/10) for the tests.

## [0.4.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.4.0) — 2026-12-21

- Check the latest local commit offline with `j spec check FILE` or select a specific commit with `--commit OID`. Text and JSON identify the scope and the physical line of each rule.
- Treat malformed tree metadata as incomplete evidence for both local and live checklists. Preserve receipt schema 1 and the meaning of `receipt --offline`.

## [0.3.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.3.0) — 2026-12-21

- Introduce the Jalonne name in the terminal, documentation and demo. The `j` command, JSON contracts, saved data and checklist format remain compatible.
- Move the upstream repository to [Fallrod2/Jalonne](https://github.com/Fallrod2/Jalonne). Use the [new Homebrew formula](docs/distribution.md#homebrew) for stable installations.
- Name new archives `jalonne-*` and the Debian package `jalonne-cli`. The installer also accepts previous native archive names.
- Select a saved worktree with `j resume --project NAME`. A path suffix can distinguish projects with the same name.
- Refresh a snapshot with `j pause --keep-note` or read a note from a pipe or redirected file with `j pause --stdin`.
- Add a Homebrew tap for the stable source release and verify installation, testing, audit and removal on macOS.
- Show the physical line and a short reason for an invalid checklist rule in both `j spec validate` and `j receipt --spec`. Diagnostics omit user input and stay on stderr.

## [0.2.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.2.0) — 2026-12-21

- Enable Darwin declarations in macOS builds for safe file handling and terminal resize events.
- Pin gzip compression across build hosts and test archive headers for reproducible checksums.
- Added an interactive sweep with alert filtering, per-project evidence, opt-in note display and cancellation. Run make demo for an isolated walkthrough. Improved compact terminal layout.
- Initial C17 j receipt implementation with text, JSON, offline inspection, explicit branch or tag selection and required regular files.
- Added deterministic checks and a local-only Git integration suite. See docs/audit/performance.md for validation limits.
- Added pause, resume, recent and forget with private local snapshots, changes since pause and JSON output. Shared passive worktree inspection with receipt.
- Running j now shows the offline dashboard. Use j --help for the command list, j -i for interactive browsing and j --json for automation.
- Added offline departure checks, including d in the interactive dashboard, and explicit rules for required, executable and forbidden paths via j spec and j receipt --spec.
- Recheck branch identity and inferred target during receipt. Suppress cached counts on shallow history or local upstream branches.
- Bound local Git transports, reap interrupted children and handle closed standard descriptors. Batch required path checks while preserving their order.
- Added an explicit local project index, fuzzy lookup, safe shell jumps and static Bash, Zsh and Fish completions. Added offline diagnostics, a multi-project sweep of paused sessions, command-specific help and version output.
- Added optional receipt --expect for comparing a live target to a previously verified full commit ID.
- Added user installation and removal, verified native archive installation, reproducible candidate builds, optional Debian packaging and a Homebrew formula generator.
- Added Linux and macOS verification workflows, security and contribution guides, a French guide and a replayable terminal session. Package checks exercise the example and compare the recording on Linux.
