# Testing

make unit builds an alternate binary against tests/mock_git.c. Its Python driver checks 25 deterministic cases without a repository. make test also runs tests/receipt.py against the production binary. Use Python without optimization so assertions run.

`make -j3 test` runs the test scripts in parallel; choose the number of jobs for your machine. Plain `make test` runs them one at a time, in the order of `TEST_SCRIPTS` in the Makefile, and stops at the first failure. Add `-k` to run every script and still exit with an error if one fails. Output from parallel scripts can interleave; GNU Make 4 and later can group it with `--output-sync`, which the GNU Make 3.81 shipped with macOS lacks. To run one script, name its target, for example `make test-receipt`.

To add a script, add one `tests/NAME.py` line to `TEST_SCRIPTS`. It receives `./j` unless a target-specific `TEST_BINARIES` says otherwise. Scripts must write only to their own temporary directory, not to the checkout or to a fixed path. `tests/distribution.py` stays outside `make test`: it compares the checkout's files before and after, so do not run it while a build or another command writes in the same checkout.

`make test` includes `make demo-receipt`. This keeps the first-run example tied to the production JSON checks, target IDs and exit codes. A private local bare repository lets the demo exercise actual pushes without an account or a network. The script stays in the source tree to keep the installed CLI independent of Python.

The integration suite creates a temporary user home, a bare local remote, two worktrees and synthetic Git identities. Only the fixture setup pushes to disposable local paths. The suite compares file bytes before and after receipt calls, including index and refs. It exercises missing targets, disconnected paths, untracked work, divergent history, a peeled tag, staged edits, an unborn branch, detached HEAD and remote files from nested directories.

On Debian the integration suite and scripted checks passed with strict warnings and with AddressSanitizer and UndefinedBehaviorSanitizer. Tests also cover a separate push destination, restricted transport lists, global filters, option parsing and redaction of remote details. See [measurements](audit/performance.md) for the benchmark and coverage baseline.

For coverage, use a temporary source copy and run `make CFLAGS="-O0 -g --coverage" test` followed by `gcov -b $(ls j-*.gcno | grep -v '^j-mock-')`. The state file-size limit test redirects GCC coverage runtime diagnostics only for the limited subprocesses; profile writes there cannot complete, but assertions still check Jalonne’s stderr and saved state. See [CI](ci.md) for the compiler and analyzer commands.

The workspace suite checks temporary worktrees, concurrent saves, local state permissions, path controls, unsafe state, private notes, missing directories and branch changes. It never uses the operator's home directory for application state. The [named session tests](../tests/named_sessions.py) cover exact suffix matching, ambiguous and missing projects, note retention, byte limits, CRLF, redirected input, terminal refusal and failed reads.

The dashboard tests use temporary Git traces to check offline behavior. A separate pseudo-terminal test covers arrow keys, opening a note, escaping terminal control characters, resize, refresh, Ctrl-C and termination. It resizes while output is blocked and checks that closing the terminal still fails. It verifies restoration of the original terminal settings. It also emulates wrapping and scrolling to assert what stays visible in the departure and saved context views from 38×14 upward, on every page, during resize and with a 1024-byte note.

Departure tests cover conflicts, isolated stashes, linked worktrees, multiple branches and stale tracking refs with the remote disconnected. Rules tests inspect literal paths, modes, forbidden suffixes and invalid files. The safety suite exercises a tree-filtered partial clone and an oversized Git reply. Run `python3 -B tests/safety.py ./j --slow` to include a deliberate ten-second Git timeout.

The process suite exercises closed descriptors, inherited signal policies, interrupted subprocess groups and keyboard cancellation of stalled dashboard actions. Receipt tests also verify 64 required paths in order, including duplicates, absent paths and symlinks.

Run `python3 -B tests/ssh_command.py ./j` to check which SSH command a live receipt runs. A local stand-in records its arguments and serves a disposable bare repository, without network access.

Project tests include duplicate names, unusual Unicode paths, control bytes, gitfiles, stale markers, permission errors, symlinks and scan depth limits. Sweep tests inspect only paused temporary worktrees, including a disconnected remote. Doctor runs in isolated environments and rejects truncated or malformed Git records without copying their private bytes into diagnostics. Bash is required to exercise the shell wrapper. Zsh and Fish are tested when installed. Set `JALONNE_REQUIRE_SHELLS=1` to fail instead of skipping a missing shell.

`make test` also builds `j-state-faults`, the production sources with [wrappers](../tests/state_faults.h) around four file calls. Its driver, `python3 -B tests/state_faults.py ./j-state-faults`, commits a replacement or removal between a reader's open and its checks, records the order of sync calls and makes directory sync fail. It simulates no power loss.

`python3 -B tests/stored_formats.py ./j` protects saved state across versions. It reads `sessions.v1` and `projects.v1` from fixed synthetic bytes that 0.2.0 to 0.5.0 also accept, then decodes the files written by pause and scan without using j. If it fails, a format changed: do not edit the bytes to make it pass.

For an optional Linux Memcheck pass, run `make -B CFLAGS="-O2 -g" j` then `python3 -B tests/memcheck.py ./j` with Valgrind and matching system debug symbols. Additional arguments after the binary are passed to Valgrind. The fixture uses a bare local remote and checks the exit code of every command, including an incomplete offline receipt.

Run `python3 -B tests/changes.py ./j` to compare paused and current commits offline. It covers both Git object formats, detached HEAD, rename pairs, type changes, terminal controls and missing objects. The process suite checks malformed or oversized replies, HEAD movement and interruption during the comparison.

Run `python3 -B tests/missing.py ./j` to check the hints of missing required files in both reports, including failed lookups that must leave results unchanged. Run `python3 -B tests/local_check.py ./j` to check offline rules in SHA-1 and SHA-256 repositories. It covers staged changes, detached HEAD, subdirectories, missing objects, exact commit selection and index preservation. The mock Git adapter rejects unexpected Git commands and simulates movement of HEAD and malformed tree metadata.

Run `python3 -B tests/linked_git.py ./j` to check saved worktrees whose `.git` is a symbolic link. It replaces the link, its target or the worktree while resume, sweep and departure inspect them, and requires every result to be unavailable or UNKNOWN.

The receipt suite checks a prior commit against a later synchronized checkout, an annotated tag, a non-commit tag, an inaccessible object and a SHA-256 repository. It moves lightweight and annotated tags on either side of a local remote to compare them with the clone. Also run `python3 -B tests/distribution.py` from a committed checkout for archive and installer checks. The distribution fixture verifies that staged and local files, replacement refs and inherited Git repository selectors cannot redirect the packaged snapshot away from the repository containing the packager. See [performance](audit/performance.md) for the separate paired benchmark.

Run `python3 -B tests/overview.py ./j` to exercise the sweep in a pseudo-terminal. The test covers all three statuses, filtered row identity, changing branches without changing commits, a missing project, hidden notes, refresh and paging through all 32 sessions at 38×14. The process fixture cancels a stalled sweep, verifies the Git child exited and starts a second sweep in the same terminal. Use `make demo` to explore a disposable session by hand.

Use the physical temporary directory for test homes. A symlinked TMPDIR on macOS would otherwise make a test depend on the [trusted symlink rule](decisions/002-session-storage.md#symlinks-above-the-state-directory). The `j-link-owners` build replaces reported file owners so an unprivileged run can cover that rule. When a pseudo-terminal returns to canonical mode, [Darwin's tty driver](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/tty.c) sets PENDIN until it processes the input queue. On macOS the tests query the queue length with FIONREAD before comparing every terminal attribute. No input is discarded and no flags are ignored.
