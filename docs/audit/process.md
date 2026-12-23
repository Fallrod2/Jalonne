# Git process review

## Scope and trust

Jalonne invokes Git synchronously with an argument vector in a single-threaded CLI. The caller owns a buffer for up to 1 MiB of standard output plus its terminating byte. An over-limit or interrupted reply is discarded. Index flags and worktree status are the exceptions: their records are evaluated as they arrive, reusing that buffer for each read, so a large set of tracked or untracked files is not limited by size. Paths are not kept. The counts are used only if both Git commands exit successfully and their last records are complete. Otherwise they are unknown. Each invocation, including these two, has a ten-second monotonic deadline. A command involving multiple invocations can take longer. A child stuck in uninterruptible kernel I/O can delay reaping.

Only `ls-remote` receives a nonempty transport allowlist, limited to file, SSH and HTTPS and narrowed by the caller's `GIT_ALLOW_PROTOCOL`. Local commands receive an empty allowlist, including `remote get-url`. Git's [transport environment variable](https://git-scm.com/docs/git#Documentation/git.txt-GITALLOWPROTOCOL) overrides protocol-specific Git configuration. Set the environment variable explicitly when a narrower policy is required. `--no-lazy-fetch` also prevents implicit partial-clone object downloads.

The executable path, environment, Git metadata, credential helpers and SSH configuration must be trusted. The allowlist only constrains Git transport selection. It cannot isolate arbitrary helpers, prevent unrelated network access by external programs or seal inherited application descriptors. Git stdin and stderr are redirected to /dev/null, and stdout goes to a private pipe. Jalonne does not log raw transport diagnostics. The operator's own tracing settings can still capture private details.

## Interrupts and cleanup

The adapter previously could leave a Git child alive when the CLI received a termination signal. Closed standard streams could also cause descriptor reuse during redirection. The adapter now moves a conflicting pipe writer before redirecting the child's standard streams, and keeps Git in a separate process group.

During each invocation, short-lived handlers record INT, TERM, HUP and QUIT except when inherited as ignored. The collector checks cancellation at most every 100 ms while waiting on stdout. On cancellation, timeout or overflow, the parent signals the [process group](https://man7.org/linux/man-pages/man2/kill.2.html) and direct child, then [waits for the child](https://man7.org/linux/man-pages/man2/wait.2.html). It temporarily restores default SIGCHLD behavior so even an invoking process that ignored SIGCHLD cannot cause automatic reaping during the operation.

After cleanup the adapter restores the previous dispositions and re-raises a pending termination signal. In interactive mode the restored terminal handler requests a clean exit. Subsequent Git commands in that invocation fail immediately. A typed Ctrl-C in raw keyboard mode is a byte processed at the next keyboard read. Interactive sweeps also poll for cancellation while collecting Git output. Escape cancels just the sweep and discards any incomplete table. External SIGKILL and helpers that leave the process group are outside these guarantees.

## Verification

Run `python3 -B tests/process.py ./j` to exercise descriptor reuse, inherited signal dispositions, protocol restrictions, noninteractive Git and signal delivery both before and after the output pipe closes. The pseudo-terminal test sends SIGTERM while an interactive refresh is blocked in Git and checks restoration of terminal attributes. Run `python3 -B tests/safety.py ./j --slow` for overflow, partial clone and deliberate timeout checks. The fixtures use disposable local repositories.

GCC 14.2 `-fanalyzer` reported three possible descriptor leaks at the child-side dup2 calls. Those descriptors are 0, 1 and 2, intentionally retained through exec. Every failed setup path exits the child. The parent closes its own pipe ends after fork and collection. Recheck these findings after any future redirection changes.
