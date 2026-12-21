# Configuration

Jarvis reads Git settings and accepts explicit assignment checklists. The local branch supplies branch.<name>.remote and branch.<name>.merge if available. Missing values default to origin and the current branch. An explicit remote bypasses both settings. An explicit branch or tag replaces the ref. A local upstream named "." is unsupported. Remote names accept ASCII letters, digits, dot, underscore and hyphen, with no leading hyphen. If `branch.<name>.pushRemote` or its fallback `remote.pushDefault` selects a different destination, the inferred target is unknown. Use `--remote` to resolve it. Jarvis does not infer a submission ref from custom push refspecs. Specify the branch or tag from your assignment instructions.

Use repeated --require flags for individual paths or --spec FILE for a [reviewed assignment checklist](rules.md). No tracked configuration grants permission to run commands. See [the format decision](decisions/001-configuration.md).
