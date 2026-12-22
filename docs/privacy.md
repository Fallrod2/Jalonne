# Privacy and limits

Use only clones with trusted Git metadata, environment, endpoints, SSH configuration and credential helpers. Git documents [why untrusted metadata is unsafe](https://git-scm.com/docs/git#_security). Project build files are never run. Jalonne does not sandbox Git or its authentication infrastructure.

Online inspection contacts the selected Git service. Git may use your normal credentials. Jalonne prints no URLs or raw Git diagnostics. A live receipt compares the resolved fetch and push URLs in memory before and after the query. This cannot detect temporary changes that revert between checks or changes to the service behind an unchanged URL. Reports may contain the repository basename, remote name, refs, commit IDs and requested paths. Review before sharing. Receipt stores no reports, notes, analytics or credentials. Workspace commands can persist the private data described below. Use --offline to skip the live query. Transports are limited to file, SSH and HTTPS, intersected with any existing GIT_ALLOW_PROTOCOL restriction.

Submodules and ignored files are outside worktree inspection. Configuration of clean or process filters, including global Git LFS filters, causes an UNKNOWN worktree result. This conservative choice can affect unrelated clones. Git index flags such as assume-unchanged can hide edits. Passing checks establish neither instructor intent nor academic acceptance.

## Saved sessions

Resume, sweep, `departure --project` and interactive inspections of saved worktrees refuse the following environment variables even when empty. Git hooks may set these for a different repository.

- `GIT_DIR`, `GIT_WORK_TREE`, `GIT_COMMON_DIR`, `GIT_INDEX_FILE` and `GIT_IMPLICIT_WORK_TREE`
- `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_SHALLOW_FILE` and `GIT_GRAFT_FILE`
- `GIT_CONFIG`

All Git child processes drop `GIT_CONFIG` because it can redirect configuration probes independently of other commands. Current-worktree checks still honor an explicit index. Use a trusted environment. These checks do not isolate arbitrary Git configuration.

Only an explicit pause records project context. The unencrypted file lives at `$XDG_STATE_HOME/jarvis/sessions.v1` or `$HOME/.local/state/jarvis/sessions.v1`. The Jalonne directory must be owned by you and mode 0700, its files 0600. Symlinks and parent traversals are refused. Keep this location outside every repository and shared folder. Pause rejects a state directory within the current worktree. A lock file may remain after forgetting every entry.

Saved data includes absolute paths and any notes you supply. No file contents, remote URLs, command logs or credentials are collected. Recent omits notes. Resume and pause JSON can reveal them. Shell history may record the arguments to pause. Using `j pause --stdin` keeps the note out of Jalonne arguments. A command that produces the text can still expose it in its own arguments, history or files. The saved note remains unencrypted. Both `--stdin` and `--keep-note` include the note when combined with pause JSON. A project selector, including the `--project=NAME` form for a leading dash, can disclose names in command history. Resume reads a matching session only from the local history and requires a unique match before inspecting Git. To remove a single entry by name, use `j forget --project NAME`. The selector can remain in shell history. Use `j forget --all` to remove saved sessions. This cannot remove backups or shell history. Inspect only trusted local worktrees and trusted saved paths.

The optional `j resume --changes` report and the **c** dashboard view include commit IDs and repository-relative paths. The dashboard also shows the selected project name. Paging uses the comparison already in memory. Filenames can reveal private information. Both views omit the saved root, note and file contents. Resume, path lookup and committed-path comparison pin one opened worktree directory for their Git children and compare the saved path and `.git` identity before publishing a successful result. A persistent move, replacement or disappearance makes the inspection unavailable, and a committed-path comparison emits no partial list. The comparison reads Git tree metadata for the chosen session only, with lazy fetch, external diff helpers and text conversion disabled. It saves no additional history. Pinning prevents later commands from following a replacement path; it does not authenticate Git metadata or detect a temporary marker swap restored before the final check.

The dashboard reads current Git status and cached upstream counts. It never polls servers or opens saved worktrees in the background. Selecting a detail in interactive mode invokes the same inspection as resume. Dashboard JSON contains paths and revision metadata. Project and branch names are visible on screen. Personal notes stay hidden in the summary.

Departure inspects local branch tracking, stash presence, conflicts and the number of worktrees. It transfers nothing. A rules file is read only when explicitly selected. Validation errors can disclose a line number and an error category. They omit the filename and rule text. The operands of a valid checklist appear in the receipt and local checklist report. `j spec check` uses local commit and tree metadata only. It displays the selected commit ID and rule line numbers. An explicit commit ID and the checklist filename may also appear in shell history. It stores no result and never looks up the remote. Keep sensitive data out of them. No directive can run a program, grant access or change the remote.

A named departure check pins the opened worktree directory for its Git children and compares the saved path and `.git` identity before and after the inspection. A persistent move, replacement or disappearance produces incomplete evidence without printing the path. This prevents a path swap from redirecting later Git commands to another checkout; it does not make untrusted Git metadata safe or authenticate a replacement at the same path.

Git receives an empty transport allowlist for local operations. Only explicit remote advertisement queries enable file, SSH or HTTPS. Set GIT_ALLOW_PROTOCOL for a narrower policy. It overrides protocol-specific configuration. The [process audit](audit/process.md) describes the trust boundary and interrupt handling.

## Indexed and paused projects

An explicit scan stores the selected root and discovered paths in projects.v1. It looks for Git markers without opening the metadata or invoking Git in discovered checkouts. Use j scan --clear to remove this index separately. Search results and JSON disclose paths. Shell completion uses static text. Sourcing an optional function changes only the current shell, whose own directory hooks may run.

Sweep is different. It runs Git in explicitly paused projects only. Use it only when these directories and their metadata are still trusted. The standalone command omits saved notes. Dashboard startup never sweeps. Pressing s in the interactive list checks the paused projects shown in that dashboard session. Enter in the resulting view reveals a saved path and note on screen. Keep this in mind when sharing a terminal. The review does not persist results. Doctor reads the session file to check integrity and prints no notes or paths.

Sweep and interactive review pin each opened worktree directory for all Git children, then compare the saved path and `.git` identity after inspection. A persistent move, replacement or disappearance produces UNKNOWN. This prevents later commands from following a replacement path; it does not authenticate Git metadata or detect a temporary marker swap restored before the final check.

An expected commit ID is used for comparison in memory. It can appear in process listings and shell history. Keep any earlier receipt, target and observation time in your own private storage. Jalonne never saves receipts automatically.
