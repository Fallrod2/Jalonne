#define _POSIX_C_SOURCE 200809L
#include "terminal.h"

#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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
/* The terminal wraps a paste in ESC[200~ and ESC[201~. Bytes of the end marker
 * seen so far, or -1 outside a paste. */
static const char paste_end[] = "\033[201~";
static int pasting = -1;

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

static int wait_input(int milliseconds);

/* Discard one byte of a paste and notice the end marker. */
static void skip_pasted(int c)
{
    pasting = c == paste_end[pasting] ? pasting + 1 : c == 27;
    if (!paste_end[pasting])
        pasting = -1;
}

/* Leaving inside a paste must not hand its rest to the shell. Stop at the end
 * marker, after a silence, or after about two seconds of continuous input. */
static void drain_paste(void)
{
    struct timespec start, now;
    if (pasting < 0 || clock_gettime(CLOCK_MONOTONIC, &start))
        return;
    do {
        unsigned char c;
        int ready = wait_input(200);
        if (!ready || (ready < 0 && errno != EINTR))
            return;
        if (ready > 0) {
            ssize_t n = read(STDIN_FILENO, &c, 1);
            if (!n || (n < 0 && errno != EINTR))
                return;
            if (n > 0)
                skip_pasted(c);
        }
    } while (pasting >= 0 && !clock_gettime(CLOCK_MONOTONIC, &now) &&
             now.tv_sec - start.tv_sec < 2);
    if (pasting >= 0)
        tcflush(STDIN_FILENO, TCIFLUSH);
}

void terminal_close(void)
{
    if (active) {
        active = 0;
        drain_paste();
        configure(&original);
        /* Without an alternate screen the last frame stays. Its bottom row is
         * empty, so the shell prompt must not start on the selection. */
        fputs("\033[?2004l\033[?25h\033[999H\033[?1049l", stdout);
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
    pasting = -1;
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
    if (fputs("\033[?1049h\033[?25l\033[?2004h", stdout) == EOF ||
        fflush(stdout) == EOF || stopped) {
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
        struct timeval limit = {milliseconds / 1000, milliseconds % 1000 * 1000};
        return select(STDIN_FILENO + 1, &set, NULL, NULL, &limit);
    }
    if (ready > 0 && !(input.revents & POLLIN)) {
        errno = EIO;
        return -1;
    }
    return ready;
}

/* Wait for one byte. A positive limit bounds the wait and defers a resize. */
static int next_byte(int limit)
{
    int64_t deadline = 0;
    while (!stopped) {
        if (resized && !limit) {
            resized = 0;
            return RESIZE;
        }
        /* A bounded wait also handles signals delivered just before it. */
        int wait = 200;
        if (limit) {
            /* Keep one deadline per byte across interrupted waits. */
            struct timespec ts;
            if (clock_gettime(CLOCK_MONOTONIC, &ts) < 0)
                return -1;
            int64_t now = (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
            if (!deadline)
                deadline = now + limit;
            if (now >= deadline)
                return TIMEOUT;
            wait = (int)(deadline - now);
        }
        int ready = wait_input(wait);
        if (!ready && limit)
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

static int leaves(int c)
{
    return c == 3 || c == 4 || c == 26 || c == 28;
}

/* Read the rest of a sequence after ESC. Consume it whole, so that its last
 * bytes are never read as keys. Several Escapes in a row count as one. */
static int escape_key(void)
{
    for (int pauses = 0;;) {
        int c = next_byte(60);
        if (c == TIMEOUT)
            return 27;
        /* A held key repeats before the wait ends. Do not wait for its release. */
        if (c == 27 && !wait_input(0) && ++pauses == 4)
            return 27;
        if (c != '[' && c != 'O' && c != 27)
            return c < 0 || leaves(c) ? -1 : 0;
        /* No key starts with ESC[ alone, but a slow connection can split a
         * paste marker there. */
        bool csi = c == '[';
        char text[8];
        size_t n = 0;
        while (c != 27) {
            c = next_byte(csi ? 1000 : 60);
            if (c < 0 || leaves(c))
                return c == TIMEOUT ? 0 : -1;
            if (n < sizeof text)
                text[n++] = (char)c;
            if (!csi || c < 0x20 || c >= 0x40)
                break;
        }
        /* An Escape inside a sequence starts another one, maybe a paste. */
        if (c == 27)
            continue;
        if (n == 1)
            return c == 'A' ? KEY_UP : c == 'B' ? KEY_DOWN : 0;
        if (csi && n == 4 && !memcmp(text, "200~", 4))
            pasting = 0;
        return 0;
    }
}

/* Without wait, return 0 as soon as no input is ready inside a paste. */
static int read_key(bool wait)
{
    if (!active || fflush(stdout) == EOF)
        return -1;
    for (;;) {
        if (!wait && pasting >= 0) {
            int ready = wait_input(0);
            if (!ready || (ready < 0 && errno == EINTR))
                return stopped ? -1 : 0;
        }
        int c = next_byte(0);
        if (c == RESIZE)
            return 'w';
        if (c < 0)
            return -1;
        if (pasting >= 0) {
            /* A paste without an end marker must not lock the view. More input
             * right behind a control byte shows that it was pasted. */
            if (leaves(c) && !wait_input(60))
                return -1;
            skip_pasted(c);
            if (pasting < 0 && !wait)
                return 0;
            continue;
        }
        if (leaves(c))
            return -1;
        if (c != 27)
            return c == '\r' ? '\n' : c;
        c = escape_key();
        if (pasting < 0)
            return c;
    }
}

int terminal_key(void)
{
    return read_key(true);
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
    return ready > 0 ? read_key(false) : 0;
}
