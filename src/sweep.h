#ifndef JARVIS_SWEEP_H
#define JARVIS_SWEEP_H

#include "snapshot.h"
#include "workspace.h"
#include <stdbool.h>

/* Why evidence is missing: a value from codes.h for JSON and the same cause in
 * words for the plain report, NULL when there is nothing to add. */
struct cause {
    const char *code, *text;
};

struct observation {
    struct session now;
    struct operation operation;
    bool available, tracked, changed;
    unsigned ahead, behind;
    int local; /* 2 for this same repository. See upstream_is_local. Meaningful only when tracked. */
    int embedded; /* See embedded_repositories. */
    int local_modules; /* Submodule urls that only work here. Set by the same call. */
    enum submodule_folders submodules;
    enum saved_commit commit;
    const struct cause *worktree, *changes, *upstream; /* NULL when known. */
};

const char *sweep_status(int code);
/* Call only on explicitly paused, trusted roots with no Git path overrides. */
int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o);
int sweep(int argc, char **argv);

#endif
