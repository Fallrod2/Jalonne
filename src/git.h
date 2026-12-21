#ifndef JARVIS_GIT_H
#define JARVIS_GIT_H

#include <stddef.h>

enum { CAP = 1024 * 1024 };
struct output {
    size_t len;
    char data[CAP + 1];
};

/* Single-threaded CLI only. The caller owns out. On failure its contents
 * are unspecified. Only ls-remote can use supported Git transports. */
int git_run(struct output *out, char *const args[]);
#define GIT(out, ...) git_run((out), (char *const[]){__VA_ARGS__, NULL})

#endif
