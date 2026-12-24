#define _POSIX_C_SOURCE 200809L
#include "terminal.h"

#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/select.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

static struct termios original;
static const int signals[] = {SIGINT, SIGTERM, SIGHUP, SIGQUIT, SIGTSTP, SIGPIPE, SIGWINCH};
static struct sigaction previous[sizeof signals / sizeof *signals];
static size_t installed;
static int active;
static volatile sig_atomic_t stopped, resized;

/* Keep terminal operations out of the signal handler. Ctrl-Z leaves the
 * dashboard instead of suspending a process with echo disabled. */
static void notify(int sig)
{
    if (sig == SIGWINCH)
        resized = 1;
    else
        stopped = 1;
}

static int configure(const struct termios *mode)
{
    int rc;
    do {
        rc = tcsetattr(STDIN_FILENO, TCSANOW, mode);
    } while (rc < 0 && errno == EINTR);
    return rc;
}

void terminal_close(void)
{
    if (active) {
        active = 0;
        configure(&original);
        /* Without an alternate screen the last frame stays. Its bottom row is
         * empty, so the shell prompt must not start on the selection. */
        fputs("\033[?25h\033[999H\033[?1049l", stdout);
        fflush(stdout);
    }
    while (installed) {
        installed--;
        sigaction(signals[installed], &previous[installed], NULL);
    }
}

int terminal_open(void)
{
    static int registered;
    if (active || !isatty(STDOUT_FILENO) || tcgetattr(STDIN_FILENO, &original))
        return -1;
    if (!registered && atexit(terminal_close))
        return -1;
    registered = 1;
    stopped = resized = 0;
    struct sigaction action = {.sa_handler = notify};
    sigemptyset(&action.sa_mask);
    for (; installed < sizeof signals / sizeof *signals; installed++) {
        /* A resize must not fail a blocked write. poll still returns early. */
        action.sa_flags = signals[installed] == SIGWINCH ? SA_RESTART : 0;
        if (sigaction(signals[installed], &action, &previous[installed])) {
            terminal_close();
            return -1;
        }
    }

    struct termios mode = original;
    mode.c_lflag &= ~(ICANON | ECHO | ECHONL | ISIG | IEXTEN);
    mode.c_iflag &= ~(IXON | IXOFF);
    mode.c_cc[VMIN] = 1;
    mode.c_cc[VTIME] = 0;
    if (configure(&mode)) {
        terminal_close();
        return -1;
    }
    active = 1;
    if (fputs("\033[?1049h\033[?25l", stdout) == EOF || fflush(stdout) == EOF || stopped) {
        terminal_close();
        return -1;
    }
    return 0;
}

enum { TIMEOUT = -2, RESIZE = -3 };

/* Wait for input: positive when readable, 0 on timeout, -1 with errno otherwise.
 * On macOS poll answers POLLNVAL for /dev/tty, although select supports it. A
 * descriptor that is really closed fails in select too. */
static int wait_input(int milliseconds)
{
    struct pollfd input = {STDIN_FILENO, POLLIN, 0};
    int ready = poll(&input, 1, milliseconds);
    if (ready > 0 && (input.revents & POLLNVAL)) {
        fd_set set;
        FD_ZERO(&set);
        FD_SET(STDIN_FILENO, &set);
        struct timeval limit = {0, milliseconds * 1000};
        return select(STDIN_FILENO + 1, &set, NULL, NULL, &limit);
    }
    if (ready > 0 && !(input.revents & POLLIN)) {
        errno = EIO;
        return -1;
    }
    return ready;
}

static int next_byte(int escape)
{
    int64_t deadline = 0;
    while (!stopped) {
        if (resized && !escape) {
            resized = 0;
            return RESIZE;
        }
        /* A bounded wait also handles signals delivered just before it. */
        int wait = 200;
        if (escape) {
            /* Keep one deadline per continuation byte across interrupted waits. */
            struct timespec ts;
            if (clock_gettime(CLOCK_MONOTONIC, &ts) < 0)
                return -1;
            int64_t now = (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
            if (!deadline)
                deadline = now + 60;
            if (now >= deadline)
                return TIMEOUT;
            wait = (int)(deadline - now);
        }
        int ready = wait_input(wait);
        if (!ready && escape)
            return stopped ? -1 : TIMEOUT;
        /* A resize must not end an unfinished key sequence. */
        if (!ready || (ready < 0 && errno == EINTR))
            continue;
        if (ready < 0)
            return -1;
        unsigned char c;
        ssize_t n = read(STDIN_FILENO, &c, 1);
        if (n < 0 && errno == EINTR)
            continue;
        return n == 1 ? c : -1;
    }
    return -1;
}

int terminal_key(void)
{
    if (!active || fflush(stdout) == EOF)
        return -1;
    int c = next_byte(0);
    if (c == RESIZE)
        return 'w';
    if (c == 3 || c == 4 || c == 26 || c == 28)
        return -1;
    if (c != 27)
        return c == '\r' ? '\n' : c;

    c = next_byte(1);
    if (c == TIMEOUT)
        return 27;
    if (c != '[' && c != 'O')
        return c < 0 ? -1 : 0;
    c = next_byte(1);
    if (c == 'A')
        return 'k';
    if (c == 'B')
        return 'j';
    return c == -1 ? -1 : 0;
}

int terminal_stopped(void)
{
    return stopped;
}

int terminal_poll(void)
{
    if (!active || stopped)
        return -1;
    int ready = wait_input(0);
    if (ready < 0 && errno != EINTR)
        return -1;
    return ready > 0 ? terminal_key() : 0;
}
