#ifndef JARVIS_STORE_H
#define JARVIS_STORE_H

#include <stddef.h>

#define SESSION_LIMIT 32

struct session {
    char root[4096], branch[4096], head[65], note[1025];
    long long saved;
    int staged, modified, untracked;
};

struct history {
    size_t count;
    struct session items[SESSION_LIMIT];
};

/* Caller owns all arguments. Return 0 on success or -1 with errno set.
 * Most recent first. Saving a root replaces its previous entry.
 * Forget uses one-based positions. Zero explicitly removes all entries. */
int history_load(struct history *h);
int history_save(const struct session *s);
int history_forget(size_t number);

#endif
