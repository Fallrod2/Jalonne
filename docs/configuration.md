# Configuration

Jalonne reads Git settings and accepts explicit assignment checklists. The local branch supplies branch.<name>.remote and branch.<name>.merge if available. Missing values default to origin and the current branch. An explicit remote bypasses both settings. An explicit branch or tag replaces the ref. A local upstream named "." is unsupported. So is a remote whose URL leads back to the inspected repository, including through another linked worktree, a checkout sharing its `refs` directory, a symlink or `insteadOf`. A separate local bare repository remains a valid remote. Remote names accept ASCII letters, digits, dot, underscore and hyphen, with no leading hyphen. If `branch.<name>.pushRemote` or its fallback `remote.pushDefault` selects a different destination, the inferred target is unknown. Use `--remote` to resolve it. Jalonne does not infer a submission ref from custom push refspecs. Specify the branch or tag from your assignment instructions.

## SSH command

A live receipt of an SSH remote uses your own SSH command. It follows Git's order: `GIT_SSH_COMMAND`, then `core.sshCommand` from your global Git configuration (including its `include` and `includeIf` files) or from the environment, then `GIT_SSH`. System and repository `core.sshCommand` settings are never used. For a per-course identity, use a global [conditional include](https://git-scm.com/docs/git-config#_conditional_includes) or your SSH configuration.

The command must be `ssh` or an absolute path ending in `/ssh`, followed by plain or quoted arguments. A leading `~/` expands to your home directory. Jalonne refuses other programs and wrappers, variables, substitutions, globs, redirections and command separators. It puts `BatchMode=yes`, `StrictHostKeyChecking=yes` and `UpdateHostKeys=no` before your arguments, so they cannot be overridden and no password or passphrase is asked. Load a protected key into your SSH agent first. Relative paths in arguments resolve as they do under Git, so prefer absolute or `~/` paths.

The receipt adds a SKIPPED `ssh_command` check when a repository setting is ignored, or when your command is unsupported or cannot be read. In the last two cases the built-in `ssh` runs instead. The check does not change the exit code and never prints the command.

## Checklists

Use repeated --require flags for individual paths or --spec FILE for a [reviewed assignment checklist](rules.md). No tracked configuration grants permission to run commands. See the decisions on [format](decisions/001-configuration.md) and [diagnostics](decisions/004-checklist-diagnostics.md).
