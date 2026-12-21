#include "doctor.h"
#include "git.h"
#include "report.h"
#include "store.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static bool supported(const char *version)
{
    const char prefix[] = "git version ";
    if (strncmp(version, prefix, sizeof prefix - 1))
        return false;
    const char *p = version + sizeof prefix - 1;
    char *end;
    errno = 0;
    unsigned long major = strtoul(p, &end, 10);
    if (errno || *p < '0' || *p > '9' || *end != '.')
        return false;
    p = end + 1;
    unsigned long minor = strtoul(p, &end, 10);
    return !errno && *p >= '0' && *p <= '9' && *end == '.' &&
           (major > 2 || (major == 2 && minor >= 45));
}

static void state_checks(struct report *r)
{
    int fd = state_directory(NULL);
    if (fd < 0) {
        if (errno == ENOENT)
            check(r, "state", SKIPPED, "not initialized, normal before first save");
        else
            check(r, "state", FAIL, "verify state directory owner, 0700 mode and no symlinks");
        check(r, "history", SKIPPED, "no readable state directory");
        return;
    }
    if (close(fd))
        check(r, "state", UNKNOWN, "cannot close state directory");
    else
        check(r, "state", PASS, "private directory");
    struct history *h = malloc(sizeof *h);
    if (!h)
        check(r, "history", UNKNOWN, "insufficient memory");
    else if (history_load(h))
        check(r, "history", FAIL, "back up session data and check format, owner and 0600 mode");
    else if (h->count)
        check(r, "history", PASS, "saved sessions readable");
    else
        check(r, "history", SKIPPED, "no saved sessions");
    free(h);
}

static void worktree_checks(struct report *r, struct output *o)
{
    int rc = GIT(o, "rev-parse", "--is-inside-work-tree");
    if (rc || strcmp(o->data, "true\n")) {
        bool absent = rc == 128 || (!rc && !strcmp(o->data, "false\n"));
        check(r, "worktree", absent ? SKIPPED : UNKNOWN,
              "no accessible worktree, retry in a trusted clone");
        return;
    }
    check(r, "worktree", PASS, "inside a Git worktree");
    rc = GIT(o, "config", "--name-only", "--get-regexp", "^filter\\..*\\.(clean|process)$");
    if (rc == 0)
        check(r, "filters", WARNING, "clean/process filters prevent passive status checks");
    else if (rc == 1)
        check(r, "filters", PASS, "no external clean or process filters configured");
    else
        check(r, "filters", UNKNOWN, "cannot inspect filter configuration");

    if (GIT(o, "remote"))
        check(r, "remotes", UNKNOWN, "cannot list remotes");
    else if (!o->len)
        check(r, "remotes", WARNING, "no remote configured for receipt");
    else if (memchr(o->data, '\n', o->len - 1))
        check(r, "remotes", WARNING, "multiple remotes, select one with j receipt --remote NAME");
    else
        check(r, "remotes", PASS, "one configured remote, connectivity untested");

    rc = GIT(o, "rev-parse", "--symbolic-full-name", "@{upstream}");
    if (rc == 128 || (!rc && strncmp(o->data, "refs/remotes/", 13)))
        check(r, "upstream", WARNING, "no usable cached upstream, specify a remote and ref");
    else if (rc)
        check(r, "upstream", UNKNOWN, "cannot inspect local tracking configuration");
    else
        check(r, "upstream", PASS, "cached tracking ref present, possibly stale");
}

int doctor(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j doctor [--json]\nCheck Git, private session storage and optional local tracking.\n"
             "Exit 0 healthy, 1 review needed, 2 incomplete, 64 invalid usage.");
        return 0;
    }
    if (argc != 1 && (argc != 2 || strcmp(argv[1], "--json"))) {
        fputs("Usage: j doctor [--json]\n", stderr);
        return 64;
    }
    struct report r = {.json = argc == 2};
    if (r.json)
        begin(&r);
    else
        puts("Jalonne | Offline diagnostics");
    struct output *o = malloc(sizeof *o);
    if (!o)
        check(&r, "git", UNKNOWN, "insufficient memory");
    else {
        /* Use the same flags as real checks, including --no-lazy-fetch. */
        int rc = GIT(o, "version");
        if (rc < 0 || rc == 125)
            check(&r, "git", UNKNOWN, "Git process unavailable or timed out");
        else if (rc || !supported(o->data))
            check(&r, "git", FAIL, "install Git 2.45 or newer on PATH");
        else {
            check(&r, "git", PASS, "Git 2.45+ with required flags");
            worktree_checks(&r, o);
        }
    }
    free(o);
    state_checks(&r);
    if (r.json)
        printf("],\"exit_code\":%d}\n", r.code);
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r.code;
}
