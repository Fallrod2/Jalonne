/* Interrupt the real key decoder at known times. stdin supplies ESC [ B ESC O B ESC. */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <time.h>

static int elapsed;
static void notify(int sig);

static int test_clock(clockid_t clock, struct timespec *ts)
{
    assert(clock == CLOCK_MONOTONIC);
    ts->tv_sec = 1;
    ts->tv_nsec = elapsed * 1000000L;
    return 0;
}

static int test_poll(struct pollfd *input, nfds_t count, int wait)
{
    /* Resize once before each arrow byte, then repeatedly after a lone ESC. */
    static const struct { int wait, readable; } events[] = {
        {200, 1}, {60, 0}, {40, 1}, {1000, 0}, {980, 1},
        {200, 1}, {60, 0}, {40, 1}, {60, 0}, {40, 1},
        {200, 1}, {60, 0}, {40, 0}, {20, 0},
    };
    static size_t step;
    assert(count == 1 && step < sizeof events / sizeof *events);
    assert(wait == events[step].wait);
    if (events[step++].readable) {
        input->revents = POLLIN;
        return 1;
    }
    elapsed += 20;
    notify(SIGWINCH);
    errno = EINTR;
    return -1;
}

#define poll test_poll
#define clock_gettime test_clock
#include "../src/terminal.c"

int main(void)
{
    active = 1;
    for (int i = 0; i < 2; i++) {
        assert(terminal_key() == KEY_DOWN);
        assert(terminal_key() == 'w');
    }
    assert(terminal_key() == 27);
    assert(terminal_key() == 'w');
    return 0;
}
