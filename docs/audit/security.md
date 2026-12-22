# Defensive review for 0.2.0

## Trusted inputs and passive checks

Trust the installed executable, PATH, environment, Git configuration, worktrees, state parent directories and explicitly selected remote endpoints. Follow [Git’s trust model](https://git-scm.com/docs/git#_security). Never disable ownership checks to inspect a foreign clone. Jalonne does not sandbox Git. Helpers, tracing and shell hooks can have side effects.

- Only live receipt requests an advertisement. Local Git invocations have an empty transport allowlist. The adapter limits stdout to 1 MiB per invocation, applies a ten-second deadline, disables optional locks, replacement objects, lazy fetching, hooks and filesystem monitoring and avoids raw diagnostics. See [process review](process.md) for SSH, helper and signal limitations.
- Status is skipped on configured external clean or process filters. Rules inspect tree entries and modes without running builds. [ls-remote](https://git-scm.com/docs/git-ls-remote) supplies live evidence. Its complete bounded reply must be well formed and name the requested base ref exactly once; malformed, unexpected or duplicate records remain UNKNOWN, and only tags may have a peeled record. [ls-tree](https://git-scm.com/docs/git-ls-tree) uses local objects. Missing evidence remains visible. Tests compare worktree, index and ref bytes before and after receipts.
- Discovery reads directory metadata under one explicit root. A match never authorizes a Git invocation in that project. Sweep inspects only previously paused paths. Users must still trust any replacement at the same path. Session and index files are private, unencrypted and removed separately. See [privacy](../privacy.md) before sharing reports.
- Native installation requires a trusted digest and limits archive size and members. It writes the binary to a user-selected trusted prefix. Existing files require explicit replacement. Source installation refuses collisions. Neither installer authenticates the publisher. Review the [release checklist](../distribution.md).

## Supply chain

[OpenSSF Scorecard](https://scorecard.dev/) checks security practices such as workflow permissions, pinned actions and review controls. This repository pins action revisions, requests read-only content access, has a reporting policy, and separates verification from manual staging. Confirm branch protection, review enforcement, private reporting, runner availability and artifact authentication on the hosting service. Recheck history, personal data and redistribution rights before publication. A local pattern scan alone cannot establish that the tree is safe to publish.

[OpenSSF Criticality Score](https://github.com/ossf/criticality_score/blob/main/README.md) estimates ecosystem importance from project signals. Its 0–1 scale carries no security assurance. Neither score is claimed here. Do not send private repository data to external scoring services. After a public launch, retain the input date, tool version and evidence with any reported result.
