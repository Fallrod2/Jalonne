# 006. Compare commits from existing checkpoints

The session file already holds a worktree root and commit ID. Compare that exact commit with the local HEAD of the selected worktree. This avoids persisting another history of filenames or reading working files. The comparison cannot reconstruct uncommitted edits from a previous pause.

Reuse the exact session selector before running Git. Reject inherited repository and object store overrides for this command. Git can otherwise resolve a different checkout with the same saved commit even when the reported worktree root matches. Verify the worktree root, resolve both commits and pass the pinned IDs to a bounded recursive Git tree comparison. Disable rename detection, external diff helpers and text conversion. Submodule contents stay outside the comparison.

Validate every NUL-delimited status and path pair and the Git exit code before showing any paths. Retain the bounded reply while rechecking the worktree and HEAD. Reject a detected change. Changes that return to the original commit between observations may go unnoticed. A trusted worktree and Git environment are still required.

Keep the new report opt-in and separate from the ordinary session JSON. Omit private notes and absolute roots. The [JSON format](../specifications/changes.md) preserves arbitrary filename bytes.

The interactive dashboard runs the same comparison only when the user requests it for a highlighted pause. Index the validated in-memory reply for pagination and resize events. Keep the selection stable on return. Discard paths on exit or cancellation. The interactive view clips long names, so use the CLI for the full list.
