#ifndef JARVIS_MODULES_H
#define JARVIS_MODULES_H

#include "git.h"

/* Compare the links of a commit, whose total the caller has counted, with its own
 * .gitmodules. Return 1 if a link has no usable declaration, so that no clone can
 * fetch its files, 0 if every link has one and -1 if this cannot be determined. */
int undeclared_links(struct output *o, char *commit, size_t links);

#endif
