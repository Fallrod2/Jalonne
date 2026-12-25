#ifndef JARVIS_DEPARTURE_H
#define JARVIS_DEPARTURE_H

#include "report.h"
#include "snapshot.h"

int departure(int argc, char **argv);
/* Run every check. NULL selects the current worktree. The caller owns the
 * report and any surrounding text. seen, unless NULL, receives the root of the
 * worktree that the rows describe, or an empty root when none was found. */
void departure_inspect(struct report *r, const char *project, struct session *seen);

/* What the checkouts of the submodules tell about the commits that commit records for
 * them. One commit on no cached remote branch outweighs missing evidence, which
 * outweighs a commit that its checkout does not have. */
enum submodule_refs {
    SUBMODULE_REFS_UNKNOWN = -3, /* A query failed or a limit was reached. */
    SUBMODULE_REFS_SHALLOW,      /* Not found, but the history is cut. */
    SUBMODULE_REFS_ABSENT,       /* No cached remote branch to compare with. */
    SUBMODULE_REFS_FOUND,        /* All of them, or nothing to compare. */
    SUBMODULE_REFS_ELSEWHERE,    /* Not in the checkout. Its folder is a change then. */
    SUBMODULE_REFS_UNCACHED
};
/* Offline. in can hold the links of a scan, or is NULL. dirfd as for the snapshots.
 * left_out, unless NULL, tells that the submodule of an uncached commit has a remote
 * whose fetch settings leave branches out, so that the commit can be on one of them. */
enum submodule_refs submodule_refs(const struct inspection *in, struct output *o, int dirfd,
                                   const char *root, const char *commit, bool *left_out);
/* The row that departure and receipt add unless every commit was found. Ask before any
 * other Git call, since detail can name the failure of the last one. */
enum state submodule_refs_row(enum submodule_refs refs, const char **detail);
const char *submodule_refs_hint(enum submodule_refs refs, bool left_out);
/* Say in detail how many of the unstaged changes that the scan counted in s are
 * submodules. False without one. */
bool submodule_changes(struct output *o, int dirfd, const char *path,
                       const struct session *s, char detail[80]);
#define SUBMODULE_CHANGES_HINT \
    "Run git diff HEAD --ignore-submodules=none --submodule before a commit. Recording an older " \
    "commit undoes an update"

#endif
