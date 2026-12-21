#ifndef JARVIS_SNAPSHOT_H
#define JARVIS_SNAPSHOT_H

#include "git.h"
#include "store.h"

/* Check before inspecting saved sessions. Current-directory Git is unaffected. */
bool saved_git_allowed(void);
bool saved_root_accessible(const char *root);
bool valid_oid(const char *s);
/* NULL selects HEAD. Explicit IDs must resolve to that exact commit. */
bool resolve_commit(struct output *o, const char *id, char dest[65]);
bool resolve_commit_at(struct output *o, const char *path, const char *id, char dest[65]);
int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind);
int snapshot(struct session *s, struct output *o);
int snapshot_at(struct session *s, struct output *o, const char *path);
/* Inspect the saved root through a directory descriptor pinned by the caller. */
int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root);
/* 0 on success, 1 for configured filters, -1 if unavailable. */
int scan_changes(struct session *s, struct output *o, const char *path);

#endif
