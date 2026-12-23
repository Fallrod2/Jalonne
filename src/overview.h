#ifndef JARVIS_OVERVIEW_H
#define JARVIS_OVERVIEW_H

#include "screen.h"
#include "store.h"

/* Enter with an active terminal. Return 0 for back, 1 for quit, 2 on error. */
int overview(const struct history *history, struct screen *v);

int browse_changes(const struct session *s, struct screen *v);

/* Poll for Esc, q or Ctrl-C while synchronous Git runs. Other keys are
 * discarded. End returns 0, 27, 'q' or -1 for Ctrl-C, EOF or termination. */
void cancel_begin(void);
int cancel_end(void);

#endif
