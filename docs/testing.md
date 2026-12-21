# Testing

make unit builds an alternate binary against tests/mock_git.c. Its Python driver checks twenty deterministic cases without a repository. make test also runs tests/receipt.py against the production binary. Use Python without optimization so assertions run.

The integration suite creates a temporary user home, a bare local remote, two worktrees and synthetic Git identities. Only the fixture setup pushes to disposable local paths. The suite compares file bytes before and after receipt calls, including index and refs. It exercises missing targets, disconnected paths, untracked work, divergent history, a peeled tag, staged edits, an unborn branch, detached HEAD and remote files from nested directories.

On Debian the integration suite and scripted checks passed with strict warnings and with AddressSanitizer and UndefinedBehaviorSanitizer. Tests also cover a separate push destination, restricted transport lists, global filters, option parsing and redaction of remote details. See [measurements](audit/performance.md) for the benchmark and coverage baseline.

For coverage, use a temporary source copy and run `make CFLAGS="-O0 -g --coverage" test` followed by `gcov -b j-git.gcno j-receipt.gcno j-report.gcno`. Validate on macOS and exercise slow helpers, malformed output and interrupt cleanup before a release.

The workspace suite checks temporary worktrees, concurrent saves, local state permissions, path controls, unsafe state, private notes, missing directories and branch changes. It never uses the operator's home directory for application state.

The dashboard tests use temporary Git traces to check offline behavior. A separate pseudo-terminal test covers arrow keys, opening a note, escaping terminal control characters, resize, refresh, Ctrl-C and termination. It verifies restoration of the original terminal settings.
