#ifndef JARVIS_SWEEP_H
#define JARVIS_SWEEP_H

#include "departure.h"
#include "snapshot.h"
#include "workspace.h"
#include <stdbool.h>

/* Why the worktree or its upstream is unknown. j sweep prints the text and j -i the
 * short words, so a new cause cannot reach one of them alone. */
struct sweep_cause {
    struct cause why;
    const char *brief; /* At most 19 columns. NULL without a text. */
    const char *next;  /* At most 25 columns. NULL to sweep again. The view completes
                        * SWEEP_RESUME with the number of the row. */
};
#define SWEEP_RESUME "j resume"

struct observation {
    struct session now;
    struct operation operation;
    bool available, tracked, changed;
    unsigned ahead, behind;
    int local; /* 2 for this same repository. See upstream_is_local. Meaningful only when tracked. */
    int several; /* See several_push_addresses. Meaningful only when tracked. */
    int embedded; /* See embedded_repositories. */
    int local_modules; /* Submodule urls that only work here. Set by the same call. */
    enum submodule_folders submodules;
    int letters; /* See inspected_letters. */
    enum submodule_refs refs; /* Of the commits that HEAD records for submodules. */
    enum saved_commit commit;
    const struct sweep_cause *worktree, *upstream; /* NULL when known. */
    const struct cause *changes; /* The same. scan_cause has its short words. */
};

/* Evidence that needs attention beside the changes, the counts and the revision. */
struct sweep_alert {
    const char *text, *kind; /* The kind of operation follows the text, or is empty. */
    const char *brief; /* At most 20 columns, except for a kind of operation. */
    const char *word;  /* What it is about, for the narrowest line. */
    bool operation;
};
#define SWEEP_ALERTS 6
/* In the order of the plain row: names, submodules, then operations. For an available
 * worktree only. Return the number found. */
size_t sweep_alerts(const struct observation *obs, struct sweep_alert found[SWEEP_ALERTS]);
/* An unavailable object store can also make the scan fail, so name it first. */
bool sweep_store_unavailable(const struct observation *obs);

const char *sweep_status(int code);
/* Call only on explicitly paused, trusted roots with no Git path overrides. */
int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o);
int sweep(int argc, char **argv);

#endif
