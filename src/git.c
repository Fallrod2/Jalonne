#define _POSIX_C_SOURCE 200809L
#include "git.h"
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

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

static void child(int fd[2], char *const argv[])
{
    if (setpgid(0, 0) < 0)
        _exit(125);
    close(fd[0]);
    int nullfd = open("/dev/null", O_RDWR);
    if (nullfd < 0 || dup2(fd[1], STDOUT_FILENO) < 0 ||
        dup2(nullfd, STDERR_FILENO) < 0 || dup2(nullfd, STDIN_FILENO) < 0)
        _exit(125);
    if (fd[1] > 2)
        close(fd[1]);
    if (nullfd > 2)
        close(nullfd);
    if (setenv("GIT_TERMINAL_PROMPT", "0", 1) ||
        setenv("GIT_ASKPASS", "/bin/false", 1) ||
        setenv("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no", 1) ||
        restrict_protocols() ||
        setenv("LC_ALL", "C", 1))
        _exit(125);
    execvp("git", argv);
    _exit(127);
}

/* Limit both the reply and the time spent waiting for a transport. */
static int collect(pid_t pid, int fd, struct output *out)
{
    int64_t start = millis();
    out->len = 0;
    int eof = 0;
    while (start >= 0) {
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
        int ready = poll(&p, 1, (int)(10000 - (now - start)));
        if (ready < 0 && errno == EINTR)
            continue;
        if (ready <= 0)
            break;
        ssize_t n = read(fd, out->data + out->len, CAP + 1 - out->len);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0 || out->len + (size_t)n > CAP)
            break;
        out->len += (size_t)n;
        eof = n == 0;
    }
    kill(-pid, SIGKILL);
    kill(pid, SIGKILL);
    while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {}
    return -1;
}

int git_run(struct output *out, char *const args[])
{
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
        if (i + 1 >= sizeof argv / sizeof *argv)
            return -1;
        argv[i++] = args[k];
    }
    argv[i] = NULL;
    int fd[2];
    if (pipe(fd) < 0)
        return -1;
    pid_t pid = fork();
    if (pid == 0)
        child(fd, argv);
    close(fd[1]);
    int result = pid < 0 ? -1 : collect(pid, fd[0], out);
    close(fd[0]);
    return result;
}
