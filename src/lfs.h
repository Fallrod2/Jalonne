#ifndef JARVIS_LFS_H
#define JARVIS_LFS_H

#include "git.h"
#include "report.h"

/* Add one SKIPPED check for each path whose file in commit is only a Git LFS
 * pointer. Any other file adds nothing. Paths are literal, relative to the root,
 * without duplicates. Only local objects under 1 KiB are read, with at most two
 * Git calls for every 16 paths. No LFS program or server is contacted. */
void lfs_pointers(struct report *r, struct output *o, char *commit,
                  char *const paths[], size_t count);

/* Set each note to fixed text, or to NULL for a file that is read and is no script
 * with a UTF-8 byte order mark before #! or a first line that ends with CR LF. A file
 * of 64 KiB or more, or one that cannot be read with the others of its batch, gets a
 * note that it was not checked. Same paths and number of Git calls as above. Nothing
 * is executed. */
void script_line_ends(struct output *o, char *commit, char *const paths[],
                      const char *notes[], size_t count);

#endif
