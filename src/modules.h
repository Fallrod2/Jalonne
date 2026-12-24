#ifndef JARVIS_MODULES_H
#define JARVIS_MODULES_H

#include "git.h"
#include <stdbool.h>
#include <stddef.h>

struct declaration {
    const char *path;
    bool usable; /* It also names a url, which a clone needs. */
};

/* Read a git config -z --list reply of a .gitmodules file. The result points into
 * the modified reply, is sorted by path with the declaration that counts first
 * and is freed by the caller. NULL when memory is short. */
struct declaration *submodule_declarations(struct output *o, size_t *count);
/* Compare the links of a commit, whose total the caller has counted, with its own
 * .gitmodules. Return 1 if a link has no usable declaration, so that no clone can
 * fetch its files, 0 if every link has one and -1 if this cannot be determined. */
int undeclared_links(struct output *o, char *commit, size_t links);

#endif
