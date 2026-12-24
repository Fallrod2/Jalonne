#define _XOPEN_SOURCE 700
#include "doctor.h"
#include "alternates.h"
#include "git.h"
#include "receipt.h"
#include "report.h"
#include "snapshot.h"
#include "store.h"
#include <dirent.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static bool complete_line(const struct output *o, size_t *length)
{
    if (o->len < 2 || o->data[o->len - 1] != '\n' ||
        memchr(o->data, '\0', o->len) || memchr(o->data, '\n', o->len - 1))
        return false;
    *length = o->len - 1;
    return true;
}

static bool number(const char **cursor, const char *end, unsigned long *value)
{
    const char *p = *cursor;
    if (p == end || *p < '0' || *p > '9')
        return false;
    unsigned long result = 0;
    do {
        unsigned digit = (unsigned)(*p - '0');
        if (result > (ULONG_MAX - digit) / 10)
            return false;
        result = result * 10 + digit;
        p++;
    } while (p != end && *p >= '0' && *p <= '9');
    *cursor = p;
    *value = result;
    return true;
}

enum version_state { VERSION_MALFORMED, VERSION_OLD, VERSION_SUPPORTED };

static enum version_state version(const struct output *o)
{
    static const char prefix[] = "git version ";
    size_t length;
    if (!complete_line(o, &length) || length < sizeof prefix - 1 ||
        memcmp(o->data, prefix, sizeof prefix - 1))
        return VERSION_MALFORMED;
    const char *p = o->data + sizeof prefix - 1;
    const char *end = o->data + length;
    unsigned long major, minor, patch;
    if (!number(&p, end, &major) || p == end || *p++ != '.' ||
        !number(&p, end, &minor) || p == end || *p++ != '.' ||
        !number(&p, end, &patch))
        return VERSION_MALFORMED;
    (void)patch;
    while (p != end) {
        unsigned char c = (unsigned char)*p++;
        if (c < 0x20 || c > 0x7e)
            return VERSION_MALFORMED;
    }
    return major > 2 || (major == 2 && minor >= 45) ?
           VERSION_SUPPORTED : VERSION_OLD;
}

static bool complete_lines(const struct output *o, size_t *count)
{
    *count = 0;
    if (!o->len)
        return true;
    if (o->data[o->len - 1] != '\n' || memchr(o->data, '\0', o->len))
        return false;
    size_t start = 0;
    for (size_t i = 0; i < o->len; i++) {
        if (o->data[i] != '\n')
            continue;
        if (i == start)
            return false;
        (*count)++;
        start = i + 1;
    }
    return start == o->len;
}

/* Call only after a failed probe. Unexpected errors stay UNKNOWN. */
static void state_unwritable(struct report *r)
{
    if (errno == EACCES || errno == EPERM || errno == EROFS || errno == ENOTDIR ||
        errno == EINVAL)
        check(r, "state", FAIL, "cannot save here, check state path and parent write permission");
    else
        check(r, "state", UNKNOWN, "cannot inspect state location");
}

static bool absolute_variable(const char *name)
{
    const char *value = getenv(name);
    return value && value[0] == '/';
}

/* 1 if pause would refuse the state path for lying in the current worktree, 0
 * if not, or -1 if Git or the filesystem cannot tell. */
static int state_in_worktree(struct output *o)
{
    size_t length;
    if (GIT(o, "rev-parse", "--show-toplevel") || !complete_line(o, &length) ||
        o->data[0] != '/')
        return -1;
    o->data[length] = '\0';
    return state_inside(o->data);
}

static void state_checks(struct report *r, int inside)
{
    static const char conflict[] =
        "inside this worktree, set XDG_STATE_HOME to a directory outside it";
    static const char unknown[] = "cannot compare state location with this worktree";
    int fd = state_directory(NULL);
    if (fd < 0) {
        if (errno == ENOENT) {
            if (inside == 1)
                check(r, "state", FAIL, conflict);
            else if (state_writable())
                state_unwritable(r);
            else if (inside)
                check(r, "state", UNKNOWN, unknown);
            else
                check(r, "state", SKIPPED, "not initialized, normal before first save");
        } else if (!absolute_variable("XDG_STATE_HOME") && !absolute_variable("HOME"))
            check(r, "state", FAIL, "set HOME or XDG_STATE_HOME to an absolute path");
        else
            check(r, "state", FAIL, "verify owner, 0700 mode and path symlinks, or set XDG_STATE_HOME to a physical path");
        check(r, "history", SKIPPED, "no readable state directory");
        return;
    }
    bool writable = !state_writable();
    int write_error = errno;
    bool lock = !state_lock_usable(fd);
    int lock_error = errno;
    if (close(fd))
        check(r, "state", UNKNOWN, "cannot close state directory");
    else if (inside == 1)
        check(r, "state", FAIL, conflict);
    else if (!writable) {
        errno = write_error;
        state_unwritable(r);
    } else if (!lock && lock_error == EACCES)
        check(r, "state", FAIL, "check .lock is a regular file you own, mode 0600, one link");
    else if (!lock)
        check(r, "state", UNKNOWN, "cannot inspect state lock");
    else if (inside)
        check(r, "state", UNKNOWN, unknown);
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

/* Return 1 when HEAD names a branch without a ref, 0 when it does not and -1
 * when that is unknown. A damaged ref or a missing commit is not unborn. */
static int unborn(struct output *o)
{
    char ref[4096];
    size_t length;
    int rc = GIT(o, "symbolic-ref", "--quiet", "HEAD");
    if (rc)
        return rc == 1 || rc == 128 ? 0 : -1;
    if (!complete_line(o, &length) || length >= sizeof ref)
        return -1;
    memcpy(ref, o->data, length);
    ref[length] = '\0';
    rc = GIT(o, "show-ref", "--exists", ref);
    return rc == 2 ? 1 : rc == 0 || rc == 1 ? 0 : -1;
}

/* A partial clone can lack HEAD trees until Git fetches them, which passive
 * checks never do. Its index and HEAD commit are still expected locally. */
static bool trees_not_fetched(struct output *o)
{
    return !GIT(o, "config", "--name-only", "--get-regexp",
                "^(extensions\\.partialclone|remote\\..*\\.promisor)$") &&
           !GIT(o, "cat-file", "-e", "HEAD^{commit}") &&
           !GIT(o, KEEP_SPARSE_INDEX, "ls-files", "--sparse", "--", ".git");
}

/* Compare the index with the HEAD tree, as Git status does, without reading
 * any worktree file. Differences are normal: only the ability to read counts.
 * Avoid --quiet, which stops at the first difference and can miss damage. */
static void metadata_check(struct report *r, struct output *o)
{
    int rc = GIT(o, KEEP_SPARSE_INDEX, "diff-index", "--cached", "--no-patch", "HEAD", "--");
    if (rc == 128) {
        int state = unborn(o);
        if (state < 0)
            rc = -1;
        else if (state) /* No tree yet. Read the index, listing no entry. */
            rc = GIT(o, KEEP_SPARSE_INDEX, "ls-files", "--sparse", "--", ".git");
        else if (trees_not_fetched(o)) {
            check(r, "metadata", UNKNOWN, "partial clone lacks HEAD trees, not fetched by doctor");
            return;
        }
    }
    if (rc == 0)
        check(r, "metadata", PASS, "Git can open the index and HEAD, contents not verified");
    else if (rc == 128)
        check(r, "metadata", FAIL, "Git cannot read the index or HEAD tree, see git status");
    else
        check(r, "metadata", UNKNOWN, "index and HEAD tree inspection incomplete");
}

/* Count the remotes in the output of git remote -v, and those with a fetch
 * URL. Git also lists a remote known only by another key, such as a global
 * prune setting. A name restricts both counts to that remote. */
static bool usable_remotes(const struct output *o, const char *name,
                           size_t *listed, size_t *usable)
{
    static const char push[] = " (push)";
    size_t lines;
    *listed = *usable = 0;
    if (!complete_lines(o, &lines))
        return false;
    for (const char *line = o->data; lines; lines--) {
        const char *end = strchr(line, '\n');
        const char *url = memchr(line, '\t', (size_t)(end - line));
        if (!url)
            return false;
        url++;
        size_t name_length = (size_t)(url - line) - 1;
        bool match = !name || (strlen(name) == name_length &&
                               !memcmp(line, name, name_length));
        size_t length = (size_t)(end - url);
        bool fetch = length < sizeof push - 1 ||
                     memcmp(end - (sizeof push - 1), push, sizeof push - 1);
        /* An empty URL leaves nothing or only Git's " (fetch)" suffix. */
        if (fetch && match) {
            (*listed)++;
            *usable += length && *url != ' ';
        }
        line = end + 1;
    }
    return true;
}

/* Tell whether receipt without options follows the current upstream to a
 * remote with a URL. A different push remote needs an explicit choice. */
static bool upstream_selects(struct output *o)
{
    char remote[RECEIPT_REMOTE];
    size_t length, listed, usable;
    return !GIT(o, "rev-parse", "--symbolic-full-name", "@{upstream}") &&
           complete_line(o, &length) && !strncmp(o->data, "refs/remotes/", 13) &&
           receipt_remote(o, remote) && !GIT(o, "remote", "-v") &&
           usable_remotes(o, remote, &listed, &usable) && usable;
}

/* Length of the closest GIT_CEILING_DIRECTORIES entry above cwd, plus one, or
 * zero without one. As in Git, entries are resolved until an empty one, cwd
 * itself is no ceiling, and relative or unresolvable entries are ignored. */
static size_t discovery_ceiling(const char *cwd)
{
    size_t closest = 0, n;
    bool literal = false;
    for (const char *entry = getenv("GIT_CEILING_DIRECTORIES"); entry;
         entry = entry[n] ? entry + n + 1 : NULL) {
        n = strcspn(entry, ":");
        if (!n)
            literal = true;
        if (*entry != '/')
            continue;
        char *copy = strndup(entry, n);
        char *resolved = copy && !literal ? realpath(copy, NULL) : NULL;
        const char *ceiling = literal ? copy : resolved;
        if (ceiling) {
            size_t length = strlen(ceiling);
            if (ceiling[length - 1] == '/')
                length--;
            if (!strncmp(cwd, ceiling, length) && cwd[length] == '/' &&
                cwd[length + 1] && length + 1 > closest)
                closest = length + 1;
        }
        free(resolved);
        free(copy);
    }
    return closest;
}

static bool empty_directory(const char *path)
{
    DIR *dir = opendir(path);
    if (!dir)
        return false;
    struct dirent *entry;
    do {
        errno = 0;
        entry = readdir(dir);
    } while (entry && (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")));
    bool empty = !entry && !errno;
    return !closedir(dir) && empty;
}

/* Git exits 128 both outside a repository and when it refuses or cannot read
 * one. Look for .git where Git would, up to a ceiling or filesystem boundary.
 * Return false only when every candidate is known to be absent or an empty
 * directory, which Git also passes over. */
static bool repository_marker(void)
{
    static const char marker[] = "/.git";
    char path[4096 + sizeof marker];
    struct stat st;
    if (!getcwd(path, 4096) || path[0] != '/' || stat(path, &st))
        return true;
    dev_t device = st.st_dev;
    /* Any value lifts the boundary: at worst this inspects more parents. */
    bool across = getenv("GIT_DISCOVERY_ACROSS_FILESYSTEM") != NULL;
    size_t ceiling = discovery_ceiling(path);
    size_t length = path[1] ? strlen(path) : 0;
    for (;;) {
        memcpy(path + length, marker, sizeof marker);
        if (lstat(path, &st) ? errno != ENOENT :
            !S_ISDIR(st.st_mode) || !empty_directory(path))
            return true;
        if (!length)
            return false;
        while (path[--length] != '/') {}
        if (length < ceiling)
            return false;
        path[length ? length : 1] = '\0';
        if (stat(path, &st))
            return true;
        if (!across && st.st_dev != device)
            return false;
    }
}

static bool same_file(const struct stat *a, const struct stat *b)
{
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino;
}

/* Git passes over a .git entry it cannot use and selects a repository above
 * it. Return 1 if there is one between the current directory and the selected
 * repository, 0 if not and -1 when that is unknown. Git stops with an error at
 * an invalid .git file, so a regular file here is the one it selected. An empty
 * directory is no repository. */
static int unusable_marker(struct output *o)
{
    static const char marker[] = "/.git";
    char path[4096 + sizeof marker];
    struct stat selected, st;
    size_t length;
    /* An explicit choice, not a search. */
    if (getenv("GIT_DIR"))
        return 0;
    if (GIT(o, "rev-parse", "--absolute-git-dir") || !complete_line(o, &length))
        return -1;
    o->data[length] = '\0';
    if (stat(o->data, &selected) || !getcwd(path, 4096) || path[0] != '/')
        return -1;
    length = path[1] ? strlen(path) : 0;
    for (;;) {
        /* The current directory can be inside the selected Git directory. */
        if (stat(path, &st))
            return -1;
        if (same_file(&st, &selected))
            return 0;
        memcpy(path + length, marker, sizeof marker);
        if (lstat(path, &st)) {
            if (errno != ENOENT)
                return -1;
        } else if (stat(path, &st))
            return 1; /* dangling or looping link */
        else if (S_ISREG(st.st_mode) || same_file(&st, &selected))
            return 0;
        else if (!S_ISDIR(st.st_mode) || !empty_directory(path))
            return 1;
        if (!length)
            return -1; /* never met the selected repository */
        while (path[--length] != '/') {}
        path[length ? length : 1] = '\0';
    }
}

/* Return whether Git confirmed that the current directory is in a worktree of
 * the nearest repository. */
static bool worktree_checks(struct report *r, struct output *o)
{
    int rc = GIT(o, "rev-parse", "--is-inside-work-tree");
    size_t length;
    bool line = !rc && complete_line(o, &length);
    bool inside = line && length == sizeof "true" - 1 &&
                  !memcmp(o->data, "true", length);
    if (rc == 128 && repository_marker()) {
        check(r, "worktree", UNKNOWN,
              "possible repository Git cannot open, check its ownership and metadata");
        return false;
    }
    if (!inside) {
        bool absent = rc == 128 || (line && length == sizeof "false" - 1 &&
                                    !memcmp(o->data, "false", length));
        check(r, "worktree", absent ? SKIPPED : UNKNOWN,
              "no accessible worktree, retry in a trusted clone");
        return false;
    }
    /* Later checks would describe the wrong project. */
    int unusable = unusable_marker(o);
    if (unusable) {
        check(r, "worktree", unusable > 0 ? FAIL : UNKNOWN, unusable > 0 ?
              "nearest .git is unusable, Git selects a repository above it" :
              "cannot confirm which repository Git selects");
        return false;
    }
    check(r, "worktree", PASS, "inside a Git worktree");
    metadata_check(r, o);
    rc = GIT(o, "config", "--name-only", "--get-regexp", "^filter\\..*\\.(clean|process)$");
    if (rc == 0)
        check(r, "filters", WARNING, "clean/process filters prevent passive status checks");
    else if (rc == 1)
        check(r, "filters", PASS, "no external clean or process filters configured");
    else
        check(r, "filters", UNKNOWN, "cannot inspect filter configuration");

    /* A row appears only when history is not known to be complete. */
    rc = GIT(o, "rev-parse", "--is-shallow-repository");
    line = !rc && complete_line(o, &length);
    if (line && length == 4 && !memcmp(o->data, "true", length))
        check(r, "clone", WARNING, "shallow clone, ahead or behind counts unavailable");
    else if (!line || length != 5 || memcmp(o->data, "false", length))
        check(r, "clone", UNKNOWN, "cannot tell whether history is complete");

    rc = GIT(o, "remote", "-v");
    size_t remotes, usable;
    if (rc)
        check(r, "remotes", UNKNOWN, "cannot list remotes");
    else if (!usable_remotes(o, NULL, &remotes, &usable))
        check(r, "remotes", UNKNOWN, "cannot list remotes");
    else if (!usable)
        check(r, "remotes", WARNING, "no remote with a URL configured for receipt");
    else if (remotes == 1)
        check(r, "remotes", PASS, "one configured remote, connectivity untested");
    else if (upstream_selects(o))
        check(r, "remotes", PASS, "upstream selects one of several, connectivity untested");
    else
        check(r, "remotes", WARNING,
              "several remotes, use j receipt --remote NAME with --branch BRANCH or --tag TAG");

    rc = GIT(o, "rev-parse", "--symbolic-full-name", "@{upstream}");
    line = !rc && complete_line(o, &length);
    bool empty_remote = line && length == sizeof "refs/remotes/" - 1 &&
                        !memcmp(o->data, "refs/remotes/", length);
    if (rc == 128 || (line && !empty_remote &&
                      strncmp(o->data, "refs/remotes/", 13)))
        check(r, "upstream", WARNING, "no usable cached upstream, specify a remote and ref");
    else if (rc || !line || empty_remote)
        check(r, "upstream", UNKNOWN, "cannot inspect local tracking configuration");
    else
        check(r, "upstream", PASS, "cached tracking ref present, possibly stale");
    if (!alternates_available(o, -1))
        check(r, "objects", UNKNOWN, ALTERNATES_UNAVAILABLE);
    return true;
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
    int inside = 0;
    if (!o)
        check(&r, "git", UNKNOWN, "insufficient memory");
    else {
        /* Use the same flags as real checks, including --no-lazy-fetch. */
        int rc = GIT(o, "version");
        if (rc < 0 || rc == 125)
            check(&r, "git", UNKNOWN, "Git process unavailable or timed out");
        else if (rc)
            check(&r, "git", FAIL, "install Git 2.45 or newer on PATH");
        else {
            enum version_state state = version(o);
            if (state == VERSION_MALFORMED)
                check(&r, "git", UNKNOWN, "Git process returned malformed output");
            else if (state == VERSION_OLD)
                check(&r, "git", FAIL, "install Git 2.45 or newer on PATH");
            else {
                check(&r, "git", PASS, "Git 2.45+ with required flags");
                if (worktree_checks(&r, o))
                    inside = state_in_worktree(o);
            }
        }
    }
    free(o);
    /* Omitted when clean. Never print the names' values. */
    if (!saved_git_allowed())
        check(&r, "environment", WARNING,
              "unset GIT_DIR-style or GIT_CONFIG_* overrides, saved projects refuse them");
    state_checks(&r, inside);
    if (r.json)
        printf("],\"exit_code\":%d}\n", r.code);
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r.code;
}
