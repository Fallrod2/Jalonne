#ifndef JARVIS_RECEIPT_H
#define JARVIS_RECEIPT_H

#include "git.h"
#include <stdbool.h>

enum { RECEIPT_REMOTE = 4096 };
int receipt(int argc, char **argv);
/* Name the remote that j receipt selects without options. Return false when
 * it needs an explicit target. Reads local configuration only. */
bool receipt_remote(struct output *o, char remote[RECEIPT_REMOTE]);
/* Whether a path is relative, without empty or dot components. */
bool valid_path(const char *p);

#endif
