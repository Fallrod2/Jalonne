# Defensive review

There was no authentication, credential database, cache or installer to migrate. Use [Git's trust model](https://git-scm.com/docs/git#_security). Do not inspect foreign .git directories or disable ownership protections. Trust the user's environment and remote configuration. A trusted helper can still have side effects. Keep private academic source local.

The adapter disables optional locks, replacement objects, lazy fetching, hooks and filesystem monitoring for its Git commands. It bounds each invocation to roughly ten seconds and 1 MiB of stdout. It restricts transports to file, SSH and HTTPS, requests noninteractive authentication and requires known SSH hosts. URL mismatch or ambiguous destinations prevent lookup. Suppress raw diagnostics and avoid stored logs.

Use [ls-remote](https://git-scm.com/docs/git-ls-remote) for exact matching and [ls-tree](https://git-scm.com/docs/git-ls-tree) for literal paths. Treat unavailable trees as unknown. Do not equate clean local state with acceptance. Validate index preservation, helper behavior and executable filter avoidance before release. If an installer is later offered, provide version-pinned artifacts and independently verifiable release integrity information.
