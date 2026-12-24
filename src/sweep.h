#ifndef JARVIS_SWEEP_H
#define JARVIS_SWEEP_H

#include "snapshot.h"
#include <stdbool.h>

struct observation {
    struct session now;
    struct operation operation;
    bool available, tracked, changed;
    unsigned ahead, behind;
    int local; /* See upstream_is_local. Meaningful only when tracked. */
    int embedded; /* See embedded_repositories. */
    enum submodule_folders submodules;
    const char *why; /* Fixed text for !tracked, NULL when no cause is known. */
};

const char *sweep_status(int code);
/* Call only on explicitly paused, trusted roots with no Git path overrides. */
int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o);
int sweep(int argc, char **argv);

#endif
