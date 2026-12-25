#ifndef JARVIS_LINKS_H
#define JARVIS_LINKS_H

#include "git.h"

enum { LINKS_OUTSIDE = 1, LINKS_UNREAD = 2, LINKS_UNFETCHED = 4 };

/* Judge every symbolic link recorded in a commit by its text alone, read from
 * local objects. Return a set of flags: LINKS_OUTSIDE if one is absolute or
 * climbs above the repository root, here or on Windows, LINKS_UNREAD if one could not be
 * judged.
 * LINKS_UNFETCHED is added if this is only because a partial clone did not fetch it.
 * No target is opened. A negative dirfd means the current directory. */
unsigned outside_links(struct output *o, int dirfd, const char *commit);

#endif
