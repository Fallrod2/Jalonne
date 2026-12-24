# Changelog

## 0.6.0 — Unreleased

- Keep file names visible when long committed paths are clipped in the dashboard (#175).
- Keep the documented coverage test running through the deliberate state file-size limit while checking Jalonne's own stderr (#220).

- Use `-h` wherever `--help` is accepted (#250). Use `j spec validate ./-h` for a checklist named `-h` and `j pause -- -h` for a literal note. Reload the `j init` function to use `j go -h` in an existing shell.
- Show help for all `spec` subcommands with `--help` or `j help spec SUBCOMMAND`; use `./--help` to validate a checklist with that name.

- Try `make demo-receipt` from source to see how a successful push to main can leave a submission tag without a required file.
- Press **c** in the dashboard to page through committed path changes for the highlighted pause. Try it in the [30-second demo](docs/demo/README.md).
- Remove a single saved session with `j forget --project NAME`. Resolve the name under the writer lock so a concurrent pause cannot change the selected position.
- Start each terminal style from a clean state, so project names use the default color instead of muted gray and dates are never bold. Plain, piped and `NO_COLOR` output is unchanged (#259).
- Run `j departure --project NAME` from anywhere to inspect one trusted paused checkout offline.
- Select saved project names beginning with `-` through the unambiguous `--project=NAME` form.
- Pin named departure checks to the opened worktree and report incomplete evidence if its saved path changes during inspection.
- Recheck the departure snapshot before reporting success so a persistent branch, commit or worktree-count transition leaves evidence incomplete.
- Pin sweep and interactive review to each opened worktree so a path replacement cannot produce a clean result.
- Pin resume, path lookup and committed-path comparison to the opened saved worktree so a path replacement cannot mix or disclose evidence from another checkout.
- Show printable UTF-8 file names unchanged in plain `j resume --changes` output. Control characters, bidirectional controls and invalid bytes stay escaped, and JSON is unchanged (#261).
- Keep `offline: true` in sweep JSON when session inspection cannot start.
- Keep session and project-index writes available when a crashed writer left its PID-named temporary file, without deleting the collision.
- Skip one file lookup per regular file or symbolic link in `j scan` when the file system already reports the entry type. The index is unchanged (#270).
- Reject malformed, duplicate or branch-peeled remote-advertisement records instead of treating ambiguous target evidence as exact.
- Mark a live receipt incomplete if the resolved Git destination changes or disappears during inspection.
- Suggest fetching the target ref when `receipt` cannot inspect the advertised commit because it is missing locally. Status and exit code are unchanged (#244).
- Refuse saved-project inspections when inherited Git settings could select the wrong metadata. Keep Git configuration probes consistent with worktree checks.
- Refuse inline Git configuration overrides (`GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_*`, `GIT_CONFIG_VALUE_*` and `GIT_CONFIG_PARAMETERS`) before inspecting a saved worktree. Saved state, privacy behavior and JSON schemas are unchanged.
- Ignore trailing slashes in `j find` and `j go` queries, so a directory name or path completed by the shell matches (#164).
- Clarify in sweep and departure that the cached upstream may differ from the push destination.
- Preserve non-printable Unicode scalars above U+FFFF in JSON output by escaping them as UTF-16 surrogate pairs.
- Tell apart a missing project index, a scan without projects, a query without matches and an ambiguous `j go`. Exit codes and JSON are unchanged (#165).
- Return exit 2 when standard output cannot be written, including when a pipe closes early, so `pipefail` can detect truncated output.
- Fail state updates with exit 2 under a filesystem quota or file-size limit, preserving the previous snapshot and removing the failed write's temporary file.
- Return exit 1 when a saved worktree selected by ordinary resume is absent or replaced, while keeping inspection, process and I/O failures at exit 2. Text, JSON and schemas are unchanged.
- Return exit 1 when `forget` selects no saved position or no unique project, without changing saved history or worktrees. Reserve exit 2 for storage and I/O failures.
- Recheck staged, modified and untracked counts after receipt inspection. Persistent drift adds an UNKNOWN snapshot and returns exit 2 without exposing the second sample.
- Harden packaged binaries. Release packaging fails when the compiler lacks a hardening option unless `--allow-missing-hardening` is given; source and Homebrew builds are unchanged (#113).
- Ignore inherited compiler, linker and Make settings when packaging, and print the compiler and flags used. Put options a custom toolchain needs in `CC` (#144).
- Require macOS 13.0 or glibc 2.34 for packaged binaries, and stage one verified manifest with an additional ARM64 Debian package (#114, #115).
- Document a safe `make install` upgrade from 0.5.0 (#112).
- Make sanitizer findings fatal and require Zsh and Fish in CI (#86, #110, #111).
- Say after `make install` or `scripts/install.py` when the directory is not on `PATH` or `j` resolves to another file (#248).
- Test the Homebrew release with the tests and checklist it shipped with, and document the full release sequence (#251, #252).
- French guide: walk through a tagged submission, and explain that a pause stays on one machine (#234, #236).
- Document that a checkout replaced at the same path after a pause is accepted, and that a live receipt never asks for credentials (#272, #273).
- State that CI does not test musl or the Git 2.45 and Python 3.9 minimums (#145).
- Keep `j` completions in Fish 4, which bundles its own completion for a command named `j` (#230).
- Build distribution snapshots from the repository containing the packager, ignoring replacement refs and inherited Git repository selectors while continuing to exclude staged and local changes. Disable lazy fetching and fail if a committed HEAD blob is missing locally.
- Require complete, well-formed Git replies in `doctor`. Truncated or malformed output produces UNKNOWN and exit 2 without relaying private Git bytes; schema 1 is unchanged.
- Accept cached upstream counts only from a complete `<ahead>\t<behind>\n` Git reply. Malformed output leaves the cache unknown without relaying private Git bytes; dashboard and sweep schemas are unchanged.
- Warn in `receipt --tag` (exit 1) when the tag in your clone is not the revision advertised by the remote, for example after a rejected tag push.
- Exit 1 instead of 2 when the remote does not advertise the requested ref and `--require` or `--spec` is used. Path and checklist checks are then SKIPPED.
- Report a receipt remote as UNKNOWN when it is the inspected repository, including linked worktrees and checkouts sharing refs.
- Report a bundle remote as UNKNOWN because it cannot receive pushes.
- Report `--require` paths as UNKNOWN when Git returns a malformed tree listing.
- Ignore unrelated remote refs that only end with the receipt target, and say why no target could be chosen.
- Follow Git precedence in `receipt` when a remote setting has several values, such as a global `remote.pushDefault` and a local override.
- Leave an inferred receipt target UNKNOWN when push refspecs or `push.default` send the current branch to another ref. Name the target with `--branch` or `--tag`.
- Use your own `ssh` command from the environment or global Git configuration in live receipts, without prompts. Repository settings, relative paths and options that start programs are refused and reported in `ssh_command`.
- Explain in `receipt` when `--expect` was given the object ID of an annotated tag instead of its commit ID.
- Report in `receipt` whether the advertised commit contains submodules (`submodule_links`) and that ignored files are not inspected (`ignored_files`).
- Keep alert counts, revisions and warnings visible in the interactive departure and saved context views, and page the rest.
- Show when the dashboard snapshot was taken, label saved statuses `at pause` and name the worktree checked by **d**.
- Cancel departure, saved context and reload with Esc, q or Ctrl-C. Resizing while output is stalled no longer ends the session with exit 2.
- Render combining accents, and distinguish projects that share a folder name in the dashboard and sweep.
- Report a repository that Git cannot inspect, including one with a missing HEAD commit, instead of `No active Git worktree` or `unborn`. Plain and JSON dashboard output return 2, and JSON adds `repository_unreadable`.
- Reject trailing comments and names wrapped in quotes in `forbid` rules. Both used to pass without matching anything.
- Reject `forbid` rules that contain an invisible character, or that start or end with a Unicode space or a joiner. Compare a `forbid` operand holding an inner Unicode space, joiner or variation selector by appearance, so it cannot pass while a name that looks the same is committed.
- Report `forbid` paths inside a submodule as UNKNOWN with exit 2, and add a SKIPPED `submodules` row to `spec check` when submodule contents were not inspected.
- Add an UNKNOWN `tree_listing` row when the Git tree listing is incomplete, and name the 1 MiB limit when it is the cause.
- Explain why `spec check` cannot resolve a commit: Git older than 2.45 or unusable, no repository, or an unavailable commit.
- Add `j spec check --show-paths` to list what made each rule fail. Default text and JSON do not print these names.
- Test rules on symlinks and submodules, and receipt when HEAD or the branch moves during the remote query.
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
- Fail in `doctor`, in a new `metadata` check, when Git cannot read the index or HEAD tree. Trees that a partial clone has not fetched are UNKNOWN (#185).
- Fail the `doctor` worktree check when a damaged `.git` makes Git use a repository above it (#228).
- Ignore remotes without a URL in `doctor` (#196), and accept several remotes when the current upstream already selects one (#191).
- Save state under a restrictive umask: new state directories and files always get modes 0700 and 0600 (#206).
- Follow a symlink in the `HOME` or `XDG_STATE_HOME` path when only root can replace it, such as `/home` to `/var/home`. A symlink you created in your own directory is still refused (#207).
- Accept in resume, sweep and `departure --project` a saved worktree whose `.git` is a symbolic link. Replacing the link or its target during the inspection makes the result unavailable or UNKNOWN (#276).
- Show no current data in sweep for a worktree that changed during its inspection (#276).
- Skip the working tree scan in `j resume --path`, so a slow `git status` cannot delay it (#269).
- Match accented Latin letters in `j find`, `j go` and `--project` in both Unicode forms when no name has the same bytes (#263).
- Warn in receipt when the local branch named by the target has commits that the server lacks (#239), and when the submitted commit records an embedded repository without its files (#240).
- Say in receipt when a local tag on HEAD was not checked (#241) and when the remote is a local path (#242). Both rows are SKIPPED and keep the exit code.
- Say in receipt that the selected remote is not configured in this repository (#246).
- Accept a `--require` path with decomposed accents when Git finds the file (#264).
- Add a hint to a missing required file when the reason is certain: different letter case, ignored, or not in the inspected revision (#243).
- Name the refused option and its expected form in `receipt` and `spec check` usage errors, without repeating the value (#249).
- Place the text cursor on the selected project in the interactive list and sweep, for Braille displays, speech tools and magnifiers (#260).
- Keep `j -i < /dev/tty` open on macOS (#266).
- Add byte-exact `*_hex` members to session, scan and find JSON for paths, branches and notes that are not valid UTF-8 (#134).
- Show the lines of a multi-line note in resume and the detail view, and a break marker in the sweep preview (#141).
- Warn in receipt when Git does not check the certificate of an HTTPS remote (#300), and document how to trust a school certificate.
- Test departure, sweep and damaged Git replies that must stay UNKNOWN, stopped Git helpers, terminal signals, saved state refusals and repository programs that must not start.
- Add `make fuzz`, which mutates parser inputs under AddressSanitizer and UndefinedBehaviorSanitizer, and run it in CI (#222).
- Report changed submodule pointers and edits hidden by index flags, and count more than 1 MiB of tracked or untracked paths.
- Report UNKNOWN when Git cannot read part of a worktree, and ignore Git graft files in history checks.
- Detect a `.git` file rewritten during an inspection, and rescan a worktree before sweep reports CLEAN.
- Keep the saved commit when Git cannot read the current one. `resume --path` and departure still help recover the project.
- Say when a receipt check timed out or Git was killed, and run Git wrappers under their own name for saved projects.
- Report an unfinished merge, cherry-pick, revert, am or rebase and its autostash in departure and sweep. A stash ref that exists but cannot be read is UNKNOWN instead of none.
- Warn in departure and sweep when an embedded Git repository is recorded without its files and without a usable path and url in `.gitmodules`.
- Report UNKNOWN in departure when Git omits a branch, tag or linked worktree that it cannot read.
- Say why departure and sweep evidence is unknown. Name the inherited Git variable that blocks a saved-project inspection, never its value.
- Warn in departure about local tags whose commit is missing from every cached remote branch, and about tags on a file or a tree. Tags are counted, not named.
- Say in departure when the only other worktree entries look stale, and suggest reviewing `git worktree list` before pruning.
- Write no Git objects when inspecting a repository with a sparse index. Counts are UNKNOWN when only a write could establish them.
- Keep background Git maintenance out of test fixtures (#293), and run the test scripts in parallel with `make -j test` (#294), also in CI.
- Add a stable `error_code` to JSON failures, from one [documented list](docs/specifications/codes.md). Scripts must accept unknown codes (#254).
- Report a cleared note or a dropped project in `j pause --json` (#256).
- Give the cause of each UNKNOWN row in `j sweep --json` as `reason`, and tell a failed Git query from a missing upstream in the plain report (#257).
- Add `state_exists` to recent, sweep and dashboard JSON to tell a missing state directory from an empty history (#258).
- List the check IDs and statuses of `departure`, `receipt` and `doctor`, and the JSON errors of every command (#126, #127).
- Cover `--project`, refused Git variables and exit codes in the README, quickstart and French guide (#123, #124, #125).
- Inspect worktrees again when a clean or process filter is configured but no tracked or untracked path selects it, as with a global Git LFS setup (#139). No filter program runs. Receipt, departure and sweep can then exit 0 or 1 instead of 2.
- Set `JALONNE_GIT_TIMEOUT` from 1 to 600 seconds when a slow filesystem needs more than the ten seconds allowed for each Git call (#208). Any other value returns 64. Departure names the variable after a timeout and no longer repeats a scan that failed.
- Do not count time spent stopped or asleep toward the Git time limit (#146).
- Say in resume and in the saved context view that the current commit is unreadable, instead of calling an intact worktree unavailable (#226).
- Say in receipt that the current commit is unreadable, instead of "no local commit" (#226).
- Say in sweep that local tags are not inspected, even for CLEAN projects, and that departure checks them (#227).
- Look for Git and SSH in absolute PATH entries only. Relative and empty entries, such as `.` or one left by an unset variable, are skipped (#299).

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
