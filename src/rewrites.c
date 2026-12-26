#define _POSIX_C_SOURCE 200809L
#include "rewrites.h"
#include "departure.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define REMOTES "refs/remotes/"
enum { PREFIX = sizeof REMOTES - 1, LINE = 8192, MAX_DEPTH = 64, MAX_LOGS = 1000000 };

static int run(struct output *o, int dirfd, char *const args[])
{
    return dirfd >= 0 ? git_run_at(o, dirfd, args) : git_run(o, args);
}

bool rewrites_cut(struct output *o)
{
    /* A ref of refs/original has no upstream and is not HEAD. */
    for (char *p = o->data; p && *p; p = (p = strchr(p, '\n')) ? p + 1 : NULL) {
        if (strncmp(p + (*p == ' '), "\t=", 2) || o->data[o->len - 1] != '\n')
            continue;
        *p = 0;
        o->len = (size_t)(p - o->data);
        return true;
    }
    return false;
}

struct cached {
    char *id, *name, *target; /* target: of a symbolic ref, else empty. */
    bool judged, recorded;
    enum fetch_gap gap;
};

/* The cached refs sorted by name, plus the reflog line being read. */
struct reflogs {
    struct cached *items;
    size_t count, used;
    char line[LINE];
};

static int compare_cached(const void *a, const void *b)
{
    return strcmp(((const struct cached *)a)->name, ((const struct cached *)b)->name);
}

static struct cached *find_cached(struct cached *items, size_t count, const char *name)
{
    struct cached key = {.name = (char *)name};
    return bsearch(&key, items, count, sizeof key, compare_cached);
}

/* Only the latest entry tells who wrote the current value. git remote rename adds one
 * without changing the value, so read past it. */
static bool judge_entry(struct reflogs *logs)
{
    char *id = strchr(logs->line, '\t'), *message = id ? strchr(id + 1, '\t') : NULL;
    if (!message)
        return false;
    *id++ = *message++ = 0;
    char *selector = strstr(logs->line, "@{"); /* No ref name can contain it. */
    if (!selector)
        return false;
    *selector = 0;
    struct cached *ref = find_cached(logs->items, logs->count, logs->line);
    if (!ref || ref->judged || !strncmp(message, "remote: renamed ", 16))
        return true;
    ref->judged = true;
    if (!strcmp(id, ref->id)) {
        if (!strncmp(message, "filter-branch: ", 15))
            ref->gap = GAP_REWRITTEN;
        else if (!strcmp(message, "fast-import"))
            ref->gap = GAP_IMPORTED;
        else
            ref->recorded = *message != 0;
    }
    return true;
}

static int scan_reflogs(void *context, const char *data, size_t len)
{
    struct reflogs *logs = context;
    for (size_t i = 0; i < len; i++) {
        if (data[i] != '\n') { /* The end of a long message does not matter. */
            if (logs->used < sizeof logs->line - 1)
                logs->line[logs->used++] = data[i];
            continue;
        }
        logs->line[logs->used] = 0;
        logs->used = 0;
        if (!judge_entry(logs))
            return -1;
    }
    return 0;
}

/* Split the listing in place: the refs of refs/original come first. */
static bool split_refs(char *text, struct cached *items, size_t *originals, size_t *count)
{
    char *save = NULL;
    for (char *p = strtok_r(text, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        struct cached *ref = &items[(*count)++];
        ref->id = p;
        if (!(p = strchr(p, ' ')))
            return false;
        *p++ = 0;
        ref->name = p;
        if (!(p = strchr(p, ' ')) || !valid_oid(ref->id))
            return false;
        *p++ = 0;
        ref->target = p;
        if (!strncmp(ref->name, REWRITES_BELOW, sizeof REWRITES_BELOW - 1)) {
            if (*originals != *count - 1)
                return false;
            ref->name += sizeof REWRITES_BELOW - 1 - PREFIX; /* The cached ref it is about. */
            ++*originals;
        } else if (strncmp(ref->name, REMOTES, PREFIX))
            return false;
    }
    return true;
}

static bool originals_complete(const struct cached *items, size_t count, int common,
                               bool reftable)
{
    char **names = malloc((count + 1) * sizeof *names);
    for (size_t i = 0; names && i < count; i++)
        names[i] = items[i].name + PREFIX;
    char root[] = REWRITES_BELOW;
    root[sizeof root - 2] = 0;
    bool complete = names && ref_names_complete(names, count, root, common, reftable);
    free(names);
    return complete;
}

/* An import may also create private refs under refs/remotes. Only a configured
 * fetch destination can be evidence about a server. If the settings are unreadable,
 * keep the affected ref out of the comparison. */
static bool import_matters(struct remotes *places, int dirfd, const char *path, const char *ref)
{
    if (!remote_refspecs(places, dirfd, path))
        return true;
    for (size_t i = 0; i < places->spec_count; i++)
        if (writes_ref(&places->specs[i], ref))
            return true;
    return false;
}

static bool judge(struct rewrites *w, struct output *o, struct reflogs *logs, int dirfd,
                  const char *path, int common, bool reftable)
{
    char *const list[] = {"-C", dirfd >= 0 ? "." : (char *)path, "for-each-ref",
                          "--format=%(objectname) %(refname) %(symref)", REWRITES_BELOW, REMOTES,
                          NULL};
    if (run(o, dirfd, list) || o->warned ||
        strlen(o->data) != o->len || (o->len && o->data[o->len - 1] != '\n'))
        return false;
    size_t lines = 1, originals = 0, count = 0;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    struct cached *items = calloc(lines, sizeof *items);
    w->items = malloc(lines * sizeof *w->items);
    if (!items || !w->items || !(w->text = strdup(o->data)) ||
        !split_refs(w->text, items, &originals, &count) ||
        !originals_complete(items, originals, common, reftable)) {
        free(items);
        return false;
    }
    logs->items = items + originals;
    logs->count = count - originals;
    char *const log[] = {"-C", dirfd >= 0 ? "." : (char *)path, "log", "-g",
                         "--no-show-signature", "--no-patch", "--format=%gD%x09%H%x09%gs",
                         "--glob=" REMOTES "*", "--", NULL};
    /* Without cached refs, there is nothing left to judge. */
    bool read = !logs->count ||
                (!git_stream(o, dirfd, log, scan_reflogs, logs) && !o->warned && !logs->used);
    for (size_t i = 0; read && i < logs->count; i++) {
        struct cached *ref = &logs->items[i];
        struct cached *old = find_cached(items, originals, ref->name);
        /* No entry, or one without a reason, leaves open where a new value came from. */
        if (!ref->gap && old && strcmp(old->id, ref->id) && !ref->recorded)
            ref->gap = GAP_REWRITTEN;
    }
    struct remotes places = {0};
    for (size_t i = 0; read && i < logs->count; i++) {
        struct cached *ref = &logs->items[i];
        struct cached *target = *ref->target ?
                                find_cached(logs->items, logs->count, ref->target) : ref;
        if (!target || !target->gap ||
            (target->gap == GAP_IMPORTED && !import_matters(&places, dirfd, path, ref->name)))
            continue;
        /* Group imports first so that a lookup also gives the reason. */
        if (target->gap == GAP_IMPORTED) {
            if (w->imported < w->count)
                w->items[w->count] = w->items[w->imported];
            w->items[w->imported++] = ref->name;
        } else
            w->items[w->count] = ref->name;
        w->count++;
    }
    remotes_free(&places);
    free(items);
    return read;
}

/* Whether the end of an open reflog file may come from a rewrite. Git then decides. Like
 * judge_entry, read past the entries of a renamed remote. The line of a rewrite is far
 * shorter than the limit. */
static bool log_suspect(int fd, off_t size)
{
    char text[LINE + 1];
    off_t start = size > LINE ? size - LINE : 0;
    ssize_t n;
    do
        n = pread(fd, text, LINE, start);
    while (n < 0 && errno == EINTR);
    /* Another Git may be writing a line that has no end yet. */
    while (n > 0 && text[n - 1] != '\n')
        n--;
    bool renamed = false;
    while (n > 0) {
        text[--n] = 0;
        while (n > 0 && text[n - 1] != '\n')
            n--;
        if (strstr(text + n, "\tfilter-branch: ") || strstr(text + n, "\tfast-import"))
            return true;
        if (!strstr(text + n, "\tremote: renamed "))
            return false;
        renamed = true;
    }
    return renamed && start;
}

/* Whether a reflog file at or below name may end with a rewrite. What cannot be read
 * gives no sign, like a missing reflog. Never follows links below the first folder. */
static bool logs_suspect(int parent, const char *name, int depth, int *visited)
{
    struct stat st;
    int fd = openat(parent, name, O_RDONLY | O_NONBLOCK | O_CLOEXEC | (depth ? O_NOFOLLOW : 0));
    if (fd < 0)
        return false;
    bool found = false;
    DIR *dir = NULL;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode))
        found = log_suspect(fd, st.st_size);
    else if (depth < MAX_DEPTH)
        dir = fdopendir(fd); /* Fails unless it is a folder. */
    if (!dir) {
        close(fd);
        return found;
    }
    for (struct dirent *item; !found && ++*visited <= MAX_LOGS && (item = readdir(dir));)
        if (*item->d_name != '.')
            found = logs_suspect(fd, item->d_name, depth + 1, visited);
    closedir(dir);
    return found;
}

bool rewrites_possible(int common, bool reftable)
{
    struct stat st;
    int visited = 0;
    return common >= 0 && !reftable &&
           (!fstatat(common, "refs/original/refs/remotes", &st, 0) ||
            (errno != ENOENT && errno != ENOTDIR) ||
            logs_suspect(common, "logs/refs/remotes", 0, &visited));
}

void rewrites_read(struct rewrites *w, bool listed, int dirfd, const char *path, int common,
                   bool reftable)
{
    if (!listed && !rewrites_possible(common, reftable))
        return;
    struct output *o = malloc(sizeof *o);
    struct reflogs *logs = calloc(1, sizeof *logs);
    w->all = !o || !logs || !judge(w, o, logs, dirfd, path, common, reftable);
    free(logs);
    free(o);
}

bool rewrites_any(const struct rewrites *w)
{
    return w->all || w->count;
}

enum fetch_gap rewrites_has(const struct rewrites *w, const char *ref)
{
    if (strncmp(ref, REMOTES, PREFIX))
        return GAP_NONE;
    for (size_t i = 0; !w->all && i < w->count; i++)
        if (!strcmp(w->items[i], ref))
            return i < w->imported ? GAP_IMPORTED : GAP_REWRITTEN;
    return w->all ? GAP_REWRITTEN : GAP_NONE;
}

void rewrites_free(struct rewrites *w)
{
    free(w->items);
    free(w->text);
}

/* The common directory when no scan could name it. */
static int ask_common(int dirfd, const char *path, bool *reftable)
{
    struct output *o = malloc(sizeof *o);
    char *const args[] = {"-C", dirfd >= 0 ? "." : (char *)path, "rev-parse",
                          "--show-ref-format", "--git-common-dir", NULL};
    int common = -1;
    char *name = o && !run(o, dirfd, args) ?
                 strchr(o->data, '\n') : NULL;
    if (name && name[1] && o->data[o->len - 1] == '\n') {
        *name++ = 0;
        o->data[o->len - 1] = 0;
        *reftable = !strcmp(o->data, "reftable");
        common = openat(dirfd >= 0 ? dirfd : AT_FDCWD, name, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    }
    free(o);
    return common;
}

enum fetch_gap cached_ref_rewritten(const struct inspection *in, bool listed, int dirfd,
                                    const char *path, const char *ref)
{
    bool reftable = in->known && in->reftable;
    int common = in->known ? openat(dirfd >= 0 ? dirfd : AT_FDCWD, in->common,
                                    O_RDONLY | O_DIRECTORY | O_CLOEXEC) :
                 ask_common(dirfd, path, &reftable);
    if (common < 0) /* Then the row is unknown anyway: the operation check asks the same. */
        return listed ? GAP_REWRITTEN : GAP_NONE;
    struct rewrites found = {0};
    rewrites_read(&found, listed, dirfd, path, common, reftable);
    enum fetch_gap gap = rewrites_has(&found, ref);
    rewrites_free(&found);
    close(common);
    return gap;
}
