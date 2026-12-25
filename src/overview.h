#ifndef JARVIS_OVERVIEW_H
#define JARVIS_OVERVIEW_H

#include "screen.h"
#include "store.h"

/* Enter with an active terminal. Return 0 for back, 1 for quit, 2 on error. */
int overview(const struct history *history, struct screen *v);

int browse_changes(const struct history *h, struct screen *v);

/* What to do when history_reread() fails. */
#define STALE_NEXT "Esc back, then r reloads the list."

/* Read saved history again for a view that opens now: another process can have
 * changed it since the list was read. With a root, set *entry to the index of
 * the entry stored under exactly that path. Return NULL or a fixed sentence.
 * An unreadable history is never reported as a removal. */
const char *history_reread(struct history *h, const char *root, size_t *entry);

/* Poll for Esc, q or Ctrl-C while synchronous Git runs. Other keys are
 * discarded. End returns 0, 27, 'q' or -1 for Ctrl-C, EOF or termination. */
void cancel_begin(void);
int cancel_end(void);

#endif
