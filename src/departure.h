#ifndef JARVIS_DEPARTURE_H
#define JARVIS_DEPARTURE_H

#include "report.h"
#include "snapshot.h"

int departure(int argc, char **argv);
/* Run every check. NULL selects the current worktree. The caller owns the
 * report and any surrounding text. seen, unless NULL, receives the root of the
 * worktree that the rows describe, or an empty root when none was found. */
void departure_inspect(struct report *r, const char *project, struct session *seen);
/* Whether these names, relative to root, include every ref file below root in the opened
 * common directory. Sorts them. */
bool ref_names_complete(char **names, size_t count, const char *root, int common,
                        bool reftable);

/* What the checkouts of the submodules tell about the commits that commit records for
 * them. One commit on no cached remote branch outweighs missing evidence, which
 * outweighs a commit that its checkout does not have. */
enum submodule_refs {
    SUBMODULE_REFS_UNKNOWN = -3, /* A query failed or a limit was reached. */
    SUBMODULE_REFS_SHALLOW,      /* Not found, but the cut history can hide it. */
    SUBMODULE_REFS_ABSENT,       /* No cached remote branch to compare with. */
    SUBMODULE_REFS_FOUND,        /* All of them, or nothing to compare. */
    SUBMODULE_REFS_ELSEWHERE,    /* Not in the checkout. Its folder is a change then. */
    SUBMODULE_REFS_UNCACHED
};
/* What must come before a push of the uncached commit. */
enum push_advice {
    PUSH_ONLY,
    PUSH_AFTER_FETCH, /* Fetch settings leave branches out, and one of them can have it. */
    PUSH_FULL_HISTORY /* The submodule is shallow, and a server can refuse such a push. */
};
/* Offline. in can hold the links of a scan, or is NULL. dirfd as for the snapshots.
 * advice, unless NULL, is about the submodule of an uncached commit. */
enum submodule_refs submodule_refs(const struct inspection *in, struct output *o, int dirfd,
                                   const char *root, const char *commit,
                                   enum push_advice *advice);
/* The row that departure and receipt add unless every commit was found. Ask before any
 * other Git call, since detail can name the failure of the last one. */
enum state submodule_refs_row(enum submodule_refs refs, const char **detail);
const char *submodule_refs_hint(enum submodule_refs refs, enum push_advice advice);
/* Say in detail how many of the unstaged changes that the scan counted in s are
 * submodules. False without one. */
bool submodule_changes(struct output *o, int dirfd, const char *path,
                       const struct session *s, char detail[80]);
#define SUBMODULE_CHANGES_HINT \
    "Run git diff HEAD --ignore-submodules=none --submodule before a commit. Recording an older " \
    "commit undoes an update"
/* The next step for a submodule folder, the same in departure and receipt. An update
 * replaces edits there without asking, so the copy always comes first. */
#define COPY_FOLDER_HINT "Copy this folder before any repair or git submodule update"
#define LOOSE_FILES_HINT "Find it with git submodule status, copy it before any repair"
#define NO_COMMIT_HINT "Run git log -1 in each submodule, copy the folder before any repair"

#endif
