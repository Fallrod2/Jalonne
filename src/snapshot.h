#ifndef JARVIS_SNAPSHOT_H
#define JARVIS_SNAPSHOT_H

#include "git.h"
#include "store.h"
#include <sys/types.h>

struct saved_worktree {
    int fd;
    dev_t root_device;
    ino_t root_inode;
    dev_t entry_device; /* .git itself, never followed */
    ino_t entry_inode;
    dev_t marker_device; /* what .git leads to, the same object unless a link */
    ino_t marker_inode;
    bool marker_directory;
};

enum saved_worktree_state {
    SAVED_WORKTREE_ERROR = -1,
    SAVED_WORKTREE_UNAVAILABLE,
    SAVED_WORKTREE_AVAILABLE
};

/* Check before inspecting saved sessions. Current-directory Git is unaffected. */
bool saved_git_allowed(void);
enum saved_worktree_state saved_worktree_open(struct saved_worktree *worktree,
                                               const char *root);
enum saved_worktree_state saved_worktree_unchanged(const struct saved_worktree *worktree,
                                                    const char *root);
void saved_worktree_close(struct saved_worktree *worktree);
bool valid_oid(const char *s);
/* NULL selects HEAD. Explicit IDs must resolve to that exact commit. */
bool resolve_commit(struct output *o, const char *id, char dest[65]);
bool resolve_commit_at(struct output *o, const char *path, const char *id, char dest[65]);
int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind);
int cached_counts_at_fd(struct output *o, int dirfd, unsigned *ahead, unsigned *behind);
int snapshot(struct session *s, struct output *o);
/* After snapshot fails, tell a directory without a worktree from one that Git
 * cannot inspect. False for incomplete evidence. */
bool worktree_absent(struct output *o);
int snapshot_at(struct session *s, struct output *o, const char *path);
/* Inspect the saved root through a directory descriptor pinned by the caller.
 * The first stops at the branch and commit: it leaves every count at -1. */
int revision_at_fd(struct session *s, struct output *o, int dirfd, const char *root);
int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root);
/* 0 on success, 1 for configured filters, -1 if unavailable. */
int scan_changes(struct session *s, struct output *o, const char *path);

#endif
