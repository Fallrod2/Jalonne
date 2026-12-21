#ifndef JARVIS_OVERVIEW_H
#define JARVIS_OVERVIEW_H

#include "screen.h"
#include "store.h"

/* Enter with an active terminal. Return 0 for back, 1 for quit, 2 on error. */
int overview(const struct history *history, struct screen *v);

#endif
