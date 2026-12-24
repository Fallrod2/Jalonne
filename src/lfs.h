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

#endif
