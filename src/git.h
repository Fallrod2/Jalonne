#ifndef JARVIS_GIT_H
#define JARVIS_GIT_H

#include <stdbool.h>
#include <stddef.h>

enum { CAP = 1024 * 1024 };
struct output {
    size_t len;
    bool over_limit; /* The last run failed because its reply exceeded CAP. */
    char data[CAP + 1];
};

/* Single-threaded CLI only. The caller owns out. On failure its contents
 * are unspecified. Only ls-remote can use supported Git transports. */
/* Optional cooperative cancellation while a synchronous inspection runs.
 * The callback must not re-enter Git. Clear it before leaving the view. */
void git_set_cancel(int (*requested)(void));
/* Replace the built-in SSH command for ls-remote only. The caller keeps the
 * string alive and clears it with NULL. It must already be non-interactive. */
void git_set_ssh_command(const char *command);
int git_run(struct output *out, char *const args[]);
/* Run Git with the child process rooted at an already opened directory.
 * The parent process never changes its working directory. */
int git_run_at(struct output *out, int dirfd, char *const args[]);
#define GIT(out, ...) git_run((out), (char *const[]){__VA_ARGS__, NULL})
#define GIT_AT(out, dirfd, ...) \
    git_run_at((out), (dirfd), (char *const[]){__VA_ARGS__, NULL})

#endif
