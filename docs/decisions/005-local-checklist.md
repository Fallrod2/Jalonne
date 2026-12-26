# 005. Keep local checklist evidence separate from receipts

A developer may need to find a missing file before a push, even without a configured remote. Use an explicit `spec check` command. An offline receipt still leaves the remote revision unverified. Local checklist JSON has a distinct scope so an integration can label the result accurately.

Resolve HEAD to a full commit ID before listing the tree. Check HEAD again afterwards and report incomplete evidence if it moved or became unreadable. This can miss a change followed by a return to the original commit. A caller can pin a full ID instead. Require the exact resolved ID to match so abbreviated IDs and annotated tag objects cannot stand in for the selected commit.

Both commands evaluate the same tree listing as Git writes it, in memory that does not grow with the number of files. Results are published only after Git succeeded on a complete last record. Never inspect staged or working files to fill gaps in a commit. An invalid or incomplete listing leaves every rule unknown. A listing also stops at a submodule, so an exclusion below one stays unknown. Keep line numbers in the parsed checklist for local output and leave the receipt contract intact.

Names matched by a rule can be private, so reports omit them unless `spec check` receives `--show-paths`. Bound the list to 10 names of at most 4,095 bytes per rule and keep the total count. Receipt reports are meant to be shared and do not offer the option. A failed exclusion has a fixed hint instead, which names the option or, in a receipt, the local command.
