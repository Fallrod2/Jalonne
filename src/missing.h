#ifndef JARVIS_MISSING_H
#define JARVIS_MISSING_H

#include "git.h"

enum { MISSING_LIMIT = 64 };

/* Why the entry of a validated ls-tree record fails a requirement for its exact
 * path, or NULL. A 100644 file can only fail an executable rule. */
const char *entry_hint(const char *record);
/* The closest entry seen so far for one required path. Start from zero. */
struct near_name {
    bool exact, letters; /* A name with other letter case outweighs other accents. */
    const char *hint; /* Fixed text, or NULL. */
    const char *parent; /* A link or submodule above the path: fixed text, or NULL. */
    const char *deeper; /* The path is a file in a subfolder: fixed text, or NULL. */
    const char *extension; /* One extra suffix at the same path, or NULL. */
};
/* Compare one entry of a validated ls-tree record with a path. The hint is certain
 * only once the whole listing was read without error. An exact name wins. */
void compare_name(struct near_name *near, const char *record, const char *name,
                  const char *path);
/* Give one certain, fixed reason for each non-NULL path that failed, or NULL.
 * At most MISSING_LIMIT paths, for a fixed number of Git calls. After one that
 * timed out, no later call queries Git again. No file is opened. The caller must
 * not derive any status from a reason. hints holds what compare_name found in the
 * inspected revision, which is kept, or NULL. Pass only paths that Git proved absent
 * from that revision or that have such a hint. */
void missing_hints(const char *const paths[], const char *hints[], size_t count);

#endif
