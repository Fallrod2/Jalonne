# Command reference

Running j, j --help or j receipt --help prints local help.

    j receipt [--json] [--offline] [--remote NAME]
              [--branch NAME | --tag NAME] [--require PATH]...

- --remote chooses a configured remote with a simple name. Different fetch and push URLs or multiple URLs leave the target unresolved.
- --branch and --tag select an exact ref. Use one on a detached HEAD. Without either, the current branch supplies the target, subject to upstream rules in [configuration](configuration.md).
- --require checks a literal repository-relative regular file in the advertised revision. Repeat up to 64 times. Symlinks and directories fail. Absolute paths, empty components and dot segments are invalid.
- --offline skips the live query. It reports incomplete evidence.
- --json selects a single schema 1 object. Plain text never uses terminal color or interactive prompts.

Exit 0 means no warnings, failures or unknown checks. Exit 1 indicates a failure or warning. Exit 2 takes precedence for incomplete evidence or output failure. Usage errors return 64 and print to stderr. Option values starting with two hyphens are rejected to prevent a missing argument from consuming --offline. Inspect all checks even when the exit code is 2.

## [Workspace](workspace.md)

    j pause [NOTE] [--json]
    j recent [--json]
    j resume [N] [--json | --path]
    j forget N | --all

Save context explicitly, list projects in newest-first order and compare a saved branch and commit with the current worktree. No checkout or upload occurs.
