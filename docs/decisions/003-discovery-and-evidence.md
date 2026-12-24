# 003. Separate navigation, trust and live evidence

A developer may have thousands of unrelated checkouts under one directory. Treat an explicitly selected scan root as permission to enumerate paths. Do not start Git there. Keep one bounded, replaceable index to avoid silently combining incompatible roots or storing a trail of visits. Use deterministic ranking and refuse ties for jumps.

A pause is a separate choice to save context for one worktree. Only an explicit sweep revisits multiple paused directories. Keep cached evidence separate from live receipts. An upstream match says nothing about a separate push destination. Keep the offline codes and schema tied to their documented scope and name this limitation in the text output. Directory names, markers and file permissions cannot attest that a project remains trustworthy.

Named departure checks share the unique paused-session selector, environment guard and root checks with resume and sweep. Open the selected worktree without following a symlink and run every Git child from that pinned directory, including stash and branch checks. Recheck the saved path and `.git` identity around the inspection; persistent movement or replacement makes the evidence incomplete. Failed selection or later path drift cannot fall back to the caller's repository or a replacement checkout. Keep the saved path, query and note out of reports.

Departure also snapshots the same current or pinned worktree before and after its local evidence queries. Compare the root, branch, commit and staged, modified and untracked counts. A persistent difference makes the report incomplete rather than accepting results assembled across a transition. This is a bounded final sample, not an atomic repository snapshot; a change restored before the second sample remains outside the evidence.

Count a changed submodule pointer because it belongs to the superproject, but never start Git inside the submodule. Compare skip-worktree files that exist and report their real state. Treat assume-unchanged as incomplete evidence: Git status has no read-only option to compare those files, and a warning would claim an edit that may not exist.

An index link without a matching path and url in the recorded `.gitmodules` means files that no clone can retrieve, so departure warns and sweep asks for review. Read `.gitmodules` from the index, because an ignored or edited copy does not travel with the commit. Departure adds the check only when it has something to report, and sweep adds one JSON field, so schema 1 stays compatible. Do not enter the inner repository or judge whether a declared url works. Read the index as a stream and keep only link paths, so a large index stays complete. Keep a sparse index collapsed and compare it with the empty tree to see inside its directories, because expanding it makes Git write tree objects. A worktree scan can expand it only without staged changes, when every tree already exists. Otherwise report UNKNOWN if a collapsed directory exists on disk.

Git can exit successfully after omitting an unreadable branch, tag or linked worktree, and does not always print a warning. Departure therefore compares Git's lists with the entry names in the common Git directory and reports UNKNOWN for any unexplained entry. It never parses ref contents, so Git remains the only judge of validity. The walk never follows links below `refs/heads` and stops at fixed entry and depth limits, with UNKNOWN beyond them, because crafted links could otherwise make it endless. On macOS a decomposed name is matched to Git's precomposed one by file identity, which avoids carrying Unicode tables. Packed refs and reftable have no per-branch entry to compare; document that limit rather than report every such repository as incomplete.

Apply the same directory pinning to every row of standalone and interactive sweep. Snapshot, cached-upstream counts and final branch checks must use one descriptor. Revalidate the saved path and `.git` identity before accepting CLEAN; persistent drift yields UNKNOWN even when the pinned checkout itself looked clean. A second worktree scan must also find no changes before CLEAN, for the same reason as in departure. Keep the branch and commit check last so it covers that scan, and accept the extra Git processes only on otherwise clean rows.

When Git cannot resolve `HEAD^{commit}`, ask for `HEAD` in the same pinned directory. A valid object ID lets sweep distinguish an unreadable commit from an unborn branch without parsing Git's diagnostics. The ID alone cannot establish a current snapshot.

The `.git` identity covers the device, inode and type, and the bounded text of a gitfile. An in-place rewrite of a linked worktree's gitfile keeps its inode but redirects every later Git child. Hold the marker open during the inspection so its inode cannot be reused by a replacement.

Departure and sweep share one lookup of unfinished operations. Ask Git for the root refs, since the reftable backend does not store them as files, and open the per-worktree Git directory that Git reports for rebase, am and sequencer state. An unfinished operation or a pending autostash is a warning in departure and REVIEW in sweep, where a separate operation object explains a row whose counts are all zero. Any unreadable part is UNKNOWN.

Resume, path lookup and committed-path comparison also use one opened saved-worktree directory. Revalidate the saved path and `.git` marker before publishing current state, a navigation path or committed filenames. Persistent drift makes ordinary resume unavailable and makes the comparison fail without a partial list. This prevents a later Git command from following a replacement checkout, but cannot detect a temporary marker replacement restored before the final sample.

With certificate checks off, an HTTPS answer can come from any server. Receipt keeps the advertised commit but warns, so that exit 0 never rests on an unidentified server. SSH already requires a known host key. Git can match a setting to a URL with `git config --get-urlmatch`, but only when the URL is an argument, visible to other users. Receipt therefore lists the settings, lets Git resolve scopes, includes and booleans, and applies Git's matching rules in memory. It does not decode escapes. If that could change the answer, the result is UNKNOWN.

A local checkout and a remote tag can move together. For a live receipt, let a caller provide an earlier full commit ID using `--expect`. Compare it independently of HEAD and apply the existing incomplete-evidence policy. Avoid automatic retention of target names, identifiers and timestamps. Users control the earlier observation and must confirm they selected the same destination.

A tag in the clone can also disagree with the server, after a rejected push or a move by a teammate. When a receipt names a tag, compare the two and warn without deciding which one is right. The local tag never stands in for the advertisement.

Without a named tag, only mention that a local tag on HEAD was not checked. Developers keep private tags and tags already published, so a warning would often be wrong, and asking the server about each tag would widen the query. The notice points to the check that gives an answer.

A gitlink without a usable declaration in the advertised commit means files that no clone can retrieve, so receipt warns instead of only noting that links exist. The commit alone proves it. Read its `.gitmodules` from that commit, because a local copy does not travel with it. Keep declared submodules informational: whether their url works needs another remote, which receipt does not contact.

A remote name can stay the same while its URL changes, including through Git URL rewriting. Recheck the effective URLs locally after the single advertisement to catch persistent changes without another network request or storing endpoints. These samples cannot prove the identity of the server or provide an atomic snapshot.

A remote that is a path can be a copy on the same disk or a share that a school really uses. Receipt cannot tell them apart, so it only mentions the path, without printing it, and leaves the exit code alone.

Keep the CLI and versioned JSON as the integration boundary. Shell functions can change the parent directory and invoke the binary with quoted arguments. Reviewed rule files remain data only. Revisit plugins or a shared C ABI after concrete consumers show where the process boundary falls short.

## Interactive review

Share each inspection and status label with the standalone sweep. Keep results and the mapping from filtered rows to saved sessions in memory for the duration of one view. Movement, note display, filtering and resizing reuse those results. Only s from the dashboard or r in the review requests a new sweep. No worker, timer or queue visits paused projects in the background.

The synchronous Git adapter allows one cancellation callback while inspecting the list. The terminal checks for Escape or quit between commands and inside the bounded collection loop. Cancellation reaps the child group, clears the callback and discards the partial scan. The interactive result is for inspection. The standalone command retains its machine-readable contract.
