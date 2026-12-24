#ifndef JARVIS_MISSING_H
#define JARVIS_MISSING_H

#include "git.h"

enum { MISSING_LIMIT = 64 };

/* Why the entry of a validated ls-tree record fails a requirement for its exact
 * path, or NULL. A 100644 file can only fail an executable rule. */
const char *entry_hint(const char *record);
/* Give one certain, fixed reason for each non-NULL path that failed, or NULL.
 * At most MISSING_LIMIT paths, for a fixed number of Git calls. After one that
 * timed out, no later call queries Git again. No file is opened. The caller must
 * not derive any status from a reason. listing is a reply of ls-tree -r -t -z for the inspected revision with object
 * IDs of the given width. Without a valid listing, pass only paths that Git
 * proved absent from that revision. */
void missing_hints(const struct output *listing, size_t width, const char *const paths[],
                   const char *hints[], size_t count);

#endif
