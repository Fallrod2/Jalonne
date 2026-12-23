#define _XOPEN_SOURCE 700
#include "git.h"
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

/* Jalonne runs Git synchronously, one child at a time. Relay termination to
 * the original disposition only after closing the pipe and reaping Git. */
static volatile sig_atomic_t interrupted;
static int (*cancel_requested)(void);

void git_set_cancel(int (*requested)(void))
{
    cancel_requested = requested;
}

static int cancelled(void)
{
    return interrupted || (cancel_requested && cancel_requested());
}
static const int signals[] = {SIGINT, SIGTERM, SIGHUP, SIGQUIT, SIGCHLD};

static void cancel(int sig)
{
    interrupted = sig;
}

static int watch(struct sigaction *saved, size_t *count)
{
    struct sigaction action = {.sa_handler = cancel};
    sigemptyset(&action.sa_mask);
    for (; *count < sizeof signals / sizeof *signals; (*count)++) {
        int sig = signals[*count];
        if (sigaction(sig, NULL, &saved[*count]))
            return -1;
        if (sig == SIGCHLD)
            action.sa_handler = SIG_DFL; /* Keep the child's PID until waitpid. */
        else if (saved[*count].sa_handler == SIG_IGN)
            continue;
        if (sigaction(sig, &action, NULL))
            return -1;
    }
    return 0;
}

static int64_t millis(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) < 0)
        return -1;
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

/* Never widen a caller's transport allowlist, including an empty one. */
static int restrict_protocols(void)
{
    const char *allowed = getenv("GIT_ALLOW_PROTOCOL");
    const char *const protocols[] = {"file", "ssh", "https"};
    char result[sizeof "file:ssh:https"] = "";
    for (size_t i = 0; i < sizeof protocols / sizeof *protocols; i++) {
        const char *name = protocols[i];
        const char *p = allowed;
        while (p && *p) {
            size_t n = strcspn(p, ":");
            if (n == strlen(name) && !strncmp(p, name, n))
                break;
            p += n + (p[n] == ':');
        }
        if (p && !*p)
            continue;
        if (*result)
            strcat(result, ":");
        strcat(result, name);
    }
    return setenv("GIT_ALLOW_PROTOCOL", result, 1);
}

static char *parent_cwd(void)
{
    size_t size = 256;
    for (;;) {
        char *cwd = malloc(size);
        if (!cwd)
            return NULL;
        if (getcwd(cwd, size))
            return cwd;
        int saved = errno;
        free(cwd);
        if (saved != ERANGE || size > SIZE_MAX / 2) {
            errno = saved;
            return NULL;
        }
        size *= 2;
    }
}

/* Resolve PATH before a pinned-directory child changes its cwd. Relative and
 * empty entries therefore retain execvp's parent-directory meaning. */
static char *git_executable(void)
{
    const char *path = getenv("PATH");
    char *fallback = NULL;
    if (!path) {
        size_t size = confstr(_CS_PATH, NULL, 0);
        if (!size || !(fallback = malloc(size)) || confstr(_CS_PATH, fallback, size) != size) {
            free(fallback);
            return NULL;
        }
        path = fallback;
    }
    char *cwd = NULL, *result = NULL;
    const char *entry = path;
    for (;;) {
        size_t length = strcspn(entry, ":");
        bool absolute = length && entry[0] == '/';
        if (!absolute && !cwd)
            cwd = parent_cwd();
        const char *base = absolute ? NULL : cwd;
        size_t base_length = base ? strlen(base) : 0;
        if ((absolute || base) && length <= SIZE_MAX - base_length - 6) {
            size_t size = base_length + (base_length ? 1 : 0) + length +
                          (length ? 1 : 0) + sizeof "git";
            char *candidate = malloc(size);
            if (!candidate)
                break;
            char *p = candidate;
            if (base_length) {
                memcpy(p, base, base_length);
                p += base_length;
                *p++ = '/';
            }
            if (length) {
                memcpy(p, entry, length);
                p += length;
                *p++ = '/';
            }
            memcpy(p, "git", sizeof "git");
            struct stat st;
            if (!stat(candidate, &st) && S_ISREG(st.st_mode) && !access(candidate, X_OK))
                result = realpath(candidate, NULL);
            free(candidate);
            if (result)
                break;
        }
        if (!entry[length])
            break;
        entry += length + 1;
    }
    free(cwd);
    free(fallback);
    return result;
}

static void child(int fd[2], int dirfd, const char *executable,
                  char *const argv[], int remote)
{
    struct sigaction action = {.sa_handler = SIG_DFL};
    if (sigemptyset(&action.sa_mask) ||
        sigaction(SIGPIPE, &action, NULL) ||
        sigaction(SIGXFSZ, &action, NULL))
        _exit(125);
    if (setpgid(0, 0) < 0)
        _exit(125);
    if (dirfd >= 0 && fchdir(dirfd) < 0)
        _exit(125);
    close(fd[0]);
    int nullfd = open("/dev/null", O_RDWR);
    if (nullfd < 0 || dup2(nullfd, STDIN_FILENO) < 0 ||
        dup2(nullfd, STDERR_FILENO) < 0 || dup2(fd[1], STDOUT_FILENO) < 0)
        _exit(125);
    if (fd[1] > 2)
        close(fd[1]);
    if (nullfd > 2)
        close(nullfd);
    /* GIT_CONFIG redirects git config alone and can hide filters used by status. */
    if (unsetenv("GIT_CONFIG") ||
        setenv("GIT_TERMINAL_PROMPT", "0", 1) ||
        setenv("GIT_ASKPASS", "/bin/false", 1) ||
        setenv("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no", 1) ||
        (remote ? restrict_protocols() : setenv("GIT_ALLOW_PROTOCOL", "", 1)) ||
        setenv("LC_ALL", "C", 1))
        _exit(125);
    if (dirfd >= 0)
        execv(executable, argv);
    else
        execvp("git", argv);
    _exit(127);
}

/* Limit both the reply and the time spent waiting for a transport. A consumer
 * receives each read and may refuse it. Only the deadline then limits the
 * total, since out is reused for every read. */
static int collect(pid_t pid, int fd, struct output *out,
                   git_consumer consume, void *context)
{
    int64_t start = millis();
    out->len = 0;
    int eof = 0;
    while (start >= 0 && !cancelled()) {
        int64_t now = millis();
        if (now < 0 || now - start >= 10000)
            break;
        if (eof) {
            int status;
            pid_t r = waitpid(pid, &status, WNOHANG);
            if (r == pid) {
                out->data[out->len] = 0;
                return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
            }
            if (r < 0 && errno != EINTR)
                return -1;
            poll(NULL, 0, 1);
            continue;
        }
        struct pollfd p = {fd, POLLIN, 0};
        /* Bound the race between testing interrupted and entering poll. */
        int remaining = (int)(10000 - (now - start));
        int ready = poll(&p, 1, remaining < 100 ? remaining : 100);
        if (ready == 0)
            continue;
        if (ready < 0 && errno == EINTR)
            continue;
        if (ready <= 0)
            break;
        size_t room = consume ? CAP : CAP + 1 - out->len;
        ssize_t n = read(fd, out->data + out->len, room);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0 || out->len + (size_t)n > CAP)
            break;
        if (!consume)
            out->len += (size_t)n;
        else if (n && consume(context, out->data, (size_t)n))
            break;
        eof = n == 0;
    }
    kill(-pid, SIGKILL);
    kill(pid, SIGKILL);
    while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
    return -1;
}

static int run(struct output *out, int dirfd, const char *executable,
               char *const argv[], int remote, git_consumer consume, void *context)
{
    int fd[2];
    if (pipe(fd) < 0)
        return -1;
    /* A closed standard stream can become the write end of the pipe.
     * Keep it clear of the child's stdin and stderr redirections. */
    if (fd[1] <= STDERR_FILENO) {
        int moved = fcntl(fd[1], F_DUPFD, STDERR_FILENO + 1);
        if (moved < 0) {
            close(fd[0]);
            close(fd[1]);
            return -1;
        }
        close(fd[1]);
        fd[1] = moved;
    }
    pid_t pid = fork();
    if (pid == 0)
        child(fd, dirfd, executable, argv, remote);
    close(fd[1]);
    int result = pid < 0 ? -1 : collect(pid, fd[0], out, consume, context);
    close(fd[0]);
    return result;
}

static int git_run_from(struct output *out, int dirfd, char *const args[],
                        git_consumer consume, void *context)
{
    char *executable = dirfd >= 0 ? git_executable() : NULL;
    if (dirfd >= 0 && !executable) {
        out->len = 0;
        out->data[0] = 0;
        return 127;
    }
    char *argv[40] = {
        "git", "--no-optional-locks", "--no-lazy-fetch", "--no-replace-objects",
        "--literal-pathspecs", "-c", "core.fsmonitor=false",
        "-c", "core.hooksPath=/dev/null", "-c", "credential.interactive=false",
        "-c", "submodule.recurse=false", "-c", "gc.auto=0", NULL
    };
    size_t i = 0;
    while (argv[i])
        i++;
    for (size_t k = 0; args[k]; k++) {
        if (i + 1 >= sizeof argv / sizeof *argv) {
            free(executable);
            return -1;
        }
        argv[i++] = args[k];
    }
    argv[i] = NULL;
    if (cancelled() || !args[0]) {
        free(executable);
        return -1;
    }
    struct sigaction saved[sizeof signals / sizeof *signals];
    size_t count = 0;
    int result = -1;
    if (!watch(saved, &count) && !interrupted)
        result = run(out, dirfd, executable, argv, !strcmp(args[0], "ls-remote"),
                     consume, context);
    while (count) {
        count--;
        if (sigaction(signals[count], &saved[count], NULL))
            result = -1;
    }
    if (interrupted) {
        free(executable);
        raise(interrupted);
        return -1;
    }
    free(executable);
    return result;
}

int git_run(struct output *out, char *const args[])
{
    return git_run_from(out, -1, args, NULL, NULL);
}

int git_run_at(struct output *out, int dirfd, char *const args[])
{
    return dirfd < 0 ? -1 : git_run_from(out, dirfd, args, NULL, NULL);
}

int git_stream(struct output *out, int dirfd, char *const args[],
               git_consumer consume, void *context)
{
    return git_run_from(out, dirfd, args, consume, context);
}
