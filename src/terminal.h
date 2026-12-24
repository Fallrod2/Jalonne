#ifndef JARVIS_TERMINAL_H
#define JARVIS_TERMINAL_H

/* One interactive dashboard at a time. Close also runs on normal exit. */
int terminal_open(void);
void terminal_close(void);

/* Arrow keys, apart from every byte a key can send. */
enum { KEY_UP = 256, KEY_DOWN };

/* Enter maps to LF, resize to w, EOF or interruption to -1. */
int terminal_key(void);
/* Nonblocking check between sweep steps. Zero means no key. */
int terminal_poll(void);
/* Nonzero once a signal asked the interactive view to close. */
int terminal_stopped(void);

#endif
