# 003. Separate navigation, trust and live evidence

A developer may have thousands of unrelated checkouts under one directory. Treat an explicitly selected scan root as permission to enumerate paths. Do not start Git there. Keep one bounded, replaceable index to avoid silently combining incompatible roots or storing a trail of visits. Use deterministic ranking and refuse ties for jumps.

A pause is a separate choice to save context for one worktree. Only an explicit sweep revisits multiple paused directories. Keep cached evidence separate from live receipts. An upstream match says nothing about a separate push destination. Keep the offline codes and schema tied to their documented scope and name this limitation in the text output. Directory names, markers and file permissions cannot attest that a project remains trustworthy.

Named departure checks share the unique paused-session selector, environment guard and root checks with resume and sweep. Open the selected worktree without following a symlink and run every Git child from that pinned directory, including stash and branch checks. Recheck the saved path and `.git` identity around the inspection; persistent movement or replacement makes the evidence incomplete. Failed selection or later path drift cannot fall back to the caller's repository or a replacement checkout. Keep the saved path, query and note out of reports.

Departure also snapshots the same current or pinned worktree before and after its local evidence queries. Compare the root, branch, commit and staged, modified and untracked counts. A persistent difference makes the report incomplete rather than accepting results assembled across a transition. This is a bounded final sample, not an atomic repository snapshot; a change restored before the second sample remains outside the evidence.

Count a changed submodule pointer because it belongs to the superproject, but never start Git inside the submodule. Compare skip-worktree files that exist and report their real state. Treat assume-unchanged as incomplete evidence: Git status has no read-only option to compare those files, and a warning would claim an edit that may not exist.

An index link without a matching path and url in the recorded `.gitmodules` means files that no clone can retrieve, so departure warns and sweep asks for review. Read `.gitmodules` from the index, because an ignored or edited copy does not travel with the commit. Departure adds the check only when it has something to report, and sweep adds one JSON field, so schema 1 stays compatible. Do not enter the inner repository or judge whether a declared url works. Read the index as a stream and keep only link paths, so a large index stays complete. Keep a sparse index collapsed and compare it with the empty tree to see inside its directories, because expanding it makes Git write tree objects.

Apply the same directory pinning to every row of standalone and interactive sweep. Snapshot, cached-upstream counts and final branch checks must use one descriptor. Revalidate the saved path and `.git` identity before accepting CLEAN; persistent drift yields UNKNOWN even when the pinned checkout itself looked clean. A second worktree scan must also find no changes before CLEAN, for the same reason as in departure. Keep the branch and commit check last so it covers that scan, and accept the extra Git processes only on otherwise clean rows.

The `.git` identity covers the device, inode and type, and the bounded text of a gitfile. An in-place rewrite of a linked worktree's gitfile keeps its inode but redirects every later Git child. Hold the marker open during the inspection so its inode cannot be reused by a replacement.

Departure and sweep share one lookup of unfinished operations. Ask Git for the root refs, since the reftable backend does not store them as files, and open the per-worktree Git directory that Git reports for rebase, am and sequencer state. An unfinished operation or a pending autostash is a warning in departure and REVIEW in sweep, where a separate operation object explains a row whose counts are all zero. Any unreadable part is UNKNOWN.

Resume, path lookup and committed-path comparison also use one opened saved-worktree directory. Revalidate the saved path and `.git` marker before publishing current state, a navigation path or committed filenames. Persistent drift makes ordinary resume unavailable and makes the comparison fail without a partial list. This prevents a later Git command from following a replacement checkout, but cannot detect a temporary marker replacement restored before the final sample.

A local checkout and a remote tag can move together. For a live receipt, let a caller provide an earlier full commit ID using `--expect`. Compare it independently of HEAD and apply the existing incomplete-evidence policy. Avoid automatic retention of target names, identifiers and timestamps. Users control the earlier observation and must confirm they selected the same destination.

A remote name can stay the same while its URL changes, including through Git URL rewriting. Recheck the effective URLs locally after the single advertisement to catch persistent changes without another network request or storing endpoints. These samples cannot prove the identity of the server or provide an atomic snapshot.

Keep the CLI and versioned JSON as the integration boundary. Shell functions can change the parent directory and invoke the binary with quoted arguments. Reviewed rule files remain data only. Revisit plugins or a shared C ABI after concrete consumers show where the process boundary falls short.

## Interactive review

Share each inspection and status label with the standalone sweep. Keep results and the mapping from filtered rows to saved sessions in memory for the duration of one view. Movement, note display, filtering and resizing reuse those results. Only s from the dashboard or r in the review requests a new sweep. No worker, timer or queue visits paused projects in the background.

The synchronous Git adapter allows one cancellation callback while inspecting the list. The terminal checks for Escape or quit between commands and inside the bounded collection loop. Cancellation reaps the child group, clears the callback and discards the partial scan. The interactive result is for inspection. The standalone command retains its machine-readable contract.
