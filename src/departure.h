#ifndef JARVIS_DEPARTURE_H
#define JARVIS_DEPARTURE_H

#include "report.h"

int departure(int argc, char **argv);
/* Run every check. NULL selects the current worktree. The caller owns the
 * report and any surrounding text. */
void departure_inspect(struct report *r, const char *project);

#endif
