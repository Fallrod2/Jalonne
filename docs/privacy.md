# Privacy and limits

Use only clones with trusted Git metadata, environment, endpoints, SSH configuration and credential helpers. Git documents [why untrusted metadata is unsafe](https://git-scm.com/docs/git#_security). Project build files are never run. Jarvis does not sandbox Git or its authentication infrastructure.

Online inspection contacts the selected Git service. Git may use your normal credentials. Jarvis prints no URLs or raw Git diagnostics. Reports may contain the repository basename, remote name, refs, commit IDs and requested paths. Review before sharing. No report, notes, analytics or credentials are saved by Jarvis. Use --offline to skip the live query. Transports are limited to file, SSH and HTTPS, intersected with any existing GIT_ALLOW_PROTOCOL restriction.

Submodules and ignored files are outside worktree inspection. Configuration of clean or process filters, including global Git LFS filters, causes an UNKNOWN worktree result. This conservative choice can affect unrelated clones. Git index flags such as assume-unchanged can hide edits. Passing checks establish neither instructor intent nor academic acceptance.
