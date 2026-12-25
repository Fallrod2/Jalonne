#include "doctor.h"
#include "codes.h"
#include "alternates.h"
#include "git.h"
#include "receipt.h"
#include "report.h"
#include "snapshot.h"
#include "store.h"
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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

static enum version_state version(const struct output *o, unsigned long found[3])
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
    found[0] = major;
    found[1] = minor;
    found[2] = patch;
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
    /* Used only after state_in_worktree failed, and no Git runs in between. */
    const char *unknown = git_problem("cannot compare state location with this worktree");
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
        check(r, "state", FAIL, "check .lock is a regular file you own, mode 0600, one link. "
              "It is in " STATE_PLACE);
    else if (!lock && lock_error == ENOLCK)
        check(r, "state", FAIL, "filesystem without file locks, set XDG_STATE_HOME to a local disk");
    else if (!lock)
        check(r, "state", UNKNOWN, "cannot inspect state lock");
    else if (inside)
        check(r, "state", UNKNOWN, unknown);
    else
        check(r, "state", PASS, "private directory");
    struct history *h = malloc(sizeof *h);
    if (!h)
        check(r, "history", UNKNOWN, "insufficient memory");
    else if (history_load(h)) {
        const char *code = state_failure_code();
        check(r, "history", FAIL, !strcmp(code, CODE_HISTORY_DAMAGED) ?
              "damaged or incompatible. Back up sessions.v1 in " STATE_PLACE
              ". Then use j forget --all to start over" :
              !strcmp(code, CODE_STATE_UNSAFE) ?
              "check sessions.v1 is a regular file you own, mode 0600, one link. "
              "It is in " STATE_PLACE :
              "cannot read sessions.v1 in " STATE_PLACE);
    } else if (h->count)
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
 * Avoid --quiet, which stops at the first difference and can miss damage, and
 * diff-index, which expands a sparse index and writes trees with Git 2.45. */
static void metadata_check(struct report *r, struct output *o)
{
    int rc = GIT(o, KEEP_SPARSE_INDEX, "diff", "--cached", "--no-patch", "--no-renames",
                 "HEAD", "--");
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
    /* Git skips a damaged commit-graph or multi-pack-index and still exits 0.
     * The other checks treat such a reply as incomplete. */
    if (rc == 0 && o->warned)
        check(r, "metadata", UNKNOWN, "Git printed an error but could continue, see git status");
    else if (rc == 0)
        check(r, "metadata", PASS, "Git can open the index and HEAD, contents not verified");
    else if (rc == 128)
        check(r, "metadata", FAIL, "Git cannot read the index or HEAD tree, see git status");
    else
        check(r, "metadata", UNKNOWN, git_problem("index and HEAD tree inspection incomplete"));
}

/* Count the remotes in the output of git remote -v, and those with a fetch
 * URL. Git also lists a remote known only by another key, such as a global
 * prune setting. A name restricts both counts to that remote. last receives the
 * name of the last remote with a URL, or an empty one if it is too long. */
static bool usable_remotes(const struct output *o, const char *name,
                           size_t *listed, size_t *usable, char last[RECEIPT_REMOTE])
{
    static const char push[] = " (push)";
    size_t lines;
    *listed = *usable = 0;
    *last = 0;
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
            if (length && *url != ' ') {
                (*usable)++;
                snprintf(last, RECEIPT_REMOTE, "%.*s",
                         name_length < RECEIPT_REMOTE ? (int)name_length : 0, line);
            }
        }
        line = end + 1;
    }
    return true;
}

/* Tell whether receipt without options follows the current upstream to a
 * remote with a URL, and name it. A different push remote needs an explicit choice. */
static bool upstream_selects(struct output *o, char remote[RECEIPT_REMOTE])
{
    char last[RECEIPT_REMOTE];
    size_t length, listed, usable;
    return !GIT(o, "rev-parse", "--symbolic-full-name", "@{upstream}") &&
           complete_line(o, &length) && !strncmp(o->data, "refs/remotes/", 13) &&
           receipt_remote(o, remote) && !GIT(o, "remote", "-v") &&
           usable_remotes(o, remote, &listed, &usable, last) && usable;
}

/* What Git said about @{upstream}. The remotes and upstream rows go by one answer. */
struct upstream_reply {
    int rc;
    bool line, cached, empty_remote; /* cached: a ref below refs/remotes/. */
};

static struct upstream_reply read_upstream(struct output *o)
{
    static const char prefix[] = "refs/remotes/";
    struct upstream_reply reply = {0};
    size_t length;
    reply.rc = GIT(o, "rev-parse", "--symbolic-full-name", "@{upstream}");
    reply.line = !reply.rc && complete_line(o, &length);
    reply.cached = reply.line && !strncmp(o->data, prefix, sizeof prefix - 1);
    reply.empty_remote = reply.cached && length == sizeof prefix - 1;
    return reply;
}

/* Exit 128 means that there is none. */
static bool upstream_answered(const struct upstream_reply *reply)
{
    return reply->line || reply->rc == 128;
}

static bool whole_lines(const struct output *o)
{
    return o->len && o->data[o->len - 1] == '\n' && !memchr(o->data, 0, o->len);
}

/* The last question of receipt: one address, the same for fetch and push. Report
 * PASS with this detail, or the problem. Never print an address. */
static void remote_addresses(struct report *r, struct output *o, char *remote,
                             const char *detail)
{
    char url[RECEIPT_REMOTE]; /* Receipt refuses a longer one with the same words. */
    int rc = GIT(o, "remote", "get-url", "--all", "--", remote);
    if (rc == 2) { /* Git lists a remote of the global configuration, but refuses it here. */
        check(r, "remotes", WARNING,
              "receipt needs a remote configured in this repository, not only globally");
        return;
    }
    bool read = !rc && whole_lines(o);
    bool same = read && o->len < sizeof url && strchr(o->data, '\n') == o->data + o->len - 1;
    if (same) {
        memcpy(url, o->data, o->len + 1);
        rc = GIT(o, "remote", "get-url", "--push", "--all", "--", remote);
        read = !rc && whole_lines(o);
        same = read && !strcmp(url, o->data);
    }
    if (!read)
        check(r, "remotes", UNKNOWN, git_problem("cannot read the addresses of the remote"));
    else if (!same) {
        r->hint = "add the push address as a second remote and pass it with --remote";
        check(r, "remotes", WARNING, "multiple or different fetch and push URLs");
    } else
        check(r, "remotes", PASS, detail);
}

/* Whether the settings of the current branch name another remote than this one, which
 * is the only one with a URL, or -1. A path or an address there is no remote name. */
static int follows_another(struct output *o, const char *remote)
{
    char key[RECEIPT_REMOTE + 32];
    size_t length;
    int rc = GIT(o, "symbolic-ref", "--quiet", "HEAD");
    if (rc) /* A detached HEAD, or one that the metadata check already reports. */
        return git_last_failure() == GIT_COMPLETED ? 0 : -1;
    if (!complete_line(o, &length))
        return -1;
    o->data[length] = 0;
    if (strncmp(o->data, "refs/heads/", 11) || length >= RECEIPT_REMOTE)
        return -1;
    snprintf(key, sizeof key, "branch.%s.remote", o->data + 11);
    rc = GIT(o, "config", "--get", key);
    if (rc || !complete_line(o, &length))
        return rc == 1 ? 0 : -1;
    o->data[length] = 0;
    return strcmp(o->data, ".") && !strpbrk(o->data, "/:") &&
           strcmp(o->data, remote);
}

/* One remote with a URL. Receipt can still refuse to choose it, or follow the
 * upstream to another that Git lists or that only a branch names. */
static void single_remote(struct report *r, struct output *o, char *remote, bool others,
                          struct upstream_reply *upstream)
{
    int chosen = receipt_chooses(o, remote, &others);
    if (chosen < 0) {
        check(r, "remotes", UNKNOWN, git_problem("cannot read which target plain receipt uses"));
        return;
    }
    if (!chosen || others) {
        char selected[RECEIPT_REMOTE];
        *upstream = read_upstream(o);
        /* Without a cached upstream, the upstream check has the other advice. */
        int another = upstream->rc == 128 ? follows_another(o, remote) : 0;
        if (another < 0 || !upstream_answered(upstream)) {
            check(r, "remotes", UNKNOWN, git_problem("cannot inspect local tracking configuration"));
            return;
        }
        bool cached = upstream->cached;
        if (cached && !chosen) {
            check(r, "remotes", WARNING, "plain receipt cannot choose a target, "
                  "use j receipt --remote NAME with --branch BRANCH or --tag TAG");
            return;
        }
        if (cached && !receipt_remote(o, selected)) {
            check(r, "remotes", UNKNOWN,
                  git_problem("cannot read which target plain receipt uses"));
            return;
        }
        if (another || (cached && strcmp(selected, remote))) {
            check(r, "remotes", WARNING, "the upstream remote has no URL, "
                  "use j receipt --remote NAME with --branch BRANCH or --tag TAG");
            return;
        }
    }
    remote_addresses(r, o, remote, "one configured remote, connectivity untested");
}

static void outside_worktree(struct report *r, struct output *o)
{
    static const char expected[] = "no accessible worktree, retry in a trusted clone";
    switch (classify_no_worktree(o)) {
    case NO_WORKTREE_EXPECTED:
        check(r, "worktree", SKIPPED, expected);
        break;
    case HIDDEN_BY_WORKTREE:
        check(r, "worktree", UNKNOWN,
              "core.worktree names another directory, see git config --show-origin core.worktree");
        break;
    case HIDDEN_BY_BARE:
        check(r, "worktree", UNKNOWN,
              "core.bare is true but an index exists, see git config --show-origin core.bare");
        break;
    case BARE_INDEX_UNKNOWN:
        check(r, "worktree", UNKNOWN, "cannot tell whether this bare repository has an index");
        break;
    case NO_WORKTREE_UNKNOWN:
        check(r, "worktree", UNKNOWN, git_problem("cannot tell why there is no worktree here"));
        break;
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
    if (rc == 128 && repository_possible()) {
        check(r, "worktree", UNKNOWN,
              folder_gone() ? GONE_HINT : bare_layout_here() ? BARE_HINT :
              "Git cannot open repo, see git status if trusted");
        return false;
    }
    bool outside = line && length == sizeof "false" - 1 && !memcmp(o->data, "false", length);
    if (!inside && !outside) {
        check(r, "worktree", rc == 128 ? SKIPPED : UNKNOWN,
              git_problem("no accessible worktree, retry in a trusted clone"));
        return false;
    }
    /* Later checks would describe the wrong project. The repository above a damaged
     * one can also be bare. */
    int unusable = unusable_marker(o, ".");
    if (unusable) {
        check(r, "worktree", unusable > 0 ? FAIL : UNKNOWN, unusable > 0 ?
              "nearest .git is unusable, Git selects a repository above it" :
              git_problem("cannot confirm which repository Git selects"));
        return false;
    }
    if (outside) {
        outside_worktree(r, o);
        return false;
    }
    int outer = started_in_unusable_submodule(o);
    if (outer > 0) {
        check(r, "worktree", UNKNOWN, OUTER_PROJECT_ONLY);
        return false;
    }
    /* A damaged index hides the links. Go on, as the next check names that cause. */
    check(r, "worktree", outer ? UNKNOWN : PASS, outer ?
          git_problem("cannot tell whether this folder is a submodule without a usable .git") :
          "inside a Git worktree");
    metadata_check(r, o);
    bool no_exclusion;
    rc = configured_filters(o, -1, ".", &no_exclusion);
    if (rc == 0) {
        enum filter_proof proof = filters_unused(o);
        check(r, "filters", proof == FILTERS_UNUSED ? PASS : WARNING,
              proof == FILTERS_UNUSED ?
                  "clean/process filters configured, but no file here uses them" :
              proof == PATHS_OVER_LIMIT ?
                  PATHS_OVER_TEXT ", so clean/process filters were not ruled out. "
                  "If you trust them, run git status yourself" :
              git_problem("clean/process filters can prevent passive status checks. "
                          "If you trust them, run git status yourself"));
    } else if (rc == 1)
        check(r, "filters", PASS, "no external clean or process filters configured");
    else
        check(r, "filters", UNKNOWN, git_problem("cannot inspect filter configuration"));

    /* A row appears only when history is not known to be complete. */
    rc = GIT(o, "rev-parse", "--is-shallow-repository");
    line = !rc && complete_line(o, &length);
    if (line && length == 4 && !memcmp(o->data, "true", length)) {
        struct remotes settings = {0};
        int writes = fetch_writes_branches(&settings, -1, ".");
        remotes_free(&settings);
        check(r, "clone", WARNING, writes < 0 ?
              "shallow clone, ahead or behind counts unavailable" : writes ?
              "shallow clone, ahead or behind counts unavailable, run git fetch --refmap= "
              "--unshallow REMOTE BRANCH, a plain fetch can overwrite local branches here" :
              "shallow clone, ahead or behind counts unavailable, "
              "run git fetch --unshallow");
    } else if (!line || length != 5 || memcmp(o->data, "false", length))
        check(r, "clone", UNKNOWN, git_problem("cannot tell whether history is complete"));

    rc = GIT(o, "remote", "-v");
    size_t remotes, usable;
    char remote[RECEIPT_REMOTE];
    struct upstream_reply upstream = {0};
    if (rc)
        check(r, "remotes", UNKNOWN, git_problem("cannot list remotes"));
    else if (!usable_remotes(o, NULL, &remotes, &usable, remote))
        check(r, "remotes", UNKNOWN, "cannot list remotes");
    else if (!usable)
        check(r, "remotes", WARNING, "no remote with a URL configured for receipt");
    else if (usable == 1)
        single_remote(r, o, remote, remotes > 1, &upstream);
    else if (upstream_selects(o, remote))
        remote_addresses(r, o, remote, "upstream selects one of several, connectivity untested");
    else
        check(r, "remotes", WARNING, git_problem(
              "several remotes, use j receipt --remote NAME with --branch BRANCH or --tag TAG"));

    if (upstream_answered(&upstream))
        git_forget_failure(); /* Calls since then are not about this row. */
    else
        upstream = read_upstream(o);
    enum fetch_gap gap = GAP_NONE;
    bool absent = upstream.rc == 128 || (upstream.line && !upstream.cached);
    /* Git versions differ on whether they name an upstream that is left out. */
    if (!no_exclusion && (absent || (upstream.line && !upstream.empty_remote)))
        gap = current_exclusion(o);
    if (gap == GAP_EXCLUDED) {
        r->hint = fetch_gap_hint(gap);
        check(r, "upstream", WARNING,
              "upstream left out by the fetch settings, its cached copy can be out of date");
    } else if (absent)
        check(r, "upstream", WARNING, "no usable cached upstream, specify a remote and ref");
    else if (!upstream.line || upstream.empty_remote || gap == GAP_UNREAD)
        check(r, "upstream", UNKNOWN, git_problem("cannot inspect local tracking configuration"));
    else
        check(r, "upstream", PASS, "cached tracking ref present, possibly stale");
    if (!alternates_available(o, -1))
        check(r, "objects", UNKNOWN, git_problem(ALTERNATES_UNAVAILABLE));
    return true;
}

/* Print only digits from the reply, which can come from any program. */
static void old_git(struct report *r, const unsigned long found[3])
{
    char detail[128];
    snprintf(detail, sizeof detail,
             "found Git %lu.%lu.%lu, Git 2.45 or newer must come first on PATH",
             found[0], found[1], found[2]);
    check(r, "git", FAIL, detail);
}

/* The version probe with the flags of every other call did not succeed. */
static void unsupported_git(struct report *r, struct output *o, int rc)
{
    if (rc == 127) {
        check(r, "git", FAIL, "no Git found on PATH, install Git 2.45 or newer");
        return;
    }
    /* Git exits 129 for an option it does not know. A broken configuration and
     * other failures prove nothing about the version. */
    if (rc != 129) {
        check(r, "git", FAIL, "Git cannot start, run git version and check your Git configuration");
        return;
    }
    unsigned long found[3];
    if (!git_version(o) && version(o, found) == VERSION_OLD)
        old_git(r, found);
    else
        check(r, "git", FAIL, "install Git 2.45 or newer on PATH");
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
            check(&r, "git", UNKNOWN, git_problem("Git process unavailable or timed out"));
        else if (rc)
            unsupported_git(&r, o, rc);
        else {
            unsigned long found[3];
            enum version_state state = version(o, found);
            if (state == VERSION_MALFORMED)
                check(&r, "git", UNKNOWN, "Git process returned malformed output");
            else if (state == VERSION_OLD)
                old_git(&r, found);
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
