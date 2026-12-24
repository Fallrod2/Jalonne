#ifndef JARVIS_NAMES_H
#define JARVIS_NAMES_H

#include <stdbool.h>

/* An accented letter has two Unicode spellings that look the same: one
 * character, or a plain letter followed by a combining mark. With either set,
 * both spellings of the letters from U+00C0 to U+017F are equal. Otherwise
 * bytes are compared. Try bytes first, so that an exact name always wins. */

/* The next unit of a string, or 0 at its end. A unit below 128 is ASCII. */
unsigned name_unit(const char **s, bool either);
bool same_name(const char *a, const char *b, bool either);
/* The last components of an absolute path, as many as in the query. An absolute
 * query selects the whole path. NULL if the path has too few components. */
const char *name_suffix(const char *path, const char *query);

#endif
