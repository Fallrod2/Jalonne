# Reporting a security concern

Report unintended disclosure of private data, unexpected program execution, unsafe installation behavior or worktree changes during passive checks. Maintainers review reports against the latest default branch and the most recent stable release when available. Older versions have no guaranteed backports.

## Request a private review

1. If **Security → Report a vulnerability** is available on the GitHub repository, use the [private reporting form](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).
2. If the button is absent, use a previously verified private maintainer contact if you have one. Otherwise, when issues are available, open a **contact request only** asking for a private reporting channel. Include no technical details, affected versions, files or links. Wait for a maintainer to establish a verified private route before sharing evidence.

Do not disclose sensitive details in a public issue, pull request, discussion, CI log or chat. If a credential was exposed, revoke it with its provider. Never send the credential to the project.

## What to share privately

Include the affected version, operating system, Git version, intended behavior, observed consequences and a minimal example using invented data in a disposable local repository. Share any safe workaround. Do not attach real credentials, repository addresses, private Git configuration, state files, academic materials or third-party code.

Maintainers should acknowledge privately, assess affected versions, reproduce safely, add regression coverage and coordinate a fix and disclosure with the reporter. Credit reporters only with their consent. The project makes no guaranteed response-time commitment.

## Trust boundaries

Inspect only clones whose Git metadata, environment, endpoints, helpers and configuration you trust. Jalonne does not isolate Git. Live receipts contact the selected service. Use offline options for local checks. Session notes are stored unencrypted and command arguments may be recorded by the shell. Read the [privacy guide](docs/privacy.md) before sharing output.
