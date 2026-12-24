# Git process review

## Scope and trust

Jalonne invokes Git synchronously with an argument vector in a single-threaded CLI. The caller owns a buffer for up to 1 MiB of standard output plus its terminating byte. An over-limit or interrupted reply is discarded. Each invocation has a ten-second monotonic deadline. A command involving multiple invocations can take longer. A child stuck in uninterruptible kernel I/O can delay reaping.

Only `ls-remote` receives a nonempty transport allowlist, limited to file, SSH and HTTPS and narrowed by the caller's `GIT_ALLOW_PROTOCOL`. Local commands receive an empty allowlist, including `remote get-url`. Git's [transport environment variable](https://git-scm.com/docs/git#Documentation/git.txt-GITALLOWPROTOCOL) overrides protocol-specific Git configuration. Set the environment variable explicitly when a narrower policy is required. `--no-lazy-fetch` also prevents implicit partial-clone object downloads.

The executable path, environment, Git metadata, credential helpers and SSH configuration must be trusted. The allowlist only constrains Git transport selection. It cannot isolate arbitrary helpers, prevent unrelated network access by external programs or seal inherited application descriptors. Git stdin and stderr are redirected to /dev/null, and stdout goes to a private pipe. Jalonne does not log raw transport diagnostics. The operator's own tracing settings can still capture private details.

Every Git child gets a built-in noninteractive `GIT_SSH_COMMAND`. Only the `ls-remote` of a live receipt replaces it with the [user's SSH command](../configuration.md#ssh-command). Git passes that string to a shell, so Jalonne parses it without one, quotes every word and places its own options first. Only known options pass. Relative paths and options that name a program are refused, since `ssh` starts in the inspected worktree. Repository and system scopes are read only to report that they were ignored, and `ssh.variant` cannot change the option syntax. The first `ssh` in PATH is trusted, so a relative or empty PATH entry can still select a file of the repository, as in a shell opened there.

Git's HTTPS transport starts its own helper with the URL as an argument. That process belongs to Git, and Jalonne cannot hide it. Jalonne adds no other process with a URL: it [matches certificate settings](../configuration.md#https-certificates) in memory.

## Interrupts and cleanup

The adapter previously could leave a Git child alive when the CLI received a termination signal. Closed standard streams could also cause descriptor reuse during redirection. The adapter now moves a conflicting pipe writer before redirecting the child's standard streams, and keeps Git in a separate process group.

During each invocation, short-lived handlers record INT, TERM, HUP and QUIT except when inherited as ignored. The collector checks cancellation at most every 100 ms while waiting on stdout. On cancellation, timeout or overflow, the parent signals the [process group](https://man7.org/linux/man-pages/man2/kill.2.html) and direct child, then [waits for the child](https://man7.org/linux/man-pages/man2/wait.2.html). It temporarily restores default SIGCHLD behavior so even an invoking process that ignored SIGCHLD cannot cause automatic reaping during the operation.

After cleanup the adapter restores the previous dispositions and re-raises a pending termination signal. In interactive mode the restored terminal handler requests a clean exit. Subsequent Git commands in that invocation fail immediately. A typed Ctrl-C in raw keyboard mode is a byte processed at the next keyboard read. Interactive sweeps, path comparisons, departure checks, saved context views and reloads also poll for cancellation while collecting Git output. Escape cancels just that action and discards any incomplete result. The interactive resize handler restarts interrupted system calls, so a resize does not turn blocked terminal output into a write error. External SIGKILL and helpers that leave the process group are outside these guarantees.

## Verification

Run `python3 -B tests/process.py ./j` to exercise descriptor reuse, inherited signal dispositions, protocol restrictions, noninteractive Git and signal delivery both before and after the output pipe closes. The pseudo-terminal test sends SIGTERM while an interactive refresh is blocked in Git and checks restoration of terminal attributes. Run `python3 -B tests/safety.py ./j --slow` for overflow, partial clone, deliberate timeout checks and configured fsmonitor, hook and filter programs that must not start. Run `python3 -B tests/ssh_command.py ./j` for the SSH command and its options. The fixtures use disposable local repositories.

GCC 14.2 `-fanalyzer` reported three possible descriptor leaks at the child-side dup2 calls. Those descriptors are 0, 1 and 2, intentionally retained through exec. Every failed setup path exits the child. The parent closes its own pipe ends after fork and collection. Recheck these findings after any future redirection changes.
