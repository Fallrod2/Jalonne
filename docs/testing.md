# Testing

make unit builds an alternate binary against tests/mock_git.c. Its Python driver checks 21 deterministic cases without a repository. make test also runs tests/receipt.py against the production binary. Use Python without optimization so assertions run.

The integration suite creates a temporary user home, a bare local remote, two worktrees and synthetic Git identities. Only the fixture setup pushes to disposable local paths. The suite compares file bytes before and after receipt calls, including index and refs. It exercises missing targets, disconnected paths, untracked work, divergent history, a peeled tag, staged edits, an unborn branch, detached HEAD and remote files from nested directories.

On Debian the integration suite and scripted checks passed with strict warnings and with AddressSanitizer and UndefinedBehaviorSanitizer. Tests also cover a separate push destination, restricted transport lists, global filters, option parsing and redaction of remote details. See [measurements](audit/performance.md) for the benchmark and coverage baseline.

For coverage, use a temporary source copy and run `make CFLAGS="-O0 -g --coverage" test` followed by `gcov -b j-git.gcno j-receipt.gcno j-report.gcno`. Validate on macOS and exercise malformed output and transport interrupt cleanup before a release.

The workspace suite checks temporary worktrees, concurrent saves, local state permissions, path controls, unsafe state, private notes, missing directories and branch changes. It never uses the operator's home directory for application state.

The dashboard tests use temporary Git traces to check offline behavior. A separate pseudo-terminal test covers arrow keys, opening a note, escaping terminal control characters, resize, refresh, Ctrl-C and termination. It verifies restoration of the original terminal settings.

Departure tests cover conflicts, isolated stashes, linked worktrees, multiple branches and stale tracking refs with the remote disconnected. Rules tests inspect literal paths, modes, forbidden suffixes and invalid files. The safety suite exercises a tree-filtered partial clone and an oversized Git reply. Run `python3 -B tests/safety.py ./j --slow` to include a deliberate ten-second Git timeout.

The process suite exercises closed descriptors, inherited signal policies and interrupted subprocess groups. Receipt tests also verify 64 required paths in order, including duplicates, absent paths and symlinks.

Project tests include duplicate names, unusual Unicode paths, control bytes, gitfiles, stale markers, permission errors, symlinks and scan depth limits. Sweep tests inspect only paused temporary worktrees, including a disconnected remote. Doctor runs in isolated environments. Bash is required to exercise the shell wrapper. Zsh and Fish are tested when installed.
