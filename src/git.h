#ifndef JARVIS_GIT_H
#define JARVIS_GIT_H

#include <stdbool.h>
#include <stddef.h>

enum { CAP = 1024 * 1024 };
struct output {
    size_t len;
    /* A local command warned that it could not read something, or gave a warning
     * the adapter does not know, even if it exited 0. The text is discarded.
     * Never set for ls-remote. */
    bool warned;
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
/* Watch for Git protocol packets during ls-remote only, until called with false.
 * Over HTTPS, Git can exit as if a ref were missing when a web page answered. The
 * packets themselves are dropped. While watching, git_answered is false for a
 * latest call without proof, also when GIT_TRACE_PACKET already names a file or a
 * descriptor, because Git accepts only one destination. */
void git_watch_packets(bool wanted);
bool git_answered(void);
/* Time allowed to each later Git call, as whole seconds from 1 to 600. NULL or
 * empty keeps the current limit, ten seconds by default. -1 if invalid. */
int git_set_limit(const char *seconds);
/* Allow at most this many further Git calls, and none after one that timed out. The
 * others fail at once with the cause of that timeout, or GIT_FAILED. Bounds a pass
 * whose number of calls follows the content of a repository. Negative lifts the
 * limit. Return what was left of the previous one. */
int git_set_allowance(int calls);
int git_run(struct output *out, char *const args[]);
/* Why the latest run gave no usable Git exit status. No raw diagnostics.
 * GIT_REFUSED means that a stream consumer stopped a malformed reply. */
enum git_failure {
    GIT_COMPLETED, GIT_TIMEOUT, GIT_OUTPUT_LIMIT, GIT_NOT_STARTED, GIT_KILLED,
    GIT_REFUSED, GIT_FAILED
};
enum git_failure git_last_failure(void);
/* As after a complete call. Before a question that an earlier reply can answer, so
 * that its result is not blamed on an unrelated call in between. */
void git_forget_failure(void);
/* True when the latest Git call found no git executable on PATH. */
bool git_missing(void);
/* Run git version without the options of every other call, which an older Git
 * rejects. Only to name the Git that failed. */
int git_version(struct output *out);
/* Run Git with the child process rooted at an already opened directory.
 * The parent process never changes its working directory. */
int git_run_at(struct output *out, int dirfd, char *const args[]);
/* Pass stdout to consume piece by piece instead of keeping it. Pieces can split
 * a record anywhere. A nonzero return stops Git and fails the call. The total
 * may exceed CAP, but the deadline and cancellation still apply. The consumer
 * sees data before Git's exit status is known: discard its result on failure.
 * out is only scratch space. A negative dirfd means the current directory. */
typedef int (*git_consumer)(void *context, const char *data, size_t len);
int git_stream(struct output *out, int dirfd, char *const args[],
               git_consumer consume, void *context);
/* Like git_stream, with input lines of at most 512 bytes for Git. Only as many
 * whole lines as the pipe holds are given to this call. sent receives their size
 * in bytes, so that the caller can pass the others to a later call. */
int git_feed(struct output *out, int dirfd, char *const args[], const char *lines,
             size_t len, size_t *sent, git_consumer consume, void *context);
#define GIT(out, ...) git_run((out), (char *const[]){__VA_ARGS__, NULL})
#define GIT_AT(out, dirfd, ...) \
    git_run_at((out), (dirfd), (char *const[]){__VA_ARGS__, NULL})

#endif
