#define _POSIX_C_SOURCE 200809L
#include "departure.h"
#include "alternates.h"
#include "links.h"
#include "names.h"
#include "report.h"
#include "snapshot.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define DEPARTURE_GIT(out, dirfd, path, ...) \
    ((dirfd) >= 0 ? GIT_AT((out), (dirfd), __VA_ARGS__) : \
                    GIT((out), "-C", (char *)(path), __VA_ARGS__))

/* Follow-up text for the row before it, which has the same state. The dashboard
 * needs that state to keep both together. */
static void hint(struct report *r, enum state state, const char *text)
{
    if (r->row)
        r->row(r, state, NULL, text);
    else if (!r->json)
        printf("         %s\n", text);
}

static void changes(struct report *r, const char *id, int count, const char *reason)
{
    char detail[64];
    if (count < 0) {
        check(r, id, UNKNOWN, reason);
        return;
    }
    snprintf(detail, sizeof detail, "%d", count);
    check(r, id, count ? WARNING : PASS, detail);
}

/* Git output is capped at 1 MiB, so its list always holds fewer names. */
enum { MAX_ENTRIES = 100000, MAX_DEPTH = 64 };

struct ref_names {
    char **items;
    size_t count, visited;
    int top;
    char name[4096];
};

static int compare_names(const void *a, const void *b)
{
    return strcmp(*(char *const *)a, *(char *const *)b);
}

/* Call after a failed fstatat. An entry removed by a concurrent delete or pack
 * is absent, but a dangling link is still there and stays unexplained. */
static bool absent(int dir, const char *name)
{
    struct stat st;
    return errno == ENOENT && fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW) &&
           errno == ENOENT;
}

static DIR *open_directory(int parent, const char *name, int flags)
{
    int fd = openat(parent, name, O_RDONLY | O_DIRECTORY | O_CLOEXEC | flags);
    DIR *stream = fd < 0 ? NULL : fdopendir(fd);
    if (!stream && fd >= 0)
        close(fd);
    return stream;
}

#ifdef __APPLE__
static size_t characters(const char *s)
{
    size_t n = 0;
    for (; *s; s++)
        n += ((unsigned char)*s & 0xc0) != 0x80;
    return n;
}

/* Git on macOS lists precomposed names while readdir returns the stored bytes.
 * Accept a shorter listed spelling that the filesystem resolves to this entry.
 * Requiring fewer characters keeps case variants from standing in for it. */
static bool precomposed_listed(struct ref_names *b, const struct stat *entry)
{
    size_t length = characters(b->name);
    if (length == strlen(b->name))
        return false;
    for (size_t i = 0; i < b->count; i++) {
        size_t n = characters(b->items[i]);
        if (n >= length || n == strlen(b->items[i]))
            continue;
        if (++b->visited > MAX_ENTRIES)
            return false;
        struct stat st;
        if (!fstatat(b->top, b->items[i], &st, AT_SYMLINK_NOFOLLOW) &&
            st.st_dev == entry->st_dev && st.st_ino == entry->st_ino)
            return true;
    }
    return false;
}
#endif

static bool listed(struct ref_names *b, const struct stat *entry)
{
    char *name = b->name;
    if (bsearch(&name, b->items, b->count, sizeof *b->items, compare_names))
        return true;
#ifdef __APPLE__
    return precomposed_listed(b, entry);
#else
    (void)entry;
    return false;
#endif
}

/* Git exits 0 after omitting loose refs it cannot read, sometimes without a
 * warning. Require every loose entry in its list. Only file names are read.
 * Below its root, never follow links: relative opens would bypass the kernel
 * link limit and let a few directories expand into an endless walk. */
static bool loose_listed(struct ref_names *b, int parent, const char *entry,
                         size_t length, int depth)
{
    struct stat st;
    if (fstatat(parent, entry, &st, depth ? AT_SYMLINK_NOFOLLOW : 0))
        return absent(parent, entry);
    if (!S_ISDIR(st.st_mode))
        return depth && listed(b, &st);
    if (depth > MAX_DEPTH)
        return false;
    DIR *stream = open_directory(parent, entry, depth ? O_NOFOLLOW : 0);
    if (!stream)
        return false;
    int dir = dirfd(stream);
    if (depth)
        b->name[length++] = '/';
    else
        b->top = dir;
    bool complete = dir >= 0;
    while (complete) {
        errno = 0;
        struct dirent *item = readdir(stream);
        if (!item) {
            complete = !errno;
            break;
        }
        if (++b->visited > MAX_ENTRIES) {
            complete = false;
            break;
        }
        /* Git ignores hidden entries and its own lock files. */
        size_t n = strlen(item->d_name);
        if (*item->d_name == '.' || (n >= 5 && !strcmp(item->d_name + n - 5, ".lock")))
            continue;
        complete = n + 2 <= sizeof b->name - length;
        if (complete) {
            memcpy(b->name + length, item->d_name, n + 1);
            complete = loose_listed(b, dir, item->d_name, length + n, depth + 1);
        }
    }
    closedir(stream);
    return complete;
}

/* Count administrative entries, as Git omits those it cannot read. */
static int linked_entries(int common)
{
    struct stat st;
    if (fstatat(common, "worktrees", &st, 0))
        return absent(common, "worktrees") ? 0 : -1;
    DIR *stream = open_directory(common, "worktrees", 0);
    if (!stream)
        return -1;
    int dir = dirfd(stream), count = dir < 0 ? -1 : 0, visited = 0;
    while (count >= 0) {
        errno = 0;
        struct dirent *item = readdir(stream);
        if (!item) {
            if (errno)
                count = -1;
            break;
        }
        if (++visited > MAX_ENTRIES) {
            count = -1;
            break;
        }
        if (!strcmp(item->d_name, ".") || !strcmp(item->d_name, ".."))
            continue;
        if (!fstatat(dir, item->d_name, &st, 0))
            count += S_ISDIR(st.st_mode);
        else if (!absent(dir, item->d_name))
            count = -1;
    }
    closedir(stream);
    return count;
}

/* Git prints a path relative to the directory where it ran. complete tells that
 * the history is not shallow. */
static int open_common(struct output *o, const char *path, int dirfd, bool *reftable,
                       bool *complete)
{
    if (DEPARTURE_GIT(o, dirfd, path, "rev-parse", "--is-shallow-repository",
                      "--show-ref-format", "--git-common-dir"))
        return -1;
    char *format = strchr(o->data, '\n');
    char *common = format ? strchr(format + 1, '\n') : NULL;
    if (!common || o->data[o->len - 1] != '\n')
        return -1;
    *format++ = *common++ = 0;
    if (!*common)
        return -1;
    o->data[o->len - 1] = 0;
    *complete = !strcmp(o->data, "false");
    *reftable = !strcmp(format, "reftable");
    return openat(dirfd >= 0 ? dirfd : AT_FDCWD, common, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
}

static bool refs_complete(struct ref_names *b, const char *root, int common, bool reftable)
{
    if (common < 0 || !b->items)
        return false;
    /* Reftable has no per-ref files to compare. See docs/departure.md. */
    if (reftable)
        return true;
    qsort(b->items, b->count, sizeof *b->items, compare_names);
    return loose_listed(b, common, root, 0, 0);
}

/* A remote that is this very repository, or one of its worktrees, holds nothing
 * that another machine could fetch. Unclear addresses count as this one. Git
 * resolves a relative address from the worktree root. */
static bool same_repository(struct output *o, const char *path, const char *root, int dirfd,
                            char *remote, const char *common, bool *local)
{
    if (DEPARTURE_GIT(o, dirfd, path, "remote", "get-url", "--", remote) ||
        !o->len || o->data[o->len - 1] != '\n')
        return true;
    o->data[--o->len] = 0;
    const char *url = o->data;
    if (!strncmp(url, "file://", 7)) {
        url += 7;
        if (strchr(url, '%'))
            return true;
    } else if (url[strcspn(url, ":/")] == ':')
        return false; /* Another scheme or an SSH address. */
    *local = true;
    size_t n = strlen(url);
    /* A worktree has a .git file, which cannot be entered. */
    if (n > 5 && !strcmp(url + n - 5, "/.git"))
        n -= 5;
    char *dir = malloc(n + sizeof ".git");
    if (!dir)
        return true;
    memcpy(dir, url, n);
    bool same = false;
    /* Git also accepts an address without its .git suffix. */
    for (int suffix = 0; suffix < 2 && !same; suffix++) {
        strcpy(dir + n, suffix ? ".git" : "");
        same = !DEPARTURE_GIT(o, dirfd, root, "-C", dir, "rev-parse",
                              "--path-format=absolute", "--git-common-dir") &&
               !strcmp(o->data, common);
    }
    free(dir);
    return same;
}

/* Collect --glob options for the refs that configured remotes fetch into. Any
 * other ref below refs/remotes can be hand-made or left by a removed remote.
 * Skipping one only hides evidence of publication. Set nearby if one of these
 * remotes is a path, which another machine may not reach. */
static size_t remote_globs(struct output *o, struct output *config, const char *path,
                           const char *root, int dirfd, char *globs[], size_t max,
                           bool *nearby)
{
    size_t count = 0;
    if (DEPARTURE_GIT(o, dirfd, path, "rev-parse", "--path-format=absolute",
                      "--git-common-dir"))
        return 0;
    char *common = strdup(o->data);
    if (!common || DEPARTURE_GIT(config, dirfd, path, "config", "-z", "--get-regexp",
                                 "^remote\\..*\\.fetch$")) {
        free(common);
        return 0;
    }
    size_t next;
    for (size_t i = 0; i < config->len && count < max; i = next) {
        char *name = config->data + i + sizeof "remote." - 1;
        next = i + strlen(config->data + i) + 1;
        char *spec = strchr(config->data + i, '\n');
        char *ref = spec ? strchr(spec, ':') : NULL;
        if (!ref || spec[1] == '^' || strncmp(++ref, "refs/remotes/", 13) || !ref[13])
            continue;
        spec[-(int)(sizeof ".fetch" - 1)] = 0;
        bool local = false;
        if (same_repository(o, path, root, dirfd, name, common, &local))
            continue;
        size_t size = strlen(ref) + sizeof "--glob=[]";
        char *glob = malloc(size);
        if (!glob)
            break;
        /* The brackets keep Git from treating a single ref as a directory. */
        if (strchr(ref, '*'))
            snprintf(glob, size, "--glob=%s", ref);
        else
            snprintf(glob, size, "--glob=%.*s[%s]", (int)strlen(ref) - 1, ref,
                     ref + strlen(ref) - 1);
        globs[count++] = glob;
        *nearby |= local;
    }
    free(common);
    return count;
}

/* Commits of local branches that no cached remote branch contains, or NULL
 * when that cannot be established. A tip absent from the list is published, so
 * stay in path: from the root, Git could discover and list another repository. */
static struct output *unpublished_commits(const char *path, const char *root, int dirfd,
                                          bool complete, bool *nearby)
{
    enum { GLOBS = 16 }; /* Fits the argument limit of git_run. */
    char *globs[GLOBS + 1] = {0};
    struct output *list = malloc(sizeof *list), *config = malloc(sizeof *config);
    bool known = complete && list && config &&
        remote_globs(list, config, path, root, dirfd, globs, GLOBS, nearby);
    free(config);
    if (known) {
        char *args[GLOBS + 7];
        size_t n = 0;
        if (dirfd < 0) {
            args[n++] = "-C";
            args[n++] = (char *)path;
        }
        args[n++] = "rev-list";
        args[n++] = "--branches";
        args[n++] = "--not";
        for (size_t i = 0; globs[i]; i++)
            args[n++] = globs[i];
        args[n++] = "--";
        args[n] = NULL;
        known = !(dirfd < 0 ? git_run(list, args) : git_run_at(list, dirfd, args));
    }
    for (size_t i = 0; i < GLOBS; i++)
        free(globs[i]);
    if (known)
        return list;
    free(list);
    return NULL;
}

#define NEVER_CACHED "remote configured, but no cached remote branch for the current branch"

/* Say why the current branch has no usable cached upstream, from configuration
 * and cached refs only. They cannot show what a server holds. */
static const char *unpushed(const char *path, int dirfd, const char *branch, char *upstream)
{
    static const char unusable[] = "no usable cached remote upstream";
    const char *result = "cannot read remotes or cached remote branches";
    size_t size = strlen(branch) + sizeof "refs/remotes/**/";
    char *pattern = malloc(size);
    struct output *o = malloc(sizeof *o);
    if (!pattern || !o)
        goto done;
    /* Names only: an address can hold credentials. */
    int rc = DEPARTURE_GIT(o, dirfd, path, "config", "--name-only", "--get-regexp",
                           "^remote\\..*\\.(push)?url$");
    if (rc == 1)
        result = "no remote configured";
    if (rc)
        goto done;
    /* A configured upstream can have another name. Only exit 2 proves absence. */
    if (*upstream && strncmp(upstream, "refs/heads/", 11)) {
        rc = DEPARTURE_GIT(o, dirfd, path, "show-ref", "--exists", upstream);
        if (rc != 2) {
            result = rc ? result : unusable;
            goto done;
        }
    }
    /* The same name under any remote may come from an earlier push. */
    snprintf(pattern, size, "refs/remotes/**/%s", branch);
    if (!DEPARTURE_GIT(o, dirfd, path, "for-each-ref", "--count=1", "--format=cached", pattern) &&
        !o->warned)
        result = o->len ? unusable : NEVER_CACHED;
done:
    free(pattern);
    free(o);
    return result;
}

/* What to add about the remote behind the current branch: nothing, the address of
 * its upstream, or that a remote which can hold its commits is a path. */
enum remote_note { NO_NOTE, UPSTREAM_ADDRESS, LOCAL_PATH };

static enum remote_note branches(struct report *r, struct output *o, const struct session *s,
                     const char *path, int dirfd, bool damaged, bool complete,
                     int common, bool reftable)
{
    /* Tab and LF cannot occur in ref names. Never print refs or remote URLs. */
    if (DEPARTURE_GIT(o, dirfd, path, "for-each-ref",
                      "--format=%(HEAD)%09%(upstream)%09%(upstream:trackshort)%09"
                      "%(objectname)%09%(refname:lstrip=2)",
                      "refs/heads")) {
        check(r, "branches", UNKNOWN, "cannot inspect cached tracking refs");
        return NO_NOTE;
    }
    size_t lines = 0;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    struct ref_names names = {.items = malloc((lines + 1) * sizeof *names.items)};
    const char *current = NULL;
    enum state status = UNKNOWN;
    int missing = 0, ahead = 0, behind = 0, other = 0, elsewhere = 0;
    struct output *unpublished = NULL;
    bool queried = false, nearby = false;
    enum remote_note note = NO_NOTE;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        char *sep = strchr(p, '\t');
        char *track = sep ? strchr(sep + 1, '\t') : NULL;
        char *tip = track ? strchr(track + 1, '\t') : NULL;
        char *name = tip ? strchr(tip + 1, '\t') : NULL;
        if (name)
            *name++ = 0;
        if (!name || sep != p + 1 || (*p != '*' && *p != ' ') || !valid_oid(tip + 1)) {
            check(r, "branches", UNKNOWN, "unexpected Git reply");
            free(names.items);
            free(unpublished);
            return NO_NOTE;
        }
        *track++ = 0;
        *tip++ = 0;
        if (names.items)
            names.items[names.count++] = name;
        bool remote = !strncmp(sep + 1, "refs/remotes/", 13);
        bool equal = remote && !strcmp(track, "=");
        bool local = remote && (!strcmp(track, ">") || !strcmp(track, "<>"));
        bool older = remote && !strcmp(track, "<");
        bool published = false;
        if (!equal && !older) {
            if (!queried) {
                unpublished = unpublished_commits(path, s->root, dirfd, complete, &nearby);
                queried = true;
            }
            published = unpublished && !strstr(unpublished->data, tip);
        }
        /* A diverged branch still lacks commits from its upstream. */
        bool diverged = published && local && *track == '<';
        if (diverged) {
            local = published = false;
            older = true;
        }
        if (*p != '*') {
            other++;
            if (published) {
                elsewhere++;
                continue;
            }
            ahead += local;
            behind += older;
            missing += !equal && !local && !older;
            continue;
        }
        if (published || diverged)
            note = nearby ? LOCAL_PATH : NO_NOTE;
        else if (equal || local || older)
            note = UPSTREAM_ADDRESS;
        if (equal) {
            current = "matches cached upstream";
            status = PASS;
        } else if (published) {
            current = "commits on a cached remote branch";
            status = PASS;
        } else if (local) {
            current = !strcmp(track, ">") ? "ahead of cached upstream" :
                                            "diverged from cached upstream";
            status = WARNING;
        } else if (older) {
            current = diverged ? "behind upstream, local commits on a cached remote branch" :
                                 "behind cached upstream";
            status = WARNING;
        } else {
            current = unpushed(path, dirfd, name, sep + 1);
        }
    }
    free(unpublished);
    /* A cut history can hide a merge base, so only unequal tips are certain. */
    if (!complete && status == WARNING)
        current = "differs from cached upstream, history may be incomplete";
    bool all_listed = !o->warned && refs_complete(&names, "refs/heads", common, reftable);
    /* Only a complete list shows that HEAD names no branch of its own. */
    size_t variants = 0;
    for (size_t i = 0; !current && all_listed && i < names.count; i++)
        variants += case_variant(names.items[i], s->branch);
    if (!current)
        current = damaged ? "commit unavailable" :
                  variants == 1 ? CASE_DIFFERS :
                  !s->head[0] ? "no local commit" :
                  !s->branch[0] ? "detached HEAD" : "branch unavailable";
    /* Git can omit damaged refs from a successful list. Never pass on absence. */
    enum state clear = damaged ? UNKNOWN : PASS;
    check(r, "current_branch", status == PASS ? clear : status, current);
    free(names.items);
    char summary[192];
    int n = !complete && (ahead || behind) ?
        snprintf(summary, sizeof summary,
                 "%d total, %d differ with relation unknown, %d without cached upstream",
                 other, ahead + behind, missing) :
        snprintf(summary, sizeof summary,
                 "%d total, %d ahead or divergent, %d behind, %d without cached upstream",
                 other, ahead, behind, missing);
    if (elsewhere && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d on a cached remote branch", elsewhere);
    if (!all_listed && n > 0 && (size_t)n < sizeof summary)
        snprintf(summary + n, sizeof summary - (size_t)n, ", list incomplete");
    status = missing || !all_listed ? UNKNOWN : ahead || behind ? WARNING : clear;
    check(r, "other_branches", status, summary);
    if (missing || ahead || behind || !all_listed)
        hint(r, status, "Review individual branches with git branch -vv");
    return note;
}

/* A path can be a network share, so this never changes the verdict by itself. */
static void upstream_remote(struct report *r, struct output *o, const char *branch,
                            const char *path, int dirfd)
{
    int local = upstream_is_local(o, dirfd, path, branch);
    if (local < 0)
        check(r, "upstream_remote", UNKNOWN, "cannot read the upstream remote address");
    else if (local)
        check(r, "upstream_remote", SKIPPED,
              "local path, commits may exist only on this machine");
}

static void operation(struct report *r, struct output *o, int dirfd)
{
    struct operation op;
    char detail[80];
    if (pending_operation(&op, o, dirfd)) {
        check(r, "operation", UNKNOWN, "operation state unavailable");
        return;
    }
    if (!strcmp(op.kind, "none"))
        strcpy(detail, op.autostash ? "edits held in autostash" : "none");
    else
        snprintf(detail, sizeof detail, "unfinished %s, %s", op.kind,
                 op.autostash ? "edits held in autostash" : "review git status");
    check(r, "operation", operation_pending(&op) ? WARNING : PASS, detail);
}

struct tag {
    const char *id;
    bool outside;
};

/* Tagged commits sorted by ID, plus the rev-list line being read. */
struct tag_scan {
    struct tag *items;
    size_t count, length;
    char id[65];
};

static int compare_tags(const void *a, const void *b)
{
    return strcmp(((const struct tag *)a)->id, ((const struct tag *)b)->id);
}

/* Mark every tag on a listed commit. Other commits need no memory. */
static int scan_outside(void *context, const char *data, size_t len)
{
    struct tag_scan *scan = context;
    for (size_t i = 0; i < len; i++) {
        if (data[i] != '\n') {
            if (scan->length == sizeof scan->id - 1)
                return -1;
            scan->id[scan->length++] = data[i];
            continue;
        }
        scan->id[scan->length] = 0;
        scan->length = 0;
        if (!valid_oid(scan->id))
            return -1;
        size_t low = 0, high = scan->count;
        while (low < high) {
            size_t middle = low + (high - low) / 2;
            if (strcmp(scan->items[middle].id, scan->id) < 0)
                low = middle + 1;
            else
                high = middle;
        }
        for (; low < scan->count && !strcmp(scan->items[low].id, scan->id); low++)
            scan->items[low].outside = true;
    }
    return 0;
}

/* Offline evidence covers a tag's commit, never whether the tag was pushed. */
static void tags(struct report *r, struct output *o, const char *path, int dirfd,
                 bool damaged, int common, bool reftable)
{
    if (DEPARTURE_GIT(o, dirfd, path, "for-each-ref",
                      "--format=%(if)%(*objectname)%(then)%(*objecttype) %(*objectname)"
                      "%(else)%(objecttype) %(objectname)%(end) %(refname:lstrip=2)",
                      "refs/tags")) {
        check(r, "tags", UNKNOWN, "cannot list tags");
        return;
    }
    size_t lines = 1;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    struct ref_names names = {.items = malloc(lines * sizeof *names.items)};
    struct tag_scan scan = {.items = malloc(lines * sizeof *scan.items)};
    struct output *reply = malloc(sizeof *reply);
    bool valid = names.items && scan.items && reply;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p && valid;
         p = strtok_r(NULL, "\n", &save)) {
        char *id = strchr(p, ' ');
        char *name = id ? strchr(id + 1, ' ') : NULL;
        valid = name != NULL;
        if (!valid)
            break;
        *id++ = *name++ = 0;
        names.items[names.count++] = name;
        if (!strcmp(p, "commit"))
            scan.items[scan.count++] = (struct tag){.id = id};
    }
    if (valid && scan.count) {
        qsort(scan.items, scan.count, sizeof *scan.items, compare_tags);
        valid = !git_stream(reply, dirfd, (char *const[]){
                    "-C", dirfd >= 0 ? "." : (char *)path, "rev-list", "--tags", "--not",
                    "--remotes", "--", NULL}, scan_outside, &scan) &&
                !reply->warned && !scan.length;
    }
    int total = (int)names.count, other = total - (int)scan.count, outside = 0;
    for (size_t i = 0; i < scan.count; i++)
        outside += scan.items[i].outside;
    bool complete = !o->warned && refs_complete(&names, "refs/tags", common, reftable);
    free(reply);
    free(scan.items);
    free(names.items);
    if (!valid) {
        check(r, "tags", UNKNOWN, "cannot compare tags with cached remote branches");
        return;
    }
    char summary[128];
    snprintf(summary, sizeof summary,
             "%d total, %d outside cached remote branches, %d without a commit%s",
             total, outside, other, complete ? "" : ", list incomplete");
    /* A file or tree has no history to compare, so ask for a review. */
    enum state status = !complete ? UNKNOWN : other || outside ? WARNING :
                        damaged ? UNKNOWN : PASS;
    check(r, "tags", status, summary);
    if (total)
        hint(r, status, "Uses cached remote branches only. Cannot tell if a tag was pushed.");
}

static void directory(struct report *r, struct output *o, const char *root)
{
    int ignored = directory_ignored(o, root);
    if (ignored < 0)
        check(r, "directory", UNKNOWN, "cannot tell whether Git ignores this directory");
    else if (ignored) {
        check(r, "directory", WARNING,
              "files here are not in Git. Run git check-ignore -v . to see why");
        if (!r->json)
            puts("         To include them, edit that rule. For a separate project, run git init in its\n"
                 "         top directory. If these are only build files, check again from the project root.");
    }
}

/* core.bare=true in an ordinary clone hides a checkout that still has files. */
static bool has_index(const char *root)
{
    size_t size = strlen(root) + sizeof "/.git/index";
    char *index = malloc(size);
    if (!index)
        return true;
    snprintf(index, size, "%s/.git/index", root);
    bool found = !access(index, F_OK);
    free(index);
    return found;
}

static bool same_snapshot(const struct session *before, const struct session *after)
{
    return !strcmp(before->root, after->root) &&
           !strcmp(before->branch, after->branch) &&
           !strcmp(before->head, after->head) &&
           before->staged == after->staged &&
           before->modified == after->modified &&
           before->untracked == after->untracked &&
           before->conflicts == after->conflicts;
}

static void inspect(struct report *r, struct output *o, const char *path, int dirfd)
{
    struct session s = {0};
    int snapshot = dirfd >= 0 ? snapshot_at_fd(&s, o, dirfd, path) :
                                snapshot_at(&s, o, path);
    enum submodule_folders folders = *s.root ? unusable_submodules(o, dirfd, s.root) :
                                               SUBMODULES_USABLE;
    if (folders == SUBMODULE_HERE) {
        check(r, "repository", UNKNOWN,
              "submodule folder without a usable .git, Git only sees the outer project");
        hint(r, UNKNOWN, "Copy this folder before any repair or git submodule update");
        return;
    }
    /* A confirmed root can still hold readable branches and stashes. */
    bool damaged = snapshot && *s.root;
    if (snapshot) {
        check(r, "repository", UNKNOWN, damaged ? "current branch or commit unreadable" :
              git_unsupported(o) ? GIT_REQUIRED : "Git worktree unavailable");
        if (!damaged)
            return;
        s.staged = s.modified = s.untracked = -1;
        index_conflicts(&s, o, dirfd, path);
    }
    /* A saved project is always a worktree root, which Git cannot ignore. */
    if (dirfd < 0)
        directory(r, o, s.root);
    const char *reason = damaged ? "not scanned, current commit unreadable" :
                         s.scan == -2 ? "Git scan timed out, see JALONNE_GIT_TIMEOUT" :
                         s.scan == 1 ? "Git filters block the scan, run j doctor" :
                         s.scan == 2 ? "index flags may hide edits, check git ls-files -v" :
                         s.scan == 3 ? "files outside the sparse checkout, run git status" :
                                       "Git scan failed, check git status";
    changes(r, "staged", s.staged, reason);
    changes(r, "modified", s.modified, reason);
    changes(r, "untracked", s.untracked, reason);
    if (s.conflicts < 0)
        check(r, "conflicts", UNKNOWN, "index unavailable");
    else
        check(r, "conflicts", s.conflicts ? FAIL : PASS,
              s.conflicts ? "unmerged entries" : "none");

    int local, embedded = embedded_repositories(o, dirfd, path, &local);
    if (embedded < 0)
        check(r, "embedded_repos", UNKNOWN, "index or .gitmodules unavailable");
    else if (embedded) {
        check(r, "embedded_repos", WARNING, "embedded Git repository recorded without its files");
        hint(r, WARNING, "Find mode 160000 with git ls-files --stage :/");
    }
    if (embedded >= 0 && local) {
        check(r, "local_submodules", local < 0 ? UNKNOWN : WARNING,
              local < 0 ? "remotes leave the submodule url unclear" :
                          "submodule url leads to a local path or inside this repository");
        hint(r, local < 0 ? UNKNOWN : WARNING, "Review the urls in .gitmodules");
    }
    if (folders == SUBMODULE_UNUSABLE) {
        check(r, "submodule_files", UNKNOWN, "files in a submodule folder without a usable .git");
        hint(r, UNKNOWN, "Find it with git submodule status, copy it before any repair");
    } else if (folders)
        check(r, "submodule_files", UNKNOWN, "submodule folders unavailable");

    /* Without a readable commit, another check already says so. */
    unsigned links = damaged || !s.head[0] ? 0 : outside_links(o, dirfd, s.head);
    if (links & LINKS_UNREAD)
        check(r, "outside_links", UNKNOWN, "symbolic links of the current commit unreadable");
    if (links & LINKS_OUTSIDE) {
        check(r, "outside_links", WARNING, "committed symbolic link leads outside the repository");
        hint(r, WARNING, "Find mode 120000 with git ls-tree -r --full-tree HEAD");
    }

    bool reftable = false, complete = false;
    int common = open_common(o, path, dirfd, &reftable, &complete);
    enum remote_note note = branches(r, o, &s, path, dirfd, damaged, complete, common, reftable);
    if (note == UPSTREAM_ADDRESS)
        upstream_remote(r, o, s.branch, path, dirfd);
    else if (note == LOCAL_PATH)
        check(r, "upstream_remote", SKIPPED,
              "one remote is a local path, commits may exist only on this machine");
    if (!complete)
        check(r, "history", UNKNOWN, "history may be incomplete");
    if (!alternates_available(o, dirfd))
        check(r, "objects", UNKNOWN, ALTERNATES_UNAVAILABLE);

    /* Only exit 2 means absent. --verify then rejects a missing stash object. */
    int rc = DEPARTURE_GIT(o, dirfd, path, "show-ref", "--exists", "refs/stash");
    if (rc != 2 && (rc || DEPARTURE_GIT(o, dirfd, path, "show-ref", "--verify", "--quiet",
                                        "refs/stash")))
        check(r, "stash", UNKNOWN, "stash unavailable");
    else if (rc && damaged)
        check(r, "stash", UNKNOWN, "no readable stash");
    else
        check(r, "stash", rc ? PASS : WARNING, rc ? "none" : "review git stash list");
    operation(r, o, dirfd);
    tags(r, o, path, dirfd, damaged, common, reftable);

    if (DEPARTURE_GIT(o, dirfd, path, "worktree", "list", "--porcelain", "-z") ||
        !o->len) {
        check(r, "worktrees", UNKNOWN, "worktree list unavailable");
        if (common >= 0)
            close(common);
        return;
    }
    int total = 0, bare = 0, here = 0, prunable = 0;
    const char *root = NULL;
    for (size_t i = 0; i < o->len; i += strlen(o->data + i) + 1) {
        const char *field = o->data + i;
        bare += root && !strcmp(field, "bare") && !has_index(root);
        if (!strncmp(field, "worktree ", 9)) {
            total++;
            root = field + 9;
            here |= !strcmp(root, s.root);
        } else
            prunable += !strncmp(field, "prunable", 8);
    }
    /* A bare entry has no files. Then only the current checkout may be ignored. */
    bool more = bare ? total - bare - here > 0 : total > 1;
    /* A missing directory may only be unmounted or moved, so never call it deleted.
     * A moved current checkout is itself prunable and matches no listed path. */
    bool stale = here && prunable && prunable == total - bare - here;
    int linked = common < 0 ? -1 : linked_entries(common);
    if (common >= 0)
        close(common);
    if (!total)
        check(r, "worktrees", UNKNOWN, "unexpected Git reply");
    else if (linked < 0 || linked >= total)
        check(r, "worktrees", UNKNOWN, "linked worktree list incomplete");
    else
        check(r, "worktrees", more ? WARNING : PASS,
              stale ? "other entries look stale, check git worktree list before git worktree prune" :
              more ? "inspect other worktrees with git worktree list" : "current only");

    if (damaged)
        return;
    struct session after = {0};
    /* Unknown counts are already reported. Still compare the root and HEAD. */
    snapshot_set_scan(s.staged >= 0);
    int final = dirfd >= 0 ? snapshot_at_fd(&after, o, dirfd, path) :
                             snapshot_at(&after, o, path);
    snapshot_set_scan(true);
    /* Git also stops comparing the files of a submodule damaged meanwhile. */
    if (final || !same_snapshot(&s, &after) ||
        (!folders && unusable_submodules(o, dirfd, s.root))) {
        check(r, "snapshot", UNKNOWN, "worktree changed during inspection");
        return;
    }
    /* Last, to cover the closing scan. If .git was damaged meanwhile, Git answered
     * from a repository above it. */
    char root_now[sizeof s.root];
    if (dirfd >= 0 ? !saved_root_selected(o, dirfd, path) :
                     worktree_root(o, path, root_now, sizeof root_now) || strcmp(s.root, root_now))
        check(r, "snapshot", UNKNOWN, "repository changed or unavailable during inspection");
}

static void inspect_saved(struct report *r, struct output *o, const char *project)
{
    struct history *h = malloc(sizeof *h);
    if (!h || history_load(h)) {
        check(r, "project", UNKNOWN, "cannot read private history");
        free(h);
        return;
    }
    size_t number = history_project(h, project);
    if (!number)
        check(r, "project", FAIL, "no unique saved project. Check j recent or use a longer path");
    else if (!saved_git_allowed()) {
        char detail[96];
        snprintf(detail, sizeof detail, "%s override prevents saved project checks",
                 saved_git_override());
        check(r, "project", UNKNOWN, detail);
    } else {
        const char *root = h->items[number - 1].root;
        struct saved_worktree worktree;
        if (saved_worktree_open(&worktree, root) != SAVED_WORKTREE_AVAILABLE)
            check(r, "repository", UNKNOWN, "saved worktree unavailable");
        else {
            if (!r->json && !r->row)
                puts("Run follow-up commands in the selected worktree. Check its push destination.");
            inspect(r, o, root, worktree.fd);
            if (saved_worktree_unchanged(&worktree, root) != SAVED_WORKTREE_AVAILABLE)
                check(r, "repository", UNKNOWN, "saved worktree changed during inspection");
            saved_worktree_close(&worktree);
        }
    }
    free(h);
}

void departure_inspect(struct report *r, const char *project)
{
    check(r, "live_remote", SKIPPED, "offline, cached refs may be stale");
    check(r, "scope", SKIPPED, "ignored files and submodules excluded");
    struct output *o = malloc(sizeof *o);
    if (!o)
        check(r, "runtime", UNKNOWN, "out of memory");
    else if (project)
        inspect_saved(r, o, project);
    else
        inspect(r, o, ".", -1);
    free(o);
}

int departure(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j departure [--project NAME | --project=NAME] [--json]\n"
             "Check local work before switching machines.\n"
             "Use --project for a unique, trusted paused worktree.\n"
             "Only cached remote-tracking refs are used. No network access or file transfer.\n"
             "Exit 0 no alerts, 1 review or no unique project, 2 incomplete, 64 invalid usage.");
        return 0;
    }
    struct report r = {0};
    const char *project = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--json") && !r.json)
            r.json = true;
        else if (!project &&
                 !strncmp(argv[i], "--project=", sizeof "--project=" - 1) &&
                 argv[i][sizeof "--project=" - 1])
            project = argv[i] + sizeof "--project=" - 1;
        else if (!strcmp(argv[i], "--project") && !project &&
                 i + 1 < argc && *argv[i + 1] && argv[i + 1][0] != '-')
            project = argv[++i];
        else {
            fputs("Usage: j departure [--project NAME | --project=NAME] [--json]\n", stderr);
            return 64;
        }
    }
    if (r.json)
        begin(&r);
    else
        puts("Jalonne | Departure check");
    departure_inspect(&r, project);
    if (r.json)
        return end(&r);
    if (!project)
        puts("Cached refs only. Push destination may differ. Try j receipt.");
    else if (!r.code)
        puts("Cached refs only. Push destination may differ. Run j receipt there.");
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r.code;
}
