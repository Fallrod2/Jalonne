#define _XOPEN_SOURCE 700
#include "git.h"
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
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
static const char *ssh_command;
static int input_fd = -1; /* Set by git_feed for one call. */
static bool packets_wanted, packets_seen;
static int packet_fd = -1; /* Write end of the trace pipe during one ls-remote. */
static int limit_ms = 10000;
static int allowance = -1;
static enum git_failure failure;

void git_set_ssh_command(const char *command)
{
    ssh_command = command;
}

void git_watch_packets(bool wanted)
{
    packets_wanted = wanted;
}

bool git_answered(void)
{
    return !packets_wanted || packets_seen;
}

enum git_failure git_last_failure(void)
{
    return failure;
}

void git_forget_failure(void)
{
    failure = GIT_COMPLETED;
}

void git_set_cancel(int (*requested)(void))
{
    cancel_requested = requested;
}

int git_set_limit(const char *seconds)
{
    if (!seconds || !*seconds)
        return 0;
    int value = 0;
    for (; *seconds >= '0' && *seconds <= '9' && value <= 600; seconds++)
        value = value * 10 + (*seconds - '0');
    if (*seconds || value < 1 || value > 600)
        return -1;
    limit_ms = value * 1000;
    return 0;
}

int git_set_allowance(int calls)
{
    int left = allowance;
    allowance = calls;
    return left;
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

/* Copy the absolute entries of PATH. A relative or empty entry would let the
 * open folder choose which program runs. An unset PATH means the system one. */
static char *absolute_path(void)
{
    const char *path = getenv("PATH");
    size_t size = path ? strlen(path) + 1 : confstr(_CS_PATH, NULL, 0);
    char *result = size ? malloc(size) : NULL;
    if (!result)
        return NULL;
    if (path)
        memcpy(result, path, size);
    else if (confstr(_CS_PATH, result, size) != size) {
        free(result);
        return NULL;
    }
    char *end = result;
    for (const char *entry = result;;) {
        size_t length = strcspn(entry, ":");
        bool last = !entry[length];
        if (*entry == '/') {
            if (end != result)
                *end++ = ':';
            memmove(end, entry, length);
            end += length;
        }
        if (last)
            break;
        entry += length + 1;
    }
    *end = 0;
    return result;
}

/* Find Git as execvp would, in absolute entries only. */
static char *git_executable(void)
{
    char *path = absolute_path();
    char *candidate = path ? malloc(strlen(path) + sizeof "/git") : NULL;
    bool found = false;
    for (const char *entry = path; candidate && !found && *entry;) {
        size_t length = strcspn(entry, ":");
        memcpy(candidate, entry, length);
        memcpy(candidate + length, "/git", sizeof "/git");
        struct stat st;
        /* Keep a final symlink: wrappers dispatch on the invoked name. */
        found = !stat(candidate, &st) && S_ISREG(st.st_mode) && !access(candidate, X_OK);
        entry += length + (entry[length] == ':');
    }
    free(path);
    if (!found) {
        free(candidate);
        return NULL;
    }
    return candidate;
}

/* Git also traces to a file or an open descriptor chosen by the user. Leave that
 * choice alone. Other values are off or lead to the discarded stderr. */
static bool packets_traced(void)
{
    const char *value = getenv("GIT_TRACE_PACKET");
    return value && (*value == '/' || (*value >= '3' && *value <= '9' && !value[1]));
}

static void child(int fd[2], int err[2], int dirfd, const char *executable,
                  char *const argv[], int remote)
{
    struct sigaction action = {.sa_handler = SIG_DFL};
    if (sigemptyset(&action.sa_mask) ||
        sigaction(SIGPIPE, &action, NULL) ||
        sigaction(SIGXFSZ, &action, NULL))
        _exit(125);
    /* Both calls make Git lead a new group, which collect() can kill as a whole.
     * Only a live query can start ssh, and an ssh for a jump host never gets the
     * options below. A new session leaves it no terminal to ask on. Local calls
     * keep the cheaper group: Linux can give each new session its own scheduling
     * group. */
    if (remote ? setsid() < 0 : setpgid(0, 0) < 0)
        _exit(125);
    if (dirfd >= 0 && fchdir(dirfd) < 0)
        _exit(125);
    close(fd[0]);
    if (err[0] >= 0)
        close(err[0]);
    int nullfd = open("/dev/null", O_RDWR);
    if (nullfd < 0 || dup2(input_fd >= 0 ? input_fd : nullfd, STDIN_FILENO) < 0 ||
        dup2(err[1] >= 0 ? err[1] : nullfd, STDERR_FILENO) < 0 ||
        dup2(fd[1], STDOUT_FILENO) < 0)
        _exit(125);
    if (fd[1] > 2)
        close(fd[1]);
    if (err[1] > 2)
        close(err[1]);
    if (nullfd > 2)
        close(nullfd);
    if (input_fd > 2)
        close(input_fd);
    /* Git, ssh and helpers search the same entries. */
    char *path = absolute_path();
    if (!path || setenv("PATH", path, 1))
        _exit(125);
    /* GIT_CONFIG redirects git config alone and can hide filters used by status.
     * Grafts invent ancestry like replacement refs. Name a file that cannot
     * exist, as Git prints a deprecation hint for any graft file it can open. */
    if (unsetenv("GIT_CONFIG") ||
        /* Commands choose their pathspecs. Some refuse these inherited modes. */
        unsetenv("GIT_GLOB_PATHSPECS") || unsetenv("GIT_NOGLOB_PATHSPECS") ||
        unsetenv("GIT_ICASE_PATHSPECS") ||
        setenv("GIT_GRAFT_FILE", "/dev/null/none", 1) ||
        setenv("GIT_TERMINAL_PROMPT", "0", 1) ||
        setenv("GIT_ASKPASS", "/bin/false", 1) ||
        /* Without a terminal, ssh would open a window instead. Before OpenSSH 8.4
         * it ignores the first variable, and an unset second one means a default. */
        (remote && (setenv("SSH_ASKPASS_REQUIRE", "never", 1) ||
                    setenv("SSH_ASKPASS", "/bin/false", 1))) ||
        setenv("GIT_SSH_COMMAND", remote && ssh_command ? ssh_command :
               "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no", 1) ||
        /* Both commands are ssh. No setting may choose the option syntax of another
         * program: ssh would read the port of a PuTTY command as something else. */
        (remote && setenv("GIT_SSH_VARIANT", "ssh", 1)) ||
        (remote ? restrict_protocols() : setenv("GIT_ALLOW_PROTOCOL", "", 1)) ||
        setenv("LC_ALL", "C", 1))
        _exit(125);
    /* Git accepts only a one-digit descriptor. The ones closed above are free. */
    int trace = packet_fd > 9 ? fcntl(packet_fd, F_DUPFD, STDERR_FILENO + 1) : packet_fd;
    if (trace != packet_fd)
        close(packet_fd);
    if (trace >= 0 && trace <= 9) {
        const char digit[] = {(char)('0' + trace), 0};
        if (setenv("GIT_TRACE_PACKET", digit, 1))
            _exit(125);
    } else if (trace >= 0)
        close(trace); /* Without one, no packet is ever seen. */
    execvp(executable, argv); /* A path. Most C libraries also run a script without #!. */
    _exit(127);
}

/* The stderr line being read. It can hold a path, so never relay it. */
struct diagnostic {
    size_t len;
    char line[8192];
};

static bool starts(const char *line, const char *prefix)
{
    return !strncmp(line, prefix, strlen(prefix));
}

/* Known warnings that leave the reported paths complete. */
static bool harmless(const char *line, const char *reason)
{
    static const char *const known[] = {
        /* Git drops such patterns by definition. */
        "warning: Negative patterns are ignored in git attributes",
        /* Git falls back to full pattern matching or drops a repetition. */
        "warning: unrecognized pattern: '",
        "warning: unrecognized negative pattern: '",
        "warning: your sparse-checkout file may have issues: pattern '",
        "warning: disabling cone pattern matching",
        /* HEAD itself takes precedence over a branch or tag with that name. */
        "warning: refname 'HEAD' is ambiguous.",
        /* These settings affect only writes, display or foreign repositories. */
        "warning: core.fsyncObjectFiles is deprecated",
        "warning: ignoring unknown core.fsync",
        "warning: Unknown value for 'diff.submodule' config variable: '",
        "warning: Found errors in 'diff.dirstat' config variable:",
        "warning: safe.directory '",
        "warning: unknown trace value for '",
        "warning: trace2: unknown value for '"
    };
    for (size_t i = 0; i < sizeof known / sizeof *known; i++)
        if (starts(line, known[i]))
            return true;
    if (starts(line, "warning: could not open '") && strstr(line, "' for tracing: "))
        return true;
    /* Git never follows a symbolic link used as either file in the worktree.
     * It does follow one in .git/info, so a loop there is a read failure. */
    return starts(line, "warning: unable to access '") && !strcmp(reason, strerror(ELOOP)) &&
           (strstr(line, ".gitignore': ") || strstr(line, ".gitattributes': "));
}

/* Git can skip what it cannot read and still exit 0. It then prints a warning,
 * or only "path: system error" for a tracked file. Unfamiliar warnings count as
 * incomplete. Hints, traces and wrapper output have neither form. */
static bool incomplete(const char *line)
{
    const char *reason = NULL;
    for (const char *p = line; (p = strstr(p, ": ")); p += 2)
        reason = p + 2;
    if (!reason || harmless(line, reason))
        return false;
    if (starts(line, "warning: ") || starts(line, "error: "))
        return true;
    /* Covers every errno value on Linux, macOS and the BSDs. */
    for (int error = 1; error < 134; error++)
        if (!strcmp(reason, strerror(error)))
            return true;
    return false;
}

/* Consume one available block. False means that none is available. */
static bool drain(int fd, struct diagnostic *d, struct output *out)
{
    char block[1024];
    if (fd < 0)
        return false;
    ssize_t n = read(fd, block, sizeof block);
    if (n < 0)
        return errno == EINTR;
    for (ssize_t i = 0; i < n; i++) {
        bool end = block[i] == '\n';
        if (!end)
            d->line[d->len++] = block[i];
        if (end || d->len == sizeof d->line - 1) {
            d->line[d->len] = 0;
            out->warned = out->warned || !end || incomplete(d->line);
            d->len = 0;
        }
    }
    return n > 0;
}

/* Any traced packet proves that a Git server answered. Its content can be
 * private, so drop it at once. False means that none is available. */
static bool drain_packets(int fd)
{
    char block[4096];
    if (fd < 0)
        return false;
    ssize_t n = read(fd, block, sizeof block);
    packets_seen = packets_seen || n > 0;
    return n > 0 || (n < 0 && errno == EINTR);
}

/* Git has exited. Classify what is left without following a stray writer. */
static void finish(int fd, struct diagnostic *d, struct output *out)
{
    int blocks = CAP / 1024;
    while (blocks && drain(fd, d, out))
        blocks--;
    d->line[d->len] = 0;
    out->warned = out->warned || !blocks || incomplete(d->line);
}

/* Most that one pass of the loop below adds to the time used. A pass waits at
 * most 100 ms, so a longer gap means Jalonne was stopped or the machine slept.
 * CLOCK_MONOTONIC counts a stop everywhere, and counts sleep on macOS. */
enum { STEP_MS = 200 };

/* Limit both the reply and the time spent waiting for a transport. A consumer
 * receives each read and may refuse it. Only the deadline then limits the
 * total, since out is reused for every read. */
static int collect(pid_t pid, int fd, int errfd, int tracefd, struct output *out,
                   git_consumer consume, void *context)
{
    int64_t last = millis(), used = 0;
    struct diagnostic d = {.len = 0};
    struct pollfd p[] = {{fd, POLLIN, 0}, {errfd, POLLIN, 0}, {tracefd, POLLIN, 0}};
    out->len = 0;
    out->warned = false;
    int eof = 0;
    while (last >= 0 && !cancelled()) {
        int64_t now = millis();
        if (now < 0)
            break;
        used += now - last < STEP_MS ? now - last : STEP_MS;
        last = now;
        if (used >= limit_ms) {
            failure = GIT_TIMEOUT;
            allowance = allowance > 0 ? 0 : allowance;
            break;
        }
        if (eof) {
            if (drain(errfd, &d, out) || drain_packets(tracefd))
                continue;
            int status;
            pid_t r = waitpid(pid, &status, WNOHANG);
            if (r == pid) {
                out->data[out->len] = 0;
                finish(errfd, &d, out);
                drain_packets(tracefd);
                if (!WIFEXITED(status)) {
                    failure = GIT_KILLED;
                    return -1;
                }
                /* child() and shells use these when nothing could be run. */
                int code = WEXITSTATUS(status);
                failure = code == 125 || code == 127 ? GIT_NOT_STARTED : GIT_COMPLETED;
                return code;
            }
            if (r < 0 && errno != EINTR)
                return -1;
            poll(NULL, 0, 1);
            continue;
        }
        /* Bound the race between testing interrupted and entering poll. */
        int remaining = (int)(limit_ms - used);
        int ready = poll(p, 3, remaining < 100 ? remaining : 100);
        if (ready == 0)
            continue;
        if (ready < 0 && errno == EINTR)
            continue;
        if (ready <= 0)
            break;
        /* Stop polling a closed stderr. poll ignores negative descriptors. */
        if (p[1].revents && !drain(errfd, &d, out))
            p[1].fd = -1;
        if (p[2].revents && !drain_packets(tracefd))
            p[2].fd = -1;
        if (!p[0].revents)
            continue;
        size_t room = consume ? CAP : CAP + 1 - out->len;
        ssize_t n = read(fd, out->data + out->len, room);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0)
            break;
        if (out->len + (size_t)n > CAP) {
            failure = GIT_OUTPUT_LIMIT;
            break;
        }
        if (!consume)
            out->len += (size_t)n;
        else if (n && consume(context, out->data, (size_t)n)) {
            failure = GIT_REFUSED;
            break;
        }
        eof = n == 0;
    }
    kill(-pid, SIGKILL);
    kill(pid, SIGKILL);
    while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
    return -1;
}

static int open_pipe(int fd[2])
{
    if (pipe(fd) < 0) {
        failure = GIT_NOT_STARTED;
        return -1;
    }
    /* A closed standard stream can become the write end of the pipe.
     * Keep it clear of the child's stdin and stderr redirections. */
    if (fd[1] <= STDERR_FILENO) {
        int moved = fcntl(fd[1], F_DUPFD, STDERR_FILENO + 1);
        if (moved < 0) {
            close(fd[0]);
            close(fd[1]);
            failure = GIT_NOT_STARTED;
            return -1;
        }
        close(fd[1]);
        fd[1] = moved;
    }
    return 0;
}

/* Let Git trace packets into a pipe read by collect. */
static int trace_pipe(void)
{
    int fd[2];
    if (open_pipe(fd))
        return -1;
    if (fcntl(fd[0], F_SETFL, O_NONBLOCK) < 0) {
        close(fd[0]);
        close(fd[1]);
        return -1;
    }
    packet_fd = fd[1]; /* Never a standard stream. */
    return fd[0];
}

static int run(struct output *out, int dirfd, const char *executable,
               char *const argv[], int remote, git_consumer consume, void *context)
{
    int fd[2], err[2] = {-1, -1};
    if (open_pipe(fd))
        return -1;
    /* A persistent SSH connection can outlive ls-remote and hold its stderr. */
    if (!remote && open_pipe(err)) {
        close(fd[0]);
        close(fd[1]);
        return -1;
    }
    packets_seen = false;
    int tracefd = remote && packets_wanted && !packets_traced() ? trace_pipe() : -1;
    pid_t pid = remote || fcntl(err[0], F_SETFL, O_NONBLOCK) >= 0 ? fork() : -1;
    if (pid == 0 && tracefd >= 0)
        close(tracefd);
    if (pid == 0)
        child(fd, err, dirfd, executable, argv, remote);
    close(fd[1]);
    if (!remote)
        close(err[1]);
    if (packet_fd >= 0)
        close(packet_fd);
    packet_fd = -1;
    if (pid < 0)
        failure = GIT_NOT_STARTED;
    int result = pid < 0 ? -1 : collect(pid, fd[0], err[0], tracefd, out, consume, context);
    close(fd[0]);
    if (tracefd >= 0)
        close(tracefd);
    if (!remote)
        close(err[0]);
    return result;
}

static int git_run_from(struct output *out, int dirfd, char *const args[],
                        git_consumer consume, void *context, bool plain)
{
    if (!allowance) {
        out->len = 0;
        out->warned = false;
        out->data[0] = 0;
        failure = failure == GIT_TIMEOUT ? GIT_TIMEOUT : GIT_FAILED;
        return -1;
    }
    allowance -= allowance > 0;
    failure = GIT_FAILED;
    char *executable = git_executable();
    if (!executable) {
        out->len = 0;
        out->warned = false;
        out->data[0] = 0;
        failure = GIT_NOT_STARTED;
        return 127;
    }
    char *argv[2100] = {
        "git", "--no-optional-locks", "--no-lazy-fetch", "--no-replace-objects",
        "--literal-pathspecs", "-c", "core.fsmonitor=false",
        "-c", "core.hooksPath=/dev/null", "-c", "credential.interactive=false",
        "-c", "submodule.recurse=false", "-c", "gc.auto=0",
        /* Last, so it wins over files and environment, also in Git's children. */
        "-c", "safe.bareRepository=explicit", NULL
    };
    size_t i = plain; /* Keep only the program name. */
    while (!plain && argv[i])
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
    return git_run_from(out, -1, args, NULL, NULL, false);
}

int git_run_at(struct output *out, int dirfd, char *const args[])
{
    return dirfd < 0 ? -1 : git_run_from(out, dirfd, args, NULL, NULL, false);
}

int git_stream(struct output *out, int dirfd, char *const args[],
               git_consumer consume, void *context)
{
    return git_run_from(out, dirfd, args, consume, context, false);
}

int git_version(struct output *out)
{
    return git_run_from(out, -1, (char *const[]){"version", NULL}, NULL, NULL, true);
}

int git_feed(struct output *out, int dirfd, char *const args[], const char *lines,
             size_t len, size_t *sent, git_consumer consume, void *context)
{
    int fd[2];
    *sent = 0;
    if (open_pipe(fd))
        return -1;
    /* Filling the pipe before the fork needs no second writer. The read end is
     * open here, so no SIGPIPE can occur. Such short writes are never split. */
    bool ready = fcntl(fd[1], F_SETFL, O_NONBLOCK) >= 0;
    while (ready && *sent < len) {
        const char *line = lines + *sent, *end = memchr(line, '\n', len - *sent);
        size_t size = end ? (size_t)(end - line) + 1 : 0;
        if (!size || size > _POSIX_PIPE_BUF)
            break;
        ssize_t n = write(fd[1], line, size);
        if (n < 0 && errno == EINTR)
            continue;
        if (n != (ssize_t)size)
            break;
        *sent += size;
    }
    close(fd[1]);
    int result = -1;
    failure = GIT_NOT_STARTED;
    if (*sent) {
        input_fd = fd[0];
        result = git_run_from(out, dirfd, args, consume, context, false);
        input_fd = -1;
    }
    close(fd[0]);
    return result;
}
