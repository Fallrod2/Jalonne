#ifndef JARVIS_SNAPSHOT_H
#define JARVIS_SNAPSHOT_H

#include "git.h"
#include "store.h"

int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind);
int snapshot(struct session *s, struct output *o);
int snapshot_at(struct session *s, struct output *o, const char *path);
/* 0 on success, 1 for configured filters, -1 if unavailable. */
int scan_changes(struct session *s, struct output *o, const char *path);

#endif
