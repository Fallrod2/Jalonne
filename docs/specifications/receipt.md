# Receipt schema 1

A report contains schema (1), checks (ordered array), exit_code (integer) and academic_acceptance (null). Each check contains id, status and detail. The status vocabulary is PASS, FAIL, WARNING, SKIPPED and UNKNOWN. The object can contain multiple required_file checks in input order. For byte strings, JSON maps each original byte to the same numeric Unicode code point. Decode with Latin-1 encoding followed by the filesystem codec when necessary. Plain output escapes controls and non-ASCII bytes.

Repository and HEAD evidence precede local state. staged, unstaged and untracked describe presence. A failed scan emits worktree instead. target contains a full ref. remote contains the configured name when unambiguous. remote_commit contains the advertised object ID, peeled for annotated tags. An object check flags missing local objects or a non-commit. revision describes synchronized, ahead, behind, divergent or different. unpushed refers to HEAD reachability from the selected target, independent of other remotes.

A missing advertised ref fails. Transport failure leaves the remote unknown. Local tracking refs never supply live evidence. Shallow history can prevent proving divergence. Required paths use the exact advertised tree. Missing evidence never proves a path absent. Submodules are skipped. Checks with unmet prerequisites can be skipped or omitted. No check executes a build.

An explicit spec appends checks in file order with IDs required_file, executable_file and forbidden_path. Their details contain the rule operand. Invalid files fail with 64 before any Git inspection. A final branch and target lookup supplements the HEAD check. A detected change makes snapshot UNKNOWN.
