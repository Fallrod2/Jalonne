#ifndef JARVIS_NAMES_H
#define JARVIS_NAMES_H

#include <stdbool.h>
#include <stddef.h>

/* An accented letter has two Unicode spellings that look the same: one
 * character, or a plain letter followed by a combining mark. With either set,
 * both spellings of the letters from U+00C0 to U+017F are equal. Otherwise
 * bytes are compared. Try bytes first, so that an exact name always wins. */

/* The next unit of a string, or 0 at its end. A unit below 128 is ASCII. */
unsigned name_unit(const char **s, bool either);
bool same_name(const char *a, const char *b, bool either);
/* Whether two different names are equal once ASCII letter case is ignored. A
 * filesystem that ignores case lets Git open a branch under both. */
bool case_variant(const char *a, const char *b);
#define CASE_DIFFERS "HEAD differs only by letter case from a listed local branch, " \
                     "switch to the listed name"
/* The last components of an absolute path, as many as in the query. An absolute
 * query selects the whole path. NULL if the path has too few components. */
const char *name_suffix(const char *path, const char *query);
/* The folder name of a path. */
const char *last_component(const char *path);
/* Extend the last component of paths[self] until no other path ends the same way. The
 * whole path is the last resort. */
const char *distinct_suffix(const char *const paths[], size_t count, size_t self);

#endif
