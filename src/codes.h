#ifndef JARVIS_CODES_H
#define JARVIS_CODES_H

/* Every stable code that schema 1 JSON can carry. docs/specifications/codes.md
 * is the public contract: never rename, reuse or remove a value. A code is a
 * constant, so it cannot carry a path, a note or the value of a variable. */
#define CODE_SAVED_UNCONFIRMED "saved_unconfirmed"
#define CODE_HISTORY_DAMAGED "history_damaged"
#define CODE_HISTORY_BUSY "history_busy"
#define CODE_INDEX_DAMAGED "index_damaged"
#define CODE_STATE_UNSAFE "state_unsafe"
#define CODE_STATE_LOCATION "state_location"
#define CODE_NO_SPACE "no_space"
#define CODE_NO_LOCKS "no_locks"
#define CODE_GIT_OVERRIDE "git_override"
#define CODE_NO_UNIQUE_PROJECT "no_unique_project"
#define CODE_WORKTREE_UNAVAILABLE "worktree_unavailable"
#define CODE_CHANGED "changed_during_inspection"
#define CODE_GIT_FILTERS "git_filters"
#define CODE_INDEX_FLAGS "index_flags"
#define CODE_SPARSE_FILES "sparse_files"
#define CODE_CHANGES_UNKNOWN "changes_unknown"
#define CODE_SUBMODULE "submodule_unusable"
#define CODE_SUBMODULE_COMMIT "submodule_no_commit"
#define CODE_SUBMODULE_REFS "submodule_not_compared"
#define CODE_NO_COMMIT "no_commit"
#define CODE_SAVED_COMMIT_MISSING "saved_commit_missing"
#define CODE_COMMIT_UNREADABLE "commit_unreadable"
#define CODE_DETACHED "detached_head"
#define CODE_SHALLOW "shallow_history"
#define CODE_OBJECTS "objects_unavailable"
#define CODE_NO_UPSTREAM "no_cached_upstream"
#define CODE_SUBMODULE_ADDRESS "submodule_address"
#define CODE_QUERY_FAILED "query_failed"
#define CODE_OTHER "other"

#endif
