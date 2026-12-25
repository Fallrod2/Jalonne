#ifndef JARVIS_MODULES_H
#define JARVIS_MODULES_H

#include "git.h"
#include <stdbool.h>
#include <stddef.h>

struct declaration {
    const char *path;
    const char *url; /* NULL without a usable one, which a clone needs. */
};
/* Where the urls of recorded submodules lead. Combine them with |. */
enum source {
    SOURCE_LOCAL = 1,  /* A path, a file:// url, or ./ inside the repository, where
                        * no push puts another one. */
    SOURCE_BESIDE = 2  /* ../ next to the address of the remote. */
};

/* Read a git config -z --list reply of a .gitmodules file. The result points into
 * the modified reply, is sorted by path with the declaration that counts first
 * and is freed by the caller. NULL when the reply lost its end or memory is short. */
struct declaration *submodule_declarations(struct output *o, size_t *count);
/* Compare the links of a commit, whose total the caller has counted, with its own
 * .gitmodules. Return 1 if a link has no usable declaration, so that no clone can
 * fetch its files, 0 if every link has one and -1 if this cannot be determined, or
 * MODULES_NOT_FETCHED.
 * sources receives where the declared links lead. */
int undeclared_links(struct output *o, char *commit, size_t links, unsigned *sources);
/* Git reads an address as a path unless a scheme or host precedes the first slash. */
bool local_url(const char *url);
/* Whether an address starts with a Windows drive, such as C:/ or C:\. */
bool drive_path(const char *url);
/* 0 for any address on another machine. */
unsigned submodule_source(const char *url);
/* Whether one of the sources can only be fetched from this machine. remote is the
 * address that ../ urls start from, or NULL without a remote. */
bool local_sources(unsigned sources, const char *remote);
/* The same for a git remote -v reply, which is modified. -1 when several remotes
 * give different answers. */
int local_sources_listed(unsigned sources, struct output *remotes);

#endif
