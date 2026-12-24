#ifndef JARVIS_SNAPSHOT_H
#define JARVIS_SNAPSHOT_H

#include "git.h"
#include "store.h"
#include <sys/types.h>

/* Room for "gitdir: ", a path as long as a saved root and line endings. */
enum { GITFILE_LIMIT = 4096 + 16 };

/* The marker is .git. Keeping it open prevents reuse of its inode. A regular
 * file names the real Git directory, so its bytes belong to its identity. */
struct saved_worktree {
    int fd, marker_fd;
    dev_t root_device;
    ino_t root_inode;
    dev_t entry_device; /* .git itself, never followed */
    ino_t entry_inode;
    dev_t marker_device; /* what .git leads to, the same object unless a link */
    ino_t marker_inode;
    bool marker_directory;
    size_t marker_length;
    char marker_text[GITFILE_LIMIT];
};

enum saved_worktree_state {
    SAVED_WORKTREE_ERROR = -1,
    SAVED_WORKTREE_UNAVAILABLE,
    SAVED_WORKTREE_AVAILABLE
};

/* Unfinished Git work in one worktree. Fixed strings only, never refs or messages. */
struct operation {
    const char *kind; /* "none" without one, NULL without complete evidence. */
    bool autostash;   /* Uncommitted edits are held outside the worktree and stash list. */
};

/* Check before inspecting saved sessions. Current-directory Git is unaffected. */
bool saved_git_allowed(void);
/* NULL when allowed, else a fixed variable name or prefix, never a value. */
const char *saved_git_override(void);
enum saved_worktree_state saved_worktree_open(struct saved_worktree *worktree,
                                               const char *root);
enum saved_worktree_state saved_worktree_unchanged(const struct saved_worktree *worktree,
                                                    const char *root);
void saved_worktree_close(struct saved_worktree *worktree);
bool valid_oid(const char *s);
/* NULL selects HEAD. Explicit IDs must resolve to that exact commit. */
bool resolve_commit(struct output *o, const char *id, char dest[65]);
bool resolve_commit_at(struct output *o, const char *path, const char *id, char dest[65]);
/* 0 with counts, -1 without evidence. A shallow clone yields counts only when
 * HEAD equals its upstream, since any other relation needs the cut history. */
int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind);
int cached_counts_at_fd(struct output *o, int dirfd, unsigned *ahead, unsigned *behind);
/* Return 1 if Git passed over an unusable .git and selected a repository above it,
 * 0 if not or if GIT_DIR chose the repository, -1 if unknown. */
int unusable_marker(struct output *o, const char *path);
/* After Git fails to open a repository, whether there may still be one here. Git
 * exits 128 both when there is none and when it refuses or cannot read one. False
 * only if every place it searches has no .git, or an empty directory. */
bool repository_possible(void);
/* Absolute top level of the worktree containing path. -1 if unavailable or if
 * Git is configured to inspect a directory that does not contain path, or a
 * parent that is the checkout of another repository, or if it passed over an
 * unusable .git. root is then empty. */
int worktree_root(struct output *o, const char *path, char *root, size_t size);
/* Whether a remote listed by git remote -v is a path or file:// URL: 1 if so, 2 if
 * it is the inspected repository or one of its worktrees, 0 for another address,
 * -1 if none can be read, -2 if a Git query failed. A push address also gives 2,
 * because a push updates the cached refs. A path can still be a network share. root
 * is the top level. o is scratch space. Uses dirfd unless it is negative. */
int remote_is_local(struct output *o, const struct output *list, int dirfd,
                    const char *root, const char *remote);
/* Merge the results of two remotes that can write the same cached ref. This
 * repository outweighs missing evidence, which outweighs a path. */
int combined_place(int a, int b);
/* Whether git remote -v lists a path or file:// URL for any remote but this one. */
bool other_path_remote(const struct output *list, const char *remote);
/* Step through git config -z --get-regexp '^remote\..*\.fetch$' from *at. Splits
 * each refspec that names a target: spec starts at its source, ref after the colon. */
bool next_refspec(struct output *config, size_t *at, char **name, char **spec, char **ref);
/* Whether a refspec such as +source:ref can put another ref's commit below
 * refs/remotes. A mirror of this repository copies each ref onto itself. */
bool refspec_caches(const char *spec, const char *ref);
/* Whether a refspec target, possibly a pattern, covers this full ref name. */
bool refspec_covers(const char *target, const char *ref);
/* The same as remote_is_local for the remote behind a branch's cached upstream,
 * combined with any other remote that writes the same cached ref. */
int upstream_is_local(struct output *o, int dirfd, const char *path, const char *root,
                      const char *branch);
int snapshot(struct session *s, struct output *o);
/* After snapshot fails, tell a directory without a worktree from one that Git
 * cannot inspect. False for incomplete evidence. */
bool worktree_absent(struct output *o);
int snapshot_at(struct session *s, struct output *o, const char *path);
/* True if Git, run from the pinned saved root, reports that root and uses its own
 * .git. A repository above a damaged one can name root as its core.worktree. */
bool saved_root_selected(struct output *o, int dirfd, const char *root);
/* Inspect the saved root through a directory descriptor pinned by the caller.
 * The first stops at the branch and commit: it leaves every count at -1. */
int revision_at_fd(struct session *s, struct output *o, int dirfd, const char *root);
int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root);
/* Inspect the worktree at dirfd, or the current directory when it is negative.
 * 0 on success, -1 if any part of the state is unreadable. */
int pending_operation(struct operation *op, struct output *o, int dirfd);
/* Known unfinished work. False for incomplete evidence, so test kind first. */
bool operation_pending(const struct operation *op);
/* While disabled, snapshots leave staged, modified and untracked unknown. */
void snapshot_set_scan(bool enabled);
/* 0 on success, 1 for configured filters unless no path selects them, 2 for
 * index flags that can hide edits, 3 for staged changes with files outside a
 * sparse checkout, -2 after a timeout, -1 if unavailable for another reason.
 * path can be nested in the worktree at root. */
int scan_changes(struct session *s, struct output *o, const char *path, const char *root);
/* Count unmerged paths from the index alone, for when that scan gives no counts.
 * No filter runs. Sets conflicts to -1 if the index is unavailable. Uses dirfd
 * unless it is negative. */
void index_conflicts(struct session *s, struct output *o, int dirfd, const char *path);
/* Options for a command that reads the index only. If files exist in a collapsed
 * directory, or sparse checkout was turned off without updating the index, Git
 * would otherwise expand a sparse index and can write objects. */
#define KEEP_SPARSE_INDEX "-c", "core.sparseCheckout=true", \
                          "-c", "sparse.expectFilesOutsideOfPatterns=true"
/* Look for index entries that link to another repository without a path and url
 * in the index's .gitmodules. Inspect the whole worktree at dirfd, or the one that
 * contains path if it is negative. From its root, Git could discover another one.
 * 0 if none, 1 if found, -1 if unavailable. Git never enters the linked repository. */
int embedded_repositories(struct output *o, int dirfd, const char *path);
/* 1 if Git ignores the current directory below root and nothing in it is tracked
 * or could be added without force, 0 otherwise, -1 if unavailable. */
int directory_ignored(struct output *o, const char *root);

#endif
