#ifndef JARVIS_SWEEP_H
#define JARVIS_SWEEP_H

#include "departure.h"
#include "snapshot.h"
#include "workspace.h"
#include <stdbool.h>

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
    enum submodule_refs refs; /* Of the commits that HEAD records for submodules. */
    enum saved_commit commit;
    const struct cause *worktree, *changes, *upstream; /* NULL when known. */
};

const char *sweep_status(int code);
/* Call only on explicitly paused, trusted roots with no Git path overrides. */
int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o);
int sweep(int argc, char **argv);

#endif
