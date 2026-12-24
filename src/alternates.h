#ifndef JARVIS_ALTERNATES_H
#define JARVIS_ALTERNATES_H

#include "git.h"
#include <stdbool.h>

#define ALTERNATES_UNAVAILABLE "alternate store unavailable, check objects/info/alternates"

/* Report whether every object store this repository borrows from can be opened,
 * along with its pack directory if there is one.
 * Inspect the worktree at dirfd, or the current directory when it is negative.
 * False also covers a chain Git ignores and any incomplete inspection. This does
 * not verify the content of a store: objects missing from it go unnoticed. */
bool alternates_available(struct output *o, int dirfd);
/* The same check with the replies of rev-parse --show-cdup and --git-path objects,
 * already read from dirfd. */
bool alternates_available_at(struct output *o, int dirfd, const char *cdup,
                             const char *path);

#endif
