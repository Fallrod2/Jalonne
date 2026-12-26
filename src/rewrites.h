#ifndef JARVIS_REWRITES_H
#define JARVIS_REWRITES_H

#include "snapshot.h"

/* git filter-branch with --all also rewrites the cached remote branches, and keeps the
 * previous commit of refs/remotes/X in refs/original/refs/remotes/X. Such a cached branch
 * matches the rewritten local one although no server has these commits. */
#define REWRITES_BELOW "refs/original/refs/remotes/"
/* Put this after the upstream, the first field but for %(HEAD) or a remote name, in the
 * format of a for-each-ref call that also gets REWRITES_BELOW. Git sorts refs/original
 * after refs/heads, and no upstream starts with an equals sign. */
#define REWRITES_MARK "%(if:equals=refs/original)%(refname:rstrip=-2)%(then)=%(end)"
/* Remove those lines from the end of a reply. Return whether there was one. */
bool rewrites_cut(struct output *o);

struct rewrites {
    char *text;
    char **items; /* Full names of cached refs that prove nothing. */
    size_t count, imported; /* The first imported entries were written by fast-import. */
    bool all; /* The evidence is incomplete, so no cached ref counts. */
};
/* Whether the opened common directory has a file below refs/original for a cached ref, or
 * a reflog of one that may end with a rewrite or an import. Runs
 * no Git. Reftable has no such files, so then only refs/original counts, once listed. */
bool rewrites_possible(int common, bool reftable);
/* Judge what is true now: a fetch or push recorded after the rewrite makes a cached ref
 * count again. listed is the answer of rewrites_cut. Without it and without
 * rewrites_possible, this needs no Git call, else two plus one for fetch settings if
 * a cached ref came from fast-import. Keeps no other output. path and
 * dirfd as for the snapshots. */
void rewrites_read(struct rewrites *w, bool listed, int dirfd, const char *path, int common,
                   bool reftable);
bool rewrites_any(const struct rewrites *w);
/* GAP_IMPORTED, GAP_REWRITTEN or GAP_NONE. */
enum fetch_gap rewrites_has(const struct rewrites *w, const char *ref);
void rewrites_free(struct rewrites *w);
/* The same for one cached ref, from the facts of a scan if it has them. */
enum fetch_gap cached_ref_rewritten(const struct inspection *in, bool listed, int dirfd,
                                    const char *path, const char *ref);

#endif
