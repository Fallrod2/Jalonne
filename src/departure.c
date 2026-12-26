#define _POSIX_C_SOURCE 200809L
#include "departure.h"
#include "alternates.h"
#include "links.h"
#include "modules.h"
#include "names.h"
#include "receipt.h"
#include "report.h"
#include "rewrites.h"
#include "shelf.h"
#include "snapshot.h"
#include <ctype.h>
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
 * needs that state to keep both together. JSON has it in the hint of that row. */
static void hint(struct report *r, enum state state, const char *text)
{
    if (r->row)
        r->row(r, state, NULL, text);
    else if (r->json)
        add_hint(r, text);
    else
        printf("         %s\n", text);
}

/* Git's warning names a ref file that it left out. A copy can be the only name of a commit. */
static void incomplete_hint(struct report *r, enum state state, const char *command)
{
    hint(r, state, command);
    hint(r, state, "Compare and keep a copy before you move anything out of .git");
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

/* Follows the staged row. A Git process failure is its own cause and gets no other advice. */
static void no_index_hint(struct report *r, const struct session *s)
{
    if (!s->head[0] || (s->staged < 0 ? s->scan <= 0 : !s->staged) || !index_missing(s->root))
        return;
    enum state state = s->staged < 0 ? UNKNOWN : WARNING;
    hint(r, state, "Do not commit, it would delete every file: Git has no index here, "
                   "as after a failed checkout");
    hint(r, state, "Save any file of your own elsewhere, then run " RESTORE_ALL);
}

/* Git output is capped at 1 MiB, so its list always holds fewer names. */
enum { MAX_ENTRIES = 100000, MAX_DEPTH = 64 };

struct ref_names {
    char **items;
    size_t count, visited;
    int top;
    char *missing; /* Room of CAP bytes for the files that are not listed, if wanted. */
    size_t missed;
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

/* Keep the name of a file that is not listed. False if nobody wants it or no list could
 * hold them all. */
static bool keep_missing(struct ref_names *b)
{
    size_t size = strlen(b->name) + 1;
    if (!b->missing || size > CAP - b->missed)
        return false;
    memcpy(b->missing + b->missed, b->name, size);
    b->missed += size;
    return true;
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
        return depth && (listed(b, &st) || keep_missing(b));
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

/* The same from the facts of a scan if it has them. shallow tells that Git said so. */
static int inspected_common(const struct inspection *in, struct output *o, const char *path,
                            int dirfd, bool *reftable, bool *complete, bool *shallow)
{
    if (!in->known) {
        int common = open_common(o, path, dirfd, reftable, complete);
        *shallow = common >= 0 && !strcmp(o->data, "true");
        return common;
    }
    git_forget_failure();
    *reftable = in->reftable;
    *complete = !in->shallow;
    *shallow = in->shallow;
    return openat(dirfd >= 0 ? dirfd : AT_FDCWD, in->common, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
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

bool ref_names_complete(char **names, size_t count, const char *root, int common,
                        bool reftable)
{
    struct ref_names b = {.items = names, .count = count};
    return refs_complete(&b, root, common, reftable);
}

/* Fill b with the names in a for-each-ref reply. Each follows these separators, and
 * ends at the next one or with its line. The caller frees the text and b->items. */
static char *read_names(struct ref_names *b, const struct output *o, const char *separators)
{
    size_t lines = 1;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    char *text = strdup(o->data);
    b->items = malloc(lines * sizeof *b->items);
    b->count = 0;
    for (char *p = text, *next; p && b->items && *p; p = next) {
        size_t n = strcspn(p, "\n");
        next = p + n + (p[n] == '\n');
        p[n] = 0;
        for (const char *s = separators; p && *s; s++)
            p = (p = strchr(p, *s)) ? p + 1 : NULL;
        if (!p)
            continue; /* The caller refuses this reply. */
        p[strcspn(p, " \t")] = 0;
        b->items[b->count++] = p;
    }
    return text;
}

/* Whether a later list has every file that an earlier one missed and that is still here. */
static bool missing_listed(struct ref_names *b, const char *root, int common)
{
    qsort(b->items, b->count, sizeof *b->items, compare_names);
    b->top = openat(common, root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    bool found = b->top >= 0;
    for (size_t i = 0; found && i < b->missed; i += strlen(b->missing + i) + 1) {
        struct stat st;
        strcpy(b->name, b->missing + i);
        found = fstatat(b->top, b->name, &st, AT_SYMLINK_NOFOLLOW) ? absent(b->top, b->name) :
                                                                    listed(b, &st);
    }
    if (b->top >= 0)
        close(b->top);
    return found;
}

/* original, unless NULL, receives whether the clone has refs of REWRITES_BELOW. They are
 * not in the reply. */
static int ask_refs(struct output *o, const char *path, int dirfd, const char *format,
                    const char *root, bool *original)
{
    int rc = DEPARTURE_GIT(o, dirfd, path, "for-each-ref", (char *)format,
                           original ? REWRITES_BELOW : (char *)root,
                           original ? (char *)root : NULL);
    if (original)
        *original = !rc && rewrites_cut(o);
    return rc;
}

/* List the refs below root in o, and tell whether none is missing. A ref created
 * after Git read them looks like one that Git cannot read, so ask once more before
 * that verdict. The caller then judges the later list, new refs included. */
static int list_refs(struct output *o, const char *path, int dirfd, const char *format,
                     const char *root, const char *separators, int common, bool reftable,
                     bool *complete, bool *original)
{
    int rc = ask_refs(o, path, dirfd, format, root, original);
    *complete = false;
    if (rc || o->warned || (o->len && o->data[o->len - 1] != '\n'))
        return rc;
    struct ref_names names = {.missing = malloc(CAP)};
    char *text = read_names(&names, o, separators);
    *complete = text && names.missing && refs_complete(&names, root, common, reftable);
    if (*complete && names.missed) {
        free(text);
        free(names.items);
        names.items = NULL;
        rc = ask_refs(o, path, dirfd, format, root, original);
        text = rc || o->warned || (o->len && o->data[o->len - 1] != '\n') ?
                   NULL : read_names(&names, o, separators);
        *complete = text && names.items && missing_listed(&names, root, common);
    }
    free(text);
    free(names.items);
    free(names.missing);
    return rc;
}

/* Ask which repository dir belongs to, from root. Git sets GIT_DIR for hooks and
 * aliases, and would then answer for the inspected repository whatever the folder.
 * Clear only what selects a repository, and only here. False if that failed. */
static bool folder_repository(struct output *o, int dirfd, const char *root, char *dir,
                              int *rc)
{
    static const char *const names[] = {"GIT_DIR", "GIT_COMMON_DIR"};
    enum { COUNT = sizeof names / sizeof *names };
    char *saved[COUNT] = {NULL};
    bool ready = true;
    for (size_t i = 0; i < COUNT; i++) {
        const char *value = getenv(names[i]);
        if (value)
            ready = (saved[i] = strdup(value)) && !unsetenv(names[i]) && ready;
    }
    if (ready)
        *rc = DEPARTURE_GIT(o, dirfd, root, "-C", dir, "rev-parse", "--path-format=absolute",
                            "--git-common-dir");
    for (size_t i = 0; i < COUNT; i++) {
        if (saved[i] && setenv(names[i], saved[i], 1))
            ready = false;
        free(saved[i]);
    }
    return ready;
}

/* A remote that is this very repository, or one of its worktrees, holds nothing
 * that another machine could fetch. An unreadable or encoded address counts as
 * this one: 1 if so, 0 if not, -1 if a query about a path did not finish. */
static int same_repository(struct output *o, struct remotes *places, const char *path,
                            const char *root, int dirfd, char *remote, bool *local)
{
    int place = remote_place(places, dirfd, path, root, remote);
    *local = place > 0;
    if (place != 1)
        return place != 0;
    if (served_remote(places, remote)) /* No folder to fetch from, so no closer look. */
        return 0;
    if (DEPARTURE_GIT(o, dirfd, path, "remote", "get-url", "--", remote) ||
        !o->len || o->data[o->len - 1] != '\n') {
        remotes_unfinished(places);
        return -1;
    }
    o->data[--o->len] = 0;
    bool file = !strncmp(o->data, "file://", 7);
    if (file && strchr(o->data, '%'))
        return 1;
    /* A plain folder inside this repository is no other copy either. */
    char *dir = strdup(o->data + (file ? 7 : 0)), *found = NULL;
    int rc = 0, same = !dir || !folder_repository(o, dirfd, root, dir, &rc) ? -1 : 0;
    if (!same && !rc)
        /* A cut line would differ from the whole one, like another repository. */
        same = !o->len || o->data[o->len - 1] != '\n' || !(found = strdup(o->data)) ||
               DEPARTURE_GIT(o, dirfd, path, "rev-parse", "--path-format=absolute",
                             "--git-common-dir") ||
               !o->len || o->data[o->len - 1] != '\n' ? -1 : !strcmp(o->data, found);
    else if (!same && git_last_failure() != GIT_COMPLETED)
        same = -1; /* An unfinished query proves no other copy. */
    if (same < 0)
        remotes_unfinished(places);
    free(found);
    free(dir);
    return same;
}

/* Refs that configured remotes fetch into, as --glob options, and those written by
 * a remote that is or may be this same repository, or is a path, or that a negative
 * refspec can leave outdated, as --exclude options. Git forgets the latter after each
 * glob, so GLOBS * (EXCLUDES + 1) options must fit the argument limit of git_run, and
 * their text that of the system. */
enum { GLOBS = 16, EXCLUDES = 100, EXCLUDE_BYTES = 16384 };
struct evidence {
    struct remotes places;
    char *globs[GLOBS];
    bool folder[GLOBS]; /* The remote is a path, which others may not reach. */
    size_t count;
    char *excludes[EXCLUDES];
    int writers[EXCLUDES]; /* Who writes these refs, or -1. See remote_place. */
    size_t excluded, bytes;
    bool read, known, nearby; /* One of the counted remotes is a path. */
    bool unjudged; /* Refs that do not count may come from another repository. */
    bool unaddressed; /* The same for remotes without any address. See all_judged. */
    bool frozen; /* Some refs do not count because no fetch updates them. */
    bool thawed; /* Count those for now. See maybe_frozen. */
    bool several; /* The match of the current branch covers several push addresses. */
    bool malformed; /* Git gave a commit list that is not made of whole lines. */
    bool unconfirmed; /* A second look for listed commits did not finish. */
    bool shallow; /* Set by recorded_commit. */
    struct rewrites rewrites; /* Read before choosing the cached refs that count. */
    bool advised; /* A row above already explains them. */
};

/* Too many excluded refs leave the evidence unknown. */
static void exclude(struct evidence *e, int place, const char *prefix, const char *ref,
                    const char *suffix)
{
    size_t size = sizeof "--exclude=" + strlen(prefix) + strlen(ref) + strlen(suffix);
    char *option = malloc(size);
    if (option)
        snprintf(option, size, "--exclude=%s%s%s", prefix, ref, suffix);
    for (size_t i = 0; option && i < e->excluded; i++)
        if (!strcmp(e->excludes[i], option)) {
            free(option);
            e->writers[i] = combined_place(e->writers[i], place);
            return;
        }
    if (!option || e->excluded == EXCLUDES || size > EXCLUDE_BYTES - e->bytes) {
        free(option);
        e->known = false;
        return;
    }
    e->bytes += size;
    e->writers[e->excluded] = place;
    e->excludes[e->excluded++] = option;
}

static void exclude_target(struct evidence *e, int place, const char *remote,
                           const char *ref)
{
    exclude(e, place, strncmp(ref, "refs/", 5) ? "refs/" : "", ref, "");
    /* The symbolic HEAD of a remote is no target of a narrower refspec. */
    size_t n = strlen(remote);
    if (strncmp(ref, "refs/remotes/", 13) || strncmp(ref + 13, remote, n) ||
        strcmp(ref + 13 + n, "/*"))
        exclude(e, place, "refs/remotes/", remote, "/HEAD");
}

static bool exclude_frozen(void *context, const char *ref)
{
    struct evidence *e = context;
    e->frozen = true;
    exclude(e, -1, "", ref, "");
    return e->known;
}

/* Whether Git lists this remote without any address, as when only a global fetch
 * setting names it. An address on several lines is listed twice. */
static bool no_address(const struct remotes *b, const char *remote)
{
    size_t length = strlen(remote), bare = 0;
    const char *next;
    for (const char *p = b->list->data; length && *p; p = next) {
        size_t n = strcspn(p, "\n");
        next = p + n + (p[n] == '\n');
        if (n <= length || strncmp(p, remote, length) || p[length] != '\t')
            continue;
        if (n > length + 1 || !p[n] || bare++)
            return false;
    }
    return bare;
}

/* Any other ref below refs/remotes can be hand-made or left by a removed remote.
 * Skipping one only hides evidence of publication. */
static void read_evidence(struct evidence *e, const char *path, const char *root, int dirfd)
{
    struct output *o = malloc(sizeof *o);
    e->read = true;
    e->known = o && remote_refspecs(&e->places, dirfd, path);
    for (size_t i = 0; e->known && i < e->places.spec_count; i++) {
        char *name = e->places.specs[i].name;
        const char *spec = e->places.specs[i].source, *ref = e->places.specs[i].ref;
        if (refspec_caches(spec, ref)) {
            int place = remote_place(&e->places, dirfd, path, root, name);
            if (place && !served_remote(&e->places, name))
                exclude_target(e, place, name, ref);
            if (place == -1 && no_address(&e->places, name))
                e->unaddressed = true;
            else
                e->unjudged |= place < 0;
            if (place && place != 1)
                continue;
        }
        bool local = false;
        if (e->count == GLOBS || strncmp(ref, "refs/remotes/", 13) || !ref[13])
            continue;
        int same = same_repository(o, &e->places, path, root, dirfd, name, &local);
        e->unjudged |= same < 0;
        if (same)
            continue;
        size_t size = strlen(ref) + sizeof "--glob=[]";
        char *glob = malloc(size);
        if (!glob) {
            e->known = false; /* Later refspecs can exclude refs. */
            break;
        }
        /* The brackets keep Git from treating a single ref as a directory. */
        if (strchr(ref, '*'))
            snprintf(glob, size, "--glob=%s", ref);
        else
            snprintf(glob, size, "--glob=%.*s[%s]", (int)strlen(ref) - 1, ref,
                     ref + strlen(ref) - 1);
        e->nearby |= local;
        e->folder[e->count] = local;
        e->globs[e->count++] = glob;
    }
    e->known = e->known && frozen_refs(&e->places, exclude_frozen, e);
    /* A cached branch that was rewritten here proves as little. */
    if (e->known && rewrites_any(&e->rewrites))
        exclude_frozen(e, e->rewrites.all ? "refs/remotes/*" : "refs/remotes/*/HEAD");
    for (size_t i = 0; e->known && i < e->rewrites.count; i++)
        exclude_frozen(e, e->rewrites.items[i]);
    /* These only refine the count of branches in a folder, so they come last and
     * reaching the limit does no harm. */
    for (size_t i = 0; e->known && i < e->places.spec_count; i++) {
        const struct refspec *spec = &e->places.specs[i];
        if (refspec_caches(spec->source, spec->ref) && served_remote(&e->places, spec->name))
            exclude_target(e, 1, spec->name, spec->ref);
        if (!e->known) {
            e->known = true;
            break;
        }
    }
    free(o);
}

/* Whether no cached ref exists that this refspec, or the HEAD of its remote, writes.
 * A pattern counts for its whole directory. */
static bool nothing_cached(struct evidence *e, struct output *o, const char *path,
                           int dirfd, int common, bool reftable, const struct refspec *spec)
{
    size_t size = strlen(spec->name) + strlen(spec->ref) + sizeof "refs/remotes//HEAD";
    char *below = malloc(size), *head = malloc(size), *item;
    struct ref_names names = {.items = &item};
    bool empty = false;
    if (below && head) {
        snprintf(head, size, "refs/remotes/%s/HEAD", spec->name);
        snprintf(below, size, "%s%s", strncmp(spec->ref, "refs/", 5) ? "refs/" : "", spec->ref);
        char *star = strchr(below, '*');
        if (star) {
            *star = 0;
            *strrchr(below, '/') = 0;
        }
        int rc = DEPARTURE_GIT(o, dirfd, path, "for-each-ref", "--count=1",
                               "--format=cached", below, head);
        if (rc)
            remotes_unfinished(&e->places);
        empty = !rc && !o->len && !o->warned && refs_complete(&names, below, common, reftable) &&
                refs_complete(&names, head, common, reftable);
    }
    free(below);
    free(head);
    return empty;
}

/* Whether every remote that could hold a commit was compared. One without an address
 * and without a cached ref cannot. Asks Git only about remotes without an address, and
 * once. Overwrites o. */
static bool all_judged(struct evidence *e, struct output *o, const char *path, int dirfd)
{
    if (e->unjudged || !e->unaddressed)
        return !e->unjudged;
    bool reftable = false, complete;
    int common = open_common(o, path, dirfd, &reftable, &complete), asked = 0;
    for (size_t i = 0; !e->unjudged && i < e->places.spec_count; i++) {
        const struct refspec *spec = &e->places.specs[i];
        if (refspec_caches(spec->source, spec->ref) && no_address(&e->places, spec->name))
            e->unjudged = common < 0 || ++asked > GLOBS ||
                          !nothing_cached(e, o, path, dirfd, common, reftable, spec);
    }
    if (common >= 0)
        close(common);
    e->unaddressed = false;
    return !e->unjudged;
}

static void evidence_free(struct evidence *e)
{
    for (size_t i = 0; i < e->count; i++)
        free(e->globs[i]);
    for (size_t i = 0; i < e->excluded; i++)
        free(e->excludes[i]);
    remotes_free(&e->places);
    rewrites_free(&e->rewrites);
}

/* Once, after the first row that a rewritten cached branch can have left unknown. */
static void rewrite_hint(struct report *r, struct evidence *e, enum state state)
{
    if (state != UNKNOWN || e->advised || !rewrites_any(&e->rewrites))
        return;
    if (e->rewrites.imported)
        hint(r, state, fetch_gap_hint(GAP_IMPORTED));
    if (e->rewrites.all || e->rewrites.count > e->rewrites.imported)
        hint(r, state, fetch_gap_hint(GAP_REWRITTEN));
    e->advised = true;
}

/* Whether a rev-list reply holds only complete lines, each with an object ID. A tip
 * lost from a cut list would look published. */
static bool whole_ids(const struct output *o)
{
    const char *p = o->data, *end = o->data + o->len;
    while (p < end) {
        size_t n = strspn(p, "0123456789abcdef");
        if ((n != 40 && n != 64) || p[n] != '\n')
            return false;
        p += n + 1;
    }
    return true;
}

/* Add the options that select the counted refs. */
static size_t cached_options(const struct evidence *e, bool hosted, char **args, size_t n)
{
    for (size_t i = 0; i < e->count; i++) {
        if (hosted && e->folder[i])
            continue;
        /* A glob can also match the refs of a remote named below this one. */
        for (size_t k = 0; k < e->excluded; k++)
            if (e->thawed ? e->writers[k] > 1 : hosted || e->writers[k] != 1)
                args[n++] = e->excludes[k];
        args[n++] = e->globs[i];
    }
    return n;
}

struct tag {
    const char *id;
    bool outside, cached; /* Listed, and then found on a counted ref after all. */
};

/* Tips of tags or branches sorted by ID, plus the rev-list line being read. */
struct tag_scan {
    struct tag *items;
    size_t count, length;
    bool confirming;
    char id[65];
};

/* The commits of the branches as they were listed before the tags. clear tells that no
 * other branch raised an alert. */
struct first_list {
    struct tag_scan tips;
    char *text;
    bool clear;
};

static int compare_tags(const void *a, const void *b)
{
    return strcmp(((const struct tag *)a)->id, ((const struct tag *)b)->id);
}

/* Mark every tip on a listed commit. Other commits need no memory. */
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
            *(scan->confirming ? &scan->items[low].cached : &scan->items[low].outside) = true;
    }
    return 0;
}

/* Git walks by commit date, so rev-list A --not B can list commits that B contains when
 * a clock was wrong. Look for the listed tips again from the n options in refs. This
 * walk excludes at most the parents of the only tip, and so nothing between a ref and
 * that tip. On any failure the tips stay outside, and later ones are not looked for. */
static void confirm_outside(struct evidence *e, struct tag_scan *scan, const char *path,
                            int dirfd, char *const *refs, size_t n)
{
    const char *only = NULL;
    bool several = false;
    for (size_t i = 0; i < scan->count; i++) {
        scan->items[i].cached = false;
        if (!scan->items[i].outside)
            continue;
        several |= only && strcmp(only, scan->items[i].id);
        only = scan->items[i].id;
    }
    if (!only || !n || e->unconfirmed)
        return;
    char *args[GLOBS * (EXCLUDES + 1) + 8] = {"-C", dirfd >= 0 ? "." : (char *)path, "rev-list"};
    char parents[65 + sizeof "^@"];
    size_t k = 3;
    for (size_t i = 0; i < n; i++)
        args[k++] = refs[i];
    if (!several) {
        snprintf(parents, sizeof parents, "%s^@", only);
        args[k++] = "--not";
        args[k++] = parents;
    }
    args[k] = "--";
    struct output *reply = malloc(sizeof *reply);
    scan->confirming = true;
    scan->length = 0;
    e->unconfirmed = !reply || git_stream(reply, dirfd, args, scan_outside, scan) ||
                     reply->warned || scan->length;
    scan->confirming = false;
    free(reply);
    for (size_t i = 0; e->unconfirmed && i < scan->count; i++)
        scan->items[i].cached = false;
}

/* Whether the refs selected by these options contain a commit that Git listed. */
static bool confirmed_cached(struct evidence *e, const char *path, int dirfd, const char *id,
                             char *const *refs, size_t n)
{
    struct tag tip = {.id = id, .outside = true};
    struct tag_scan scan = {.items = &tip, .count = 1};
    confirm_outside(e, &scan, path, dirfd, refs, n);
    return tip.cached;
}

/* Walk from exactly these tips, with rev-list --stdin in args, and mark those listed.
 * A ref can move after Git listed it. With --branches or --tags, a tip that no ref
 * holds any more would be absent, and so look published. warned is that of
 * unpublished_commits. */
static bool walk_tips(struct evidence *e, struct tag_scan *tips, struct output *reply,
                      int dirfd, char *const *args, bool *warned)
{
    char *lines = malloc(tips->count * sizeof tips->id + 1), *end = lines;
    for (size_t i = 0; i < tips->count; i++) {
        tips->items[i].outside = false;
        if (lines && (!i || strcmp(tips->items[i].id, tips->items[i - 1].id)))
            end += sprintf(end, "%s\n", tips->items[i].id);
    }
    tips->length = 0;
    *warned = false;
    bool answered = end != lines;
    size_t sent;
    for (char *p = lines; answered && p < end; p += sent) {
        answered = !git_feed(reply, dirfd, args, p, (size_t)(end - p), &sent, scan_outside,
                             tips);
        bool malformed = answered ? tips->length > 0 : git_last_failure() == GIT_REFUSED;
        e->malformed |= malformed;
        *warned = malformed || (answered && reply->warned);
        answered = answered && !*warned;
    }
    free(lines);
    return answered;
}

/* Commits of tips, or at most one of head if tips is NULL, that no
 * cached remote branch contains. NULL when that cannot be established. A tip
 * absent from the list is published, so stay in path: from the root, Git could
 * discover and list another repository. hosted leaves out the remotes that are a
 * path. warned tells that Git skipped something, such as a branch it cannot read,
 * which would then look published, or that its reply is malformed. A tip, or head,
 * that is on a counted ref after all is not in the list. */
static struct output *unpublished_commits(struct evidence *e, const char *path,
                                          int dirfd, bool hosted, const char *head,
                                          struct tag_scan *tips, bool *warned)
{
    struct output *list = e->known ? malloc(sizeof *list) : NULL;
    char *args[GLOBS * (EXCLUDES + 1) + 8];
    size_t n = 0;
    if (!list)
        return NULL;
    if (dirfd < 0) {
        args[n++] = "-C";
        args[n++] = (char *)path;
    }
    args[n++] = "rev-list";
    if (!tips)
        args[n++] = "-1";
    args[n++] = tips ? "--stdin" : (char *)head;
    args[n++] = "--not";
    char **refs = args + n;
    n = cached_options(e, hosted, args, n);
    size_t count = (size_t)(args + n - refs);
    args[n++] = "--";
    args[n] = NULL;
    if (tips) {
        if (!walk_tips(e, tips, list, dirfd, args, warned)) {
            free(list);
            return NULL;
        }
        confirm_outside(e, tips, path, dirfd, refs, count);
        list->len = 0;
        for (size_t i = 0; i < tips->count; i++) /* Shorter than the ref list of Git. */
            if (tips->items[i].outside && !tips->items[i].cached &&
                (!i || strcmp(tips->items[i].id, tips->items[i - 1].id)))
                list->len += (size_t)sprintf(list->data + list->len, "%s\n", tips->items[i].id);
        list->data[list->len] = 0;
        return list;
    }
    bool answered = !(dirfd < 0 ? git_run(list, args) : git_run_at(list, dirfd, args));
    bool malformed = answered && !whole_ids(list);
    e->malformed |= malformed;
    *warned = answered && (list->warned || malformed);
    if (!answered || *warned) {
        free(list);
        return NULL;
    }
    if (list->len && confirmed_cached(e, path, dirfd, head, refs, count))
        list->data[list->len = 0] = 0;
    return list;
}

/* Whether refs that no fetch updates contain, or may contain, a commit that no counted
 * ref does. They prove neither that it is published nor that it is not. Needs Git only
 * in a clone with such refs. */
static bool maybe_frozen(struct evidence *e, const char *path, int dirfd, const char *id)
{
    if (!e->frozen)
        return false;
    bool warned;
    e->thawed = true;
    struct output *list = unpublished_commits(e, path, dirfd, false, id, NULL, &warned);
    e->thawed = false;
    bool absent = list && list->len && !e->unconfirmed;
    free(list);
    return !absent;
}

/* Collect the commits from the branch list, before it is split. text receives their
 * storage. rev-list never prints the ID of another object, which would look published.
 * Without memory there are none, and then no branch is compared. */
static void branch_tips(struct tag_scan *tips, char **text, const char *list, size_t lines)
{
    *text = strdup(list);
    tips->items = malloc((lines + 1) * sizeof *tips->items);
    if (!*text || !tips->items)
        return;
    for (char *p = *text, *next; p && tips->count <= lines; p = next) {
        if ((next = strchr(p, '\n')))
            *next++ = 0;
        for (int field = 0; p && field < 3; field++)
            p = (p = strchr(p, '\t')) ? p + 1 : NULL;
        char *end = p ? strchr(p, '\t') : NULL;
        if (!end || strcmp(strrchr(end, '\t'), "\tcommit"))
            continue;
        *end = 0;
        if (valid_oid(p))
            tips->items[tips->count++] = (struct tag){.id = p};
    }
    qsort(tips->items, tips->count, sizeof *tips->items, compare_tags);
}

/* List the local branches, each with the type of its object. Git gives no type of a
 * missing or damaged object and refuses the whole list. Then every line says commit,
 * and the later comparison fails for such a branch alone. */
static int list_branches(struct output *o, const char *path, int dirfd, int common,
                         bool reftable, bool *complete, struct rewrites *rewrites)
{
    bool original = false;
#define BRANCH_FIELDS "--format=%(HEAD)%09%(upstream)" REWRITES_MARK "%09%(upstream:trackshort)%09" \
                      "%(objectname)%09%(refname:lstrip=2)%09%(upstream:remotename)%09"
    int rc = list_refs(o, path, dirfd, BRANCH_FIELDS "%(objecttype)", "refs/heads", "\t\t\t\t",
                       common, reftable, complete, &original);
    if (rc && git_last_failure() == GIT_COMPLETED)
        rc = list_refs(o, path, dirfd, BRANCH_FIELDS "commit", "refs/heads", "\t\t\t\t", common,
                       reftable, complete, &original);
    if (!rc)
        rewrites_read(rewrites, original, dirfd, path, common, reftable);
    return rc;
}

#define NEVER_CACHED "remote configured, but no cached remote branch for the current branch"

#define UPSTREAM_GONE "cached upstream is gone, the branch may have been merged and deleted"

/* Whether the cached ref of a configured upstream is gone. The clone of an empty
 * server also has an upstream without a cached ref, but no other cached branch of
 * that remote. Only exit 2 of show-ref proves absence. seen names a remote already
 * found to have one, or NULL, so that many branches need one Git call each. */
enum upstream_ref { REF_FAILED, REF_CACHED, REF_GONE, REF_NEVER_CACHED };

static enum upstream_ref upstream_ref(struct output *o, const char *path, int dirfd,
                                      char *upstream, const char *remote,
                                      const char **seen)
{
    int rc = DEPARTURE_GIT(o, dirfd, path, "show-ref", "--exists", upstream);
    if (rc != 2)
        return rc ? REF_FAILED : REF_CACHED;
    if (*seen && !strcmp(*seen, remote))
        return REF_GONE;
    size_t size = strlen(remote) + sizeof "refs/remotes//";
    char *pattern = malloc(size);
    if (!pattern)
        return REF_FAILED;
    snprintf(pattern, size, "refs/remotes/%s/", remote);
    rc = DEPARTURE_GIT(o, dirfd, path, "for-each-ref", "--count=1", "--format=cached", pattern);
    free(pattern);
    if (rc || !o->len)
        return rc ? REF_FAILED : REF_NEVER_CACHED;
    *seen = remote;
    return REF_GONE;
}

/* Every cached ref in one Git reply, so that many gone upstreams need one call. */
struct cached_refs {
    struct output *list;
    struct ref_names names; /* Sorted. */
    bool read, usable; /* usable: absence from names means something. */
    bool failed; /* Git did not answer, so do not ask it once per branch either. */
};

static void read_cached(struct cached_refs *c, const char *path, int dirfd)
{
    char below[] = "refs/remotes/";
    c->read = true;
    if (!(c->list = malloc(sizeof *c->list)))
        return;
    if (DEPARTURE_GIT(c->list, dirfd, path, "for-each-ref", "--format=%(refname)", below)) {
        c->failed = git_last_failure() != GIT_OUTPUT_LIMIT;
        return;
    }
    /* A warning can stand for an omitted ref, a cut line for several. */
    size_t length = c->list->len, lines = 0;
    if (c->list->warned || strlen(c->list->data) != length ||
        (length && c->list->data[length - 1] != '\n'))
        return;
    for (const char *p = c->list->data; (p = strchr(p, '\n')); p++)
        lines++;
    if (!(c->names.items = malloc((lines + 1) * sizeof *c->names.items)))
        return;
    char *save = NULL;
    for (char *p = strtok_r(c->list->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        if (strncmp(p, below, sizeof below - 1))
            return;
        c->names.items[c->names.count++] = p;
    }
    qsort(c->names.items, c->names.count, sizeof *c->names.items, compare_names);
    c->usable = true;
}

/* The answer of upstream_ref from that list, or REF_FAILED if only Git can tell. Git
 * can omit a loose ref that it cannot read, so its file must be absent too. */
static enum upstream_ref listed_upstream(const struct cached_refs *c, int common,
                                         bool reftable, char *upstream, const char *remote)
{
    enum { BELOW = sizeof "refs/remotes/" - 1 };
    struct stat st;
    if (!c->usable || common < 0 || strncmp(upstream, "refs/remotes/", BELOW) ||
        bsearch(&upstream, c->names.items, c->names.count, sizeof upstream, compare_names) ||
        (!reftable && (!fstatat(common, upstream, &st, AT_SYMLINK_NOFOLLOW) ||
                       errno != ENOENT)))
        return REF_FAILED;
    /* Any other cached branch of this remote? */
    size_t n = strlen(remote), low = 0, high = c->names.count;
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        const char *ref = c->names.items[middle] + BELOW;
        int order = strncmp(ref, remote, n);
        if (!order)
            order = (unsigned char)ref[n] - '/';
        if (!order)
            return REF_GONE;
        if (order < 0)
            low = middle + 1;
        else
            high = middle;
    }
    return REF_NEVER_CACHED;
}

static const char not_a_branch[] =
    "upstream is not a branch on the server, it may be a pull or merge request";
#define REQUEST_HINT \
    "Do not push a pull or merge request that you only reviewed. To compare it, run git config " \
    "--add remote.REMOTE.fetch '+refs/pull/*/head:refs/remotes/REMOTE/pr/*', then git fetch " \
    "REMOTE. GitLab uses refs/merge-requests/*/head. Delete the branch after the review"

/* Value patterns for git config, where ! selects the values that do not match. With the
 * second, names has a line branch.NAME.merge for each upstream that is no branch of a
 * server. A name without refs/, as written by hand, is a branch for git pull. */
#define NOT_HEADS "!^refs/heads/"
#define SERVER_REFS "!^(refs/(heads|remotes)/|[^r]|r[^e]|re[^f]|ref[^s]|refs[^/]|.{0,4}$)"
static bool follows_request(const char *names, const char *branch, const char *upstream)
{
    size_t n = strlen(branch);
    if (*upstream && strncmp(upstream, "refs/remotes/", 13))
        return false; /* Git reports a ref of this repository. */
    for (const char *p = names; *p; p += strcspn(p, "\n"), p += *p == '\n')
        if (!strncmp(p, "branch.", 7) && !strncmp(p + 7, branch, n) &&
            !strncmp(p + 7 + n, ".merge\n", 7))
            return true;
    return false;
}

/* Say why the current branch has no usable cached upstream, from configuration
 * and cached refs only. They cannot show what a server holds. gap tells whether the
 * fetch settings leave its upstream out, and already does for a cached one. */
static const char *unpushed(const char *path, int dirfd, const char *branch, char *upstream,
                            const char *remote, struct remotes *places, enum fetch_gap *gap)
{
    static const char unusable[] = "no usable cached remote upstream";
    static const char unread[] = "cannot read remotes or cached remote branches";
    const char *result = unread;
    size_t size = strlen(branch) + sizeof "refs/remotes/**/";
    char *pattern = malloc(size);
    struct output *o = malloc(sizeof *o);
    if (!pattern || !o)
        goto done;
    /* Names only: an address can hold credentials. */
    int rc = DEPARTURE_GIT(o, dirfd, path, "config", "--name-only", "--get-regexp",
                           "^(remote\\..*\\.(push)?url|branch\\..*\\.merge)$", NOT_HEADS);
    if (!rc && (!o->len || o->data[o->len - 1] != '\n'))
        goto done; /* Git exits 1 when there is none. */
    bool request = !rc && follows_request(o->data, branch, upstream);
    if (!rc && !request && strncmp(o->data, "remote.", 7) && !strstr(o->data, "\nremote."))
        rc = 1;
    if (rc == 1)
        result = "no remote configured";
    if (rc)
        goto done;
    if (*gap || (strncmp(upstream, "refs/remotes/", 13) &&
                 (*gap = upstream_gap(places, dirfd, path, branch)))) {
        result = *gap == GAP_UNREAD ? unread :
                 *gap == GAP_EXCLUDED ? "this branch is left out by the fetch settings, "
                                        "its cached copy can be out of date" :
                 *gap >= GAP_OUTSIDE ? "this clone keeps no cached copy of this branch, its "
                                       "fetch settings write nothing below refs/remotes" :
                 "this clone keeps no cached copy of this branch, its fetch settings leave it out";
        goto done;
    }
    /* A configured upstream can have another name. */
    if (*upstream && strncmp(upstream, "refs/heads/", 11)) {
        const char *seen = NULL;
        enum upstream_ref ref = upstream_ref(o, path, dirfd, upstream, remote, &seen);
        if (ref != REF_NEVER_CACHED) {
            result = ref == REF_GONE ? UPSTREAM_GONE : ref == REF_CACHED ? unusable : result;
            goto done;
        }
    }
    if (request) {
        /* The first query also had to list addresses, so its pattern was wider. */
        rc = DEPARTURE_GIT(o, dirfd, path, "config", "--name-only", "--get-regexp",
                           "^branch\\..*\\.merge$", SERVER_REFS);
        if (!rc && follows_request(o->data, branch, upstream))
            result = not_a_branch;
        if ((rc && rc != 1) || result == not_a_branch ||
            (!rc && (!o->len || o->data[o->len - 1] != '\n')))
            goto done;
    }
    /* The same name under any remote may come from an earlier push. */
    snprintf(pattern, size, "refs/remotes/**/%s", branch);
    if (!DEPARTURE_GIT(o, dirfd, path, "for-each-ref", "--count=1", "--format=cached", pattern) &&
        !o->warned)
        result = o->len ? unusable : NEVER_CACHED;
done:
    free(pattern);
    free(o);
    return result == unread ? git_problem(unread) : result;
}

/* Say what else holds the commit of a detached HEAD. Without complete evidence, or
 * during an operation that moves HEAD itself, claim nothing. The number of Git calls
 * does not follow the branches. Overwrites o. listed tells that no branch is
 * missing. published and unsaved tell where the commit was, or was not, found. */
static const char *detached(struct output *o, const struct session *s, const char *path,
                            int dirfd, bool listed, struct evidence *evidence,
                            bool *published, bool *unsaved)
{
    static const char neutral[] = "detached HEAD";
    struct operation op;
    if (pending_operation(&op, o, dirfd) || !op.kind || operation_pending(&op))
        return git_problem(neutral);
    if (!evidence->read)
        read_evidence(evidence, path, s->root, dirfd);
    bool warned;
    struct output *list = unpublished_commits(evidence, path, dirfd, false, s->head, NULL,
                                              &warned);
    *published = list && !list->len;
    /* A remote that was not compared or not counted could hold the commit. */
    bool certain = list && list->len && !evidence->unconfirmed && listed &&
                   evidence->count < GLOBS && all_judged(evidence, o, path, dirfd) &&
                   !maybe_frozen(evidence, path, dirfd, s->head);
    free(list);
    if (*published)
        return "detached HEAD, commits on a cached remote branch";
    static char *const kinds[] = {"--branches", "--tags"};
    static const char *const found[] = {
        "detached HEAD, commits on a local branch but no cached remote branch",
        "detached HEAD, commits on a local tag but no branch",
    };
    for (size_t i = 0; certain && i < 2; i++) {
        certain = !DEPARTURE_GIT(o, dirfd, path, "rev-list", "-1", (char *)s->head, "--not",
                                 kinds[i], "--");
        *unsaved = certain && i;
        if (certain && (!o->len || confirmed_cached(evidence, path, dirfd, s->head,
                                                    &kinds[i], 1)))
            return found[i];
        certain = certain && !o->warned && !evidence->unconfirmed;
    }
    *unsaved = certain;
    return certain ? "detached HEAD, commits on no branch" :
           evidence->places.cause ? evidence->places.cause : git_problem(neutral);
}

/* What to add about the remote behind the current branch: nothing, that its
 * upstream is a path or has no readable address, or that a remote which can hold
 * its commits is a path. */
enum remote_note { NO_NOTE, UPSTREAM_PATH, UPSTREAM_UNREADABLE, LOCAL_PATH };

static enum remote_note branches(struct report *r, struct output *o, const struct session *s,
                     const char *path, int dirfd, bool damaged, bool complete,
                     int common, bool reftable, struct evidence *evidence,
                     struct first_list *first)
{
    /* Tab and LF cannot occur in ref names. Never print refs or remote URLs. */
    bool all_listed;
    if (list_branches(o, path, dirfd, common, reftable, &all_listed, &evidence->rewrites)) {
        check(r, "branches", UNKNOWN, git_problem("cannot inspect cached tracking refs"));
        return NO_NOTE;
    }
    size_t lines = 0;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    struct ref_names names = {.items = malloc((lines + 1) * sizeof *names.items)};
    struct tag_scan *tips = &first->tips;
    branch_tips(tips, &first->text, o->data, lines);
    const char *current = NULL, *seen = NULL;
    struct cached_refs cached = {0};
    enum state status = UNKNOWN;
    int missing = 0, ahead = 0, behind = 0, other = 0, elsewhere = 0, circular = 0;
    int folders = 0, unreadable = 0, gone = 0, unfetched = 0, requests = 0, odd = 0;
    int rewritten = 0, imported = 0;
    enum fetch_gap gap = GAP_NONE;
    bool other_gaps[GAP_COUNT] = {false};
    struct output *unpublished = NULL, *unhosted = NULL, *reply = NULL;
    struct output *merges = NULL; /* For follows_request, read once when a branch needs it. */
    bool failed = false, warned = false, compared = false, unjudged = false, cut = !complete;
    bool skipped = false; /* Git warned while it compared with the hosted remotes. */
    enum remote_note note = NO_NOTE;
    /* Why the commits could not be compared, for all, other and local-path branches. */
    const char *cause = NULL, *doubt = NULL, *unhosted_cause = NULL;
    const char *lost = NULL; /* Why a look for a gone upstream did not finish. */
    char named[128];
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        char *sep = strchr(p, '\t');
        char *track = sep ? strchr(sep + 1, '\t') : NULL;
        char *tip = track ? strchr(track + 1, '\t') : NULL;
        char *name = tip ? strchr(tip + 1, '\t') : NULL;
        char *source = name ? strchr(name + 1, '\t') : NULL;
        char *type = source ? strchr(source + 1, '\t') : NULL;
        if (name)
            *name++ = 0;
        if (!type || sep != p + 1 || (*p != '*' && *p != ' ') || !valid_oid(tip + 1)) {
            check(r, "branches", UNKNOWN, "unexpected Git reply");
            free(names.items);
            goto done;
        }
        *track++ = 0;
        *tip++ = 0;
        *source++ = 0;
        *type++ = 0;
        if (names.items)
            names.items[names.count++] = name;
        if (strcmp(type, "commit")) {
            if (*p == '*')
                current = "branch does not name a commit";
            else
                other++, odd++;
            continue;
        }
        if (!strcmp(name, "HEAD")) /* Git gives the upstream of the current branch. */
            sep[1] = *track = *source = 0;
        bool remote = !strncmp(sep + 1, "refs/remotes/", 13);
        /* A cached ref that no fetch updates proves nothing, whatever it holds. Git
         * versions differ on whether they report such an upstream. */
        enum fetch_gap stale = upstream_exclusion(&evidence->places, dirfd, path, name,
                                                  sep + 1);
        if (!stale && remote)
            stale = rewrites_has(&evidence->rewrites, sep + 1);
        remote = remote && !stale;
        bool equal = remote && !strcmp(track, "=");
        bool local = remote && (!strcmp(track, ">") || !strcmp(track, "<>"));
        bool older = remote && !strcmp(track, "<");
        int place = equal ?
            cached_ref_place(&evidence->places, dirfd, path, s->root, source, sep + 1) :
            remote && *p == '*' ?
            remote_place(&evidence->places, dirfd, path, s->root, source) : 0;
        /* A match with a cache of this same repository proves nothing. */
        bool own = equal && place > 1;
        equal = equal && !own;
        unjudged |= *p != '*' && equal && place < -1;
        bool published = false;
        bool review = *p != '*' && equal && place; /* Safe only in a folder? */
        if (!evidence->read && complete && ((!equal && !older && !stale) || review))
            read_evidence(evidence, path, s->root, dirfd);
        if (!equal && !older && !stale) {
            if (!unpublished && complete && evidence->read && !failed) {
                failed = !(unpublished = unpublished_commits(evidence, path, dirfd, false,
                                                             NULL, tips, &warned));
                /* Before another Git call replaces it. */
                if (failed && evidence->known)
                    cause = git_problem(evidence->malformed ? "unexpected Git reply" : NULL);
            }
            published = unpublished && !strstr(unpublished->data, tip);
        }
        /* A diverged branch still lacks commits from its upstream. */
        bool diverged = published && local && *track == '<';
        if (diverged) {
            local = published = false;
            older = true;
        }
        bool uncompared = !equal && !older && !published && !own;
        if (!cause)
            cause = evidence->places.cause;
        if (*p != '*') {
            other++;
            if (uncompared || (equal && place < -1))
                doubt = cause;
            review |= published && evidence->nearby;
            if (review && complete && !compared) {
                unhosted = unpublished_commits(evidence, path, dirfd, true, NULL, tips,
                                               &warned);
                skipped = warned;
                compared = true;
                if (!unhosted)
                    unhosted_cause = evidence->known ? git_problem(NULL) : cause;
            }
            /* A push address alone adds a notice, never a doubt. */
            unjudged |= review && skipped &&
                        !(equal && place == 1 && served_ref(&evidence->places, source, sep + 1));
            if (review && (!unhosted || strstr(unhosted->data, tip))) {
                folders += !equal || place > 0;
                unreadable += equal && place < 0;
            }
            if (published) {
                elsewhere++;
                continue;
            }
            ahead += local;
            behind += older;
            circular += own;
            if (equal || local || older || own)
                continue;
            /* A gone upstream proves neither a merge nor that later commits arrived,
             * so it only changes the text. Git gives no relation to an absent ref.
             * There can be many such branches, so do not ask a stalled Git again. */
            enum upstream_ref ref = REF_FAILED;
            if (!lost && !stale && sep[1] && !*track && strncmp(sep + 1, "refs/heads/", 11) &&
                (reply || (reply = malloc(sizeof *reply)))) {
                if (!cached.read) {
                    read_cached(&cached, path, dirfd);
                    if (cached.failed)
                        lost = git_problem(NULL);
                }
                ref = listed_upstream(&cached, common, reftable, sep + 1, source);
                if (ref == REF_FAILED && !cached.failed) {
                    ref = upstream_ref(reply, path, dirfd, sep + 1, source, &seen);
                    if (ref == REF_FAILED)
                        lost = git_problem(NULL);
                }
            }
            /* Git reports none below refs/remotes that the fetch settings leave out. */
            enum fetch_gap left_out = stale ? stale :
                                      lost || !strncmp(sep + 1, "refs/remotes/", 13) ? GAP_NONE :
                                      upstream_gap(&evidence->places, dirfd, path, name);
            if (left_out == GAP_UNREAD)
                lost = evidence->places.cause;
            if (left_out == GAP_REWRITTEN)
                rewritten++;
            else if (left_out == GAP_IMPORTED)
                imported++;
            else if (left_out > GAP_NONE) {
                unfetched++;
                other_gaps[left_out] = true;
            } else if (ref == REF_GONE)
                gone++;
            else {
                if (!lost && !merges && strncmp(sep + 1, "refs/heads/", 11) &&
                    (merges = malloc(sizeof *merges))) {
                    int rc = DEPARTURE_GIT(merges, dirfd, path, "config", "--name-only",
                                           "--get-regexp", "^branch\\..*\\.merge$", SERVER_REFS);
                    if (!rc && (!merges->len || merges->data[merges->len - 1] != '\n'))
                        rc = -1;
                    if (rc) /* Git exits 1 when there is none. */
                        *merges->data = 0;
                    if (rc && rc != 1)
                        lost = git_problem("cannot read the branch settings");
                }
                if (merges && follows_request(merges->data, name, sep + 1))
                    requests++;
                else
                    missing++;
            }
            continue;
        }
        if (published || diverged)
            note = evidence->nearby ? LOCAL_PATH : NO_NOTE;
        else if (equal || local || older || own)
            note = place < 0 ? UPSTREAM_UNREADABLE : place ? UPSTREAM_PATH : NO_NOTE;
        if (equal) {
            current = "matches cached upstream";
            status = PASS;
            evidence->several = several_push_addresses(&evidence->places, source) > 0;
        } else if (published) {
            current = "commits on a cached remote branch";
            status = PASS;
        } else if (own) {
            current = "matches only this same repository, commits may exist nowhere else";
            status = WARNING;
            cut = false; /* The tips are equal. */
        } else if (uncompared && failed && evidence->malformed) {
            current = cause; /* The commits may be anywhere. */
        } else if (local) {
            current = !strcmp(track, ">") ? "ahead of cached upstream" :
                                            "diverged from cached upstream";
            status = WARNING;
            if (cause) {
                snprintf(named, sizeof named, "%s, %s", current, cause);
                current = named;
            }
        } else if (older) {
            current = diverged ? "behind upstream, local commits on a cached remote branch" :
                                 "behind cached upstream";
            status = WARNING;
        } else {
            gap = stale;
            current = gap == GAP_REWRITTEN ? "cached upstream may be only a local rewrite by "
                                             "git filter-branch" :
                      gap == GAP_IMPORTED ?
                          "cached upstream updated by fast-import, server state unknown" :
                      cause ? cause : unpushed(path, dirfd, name, sep + 1, source,
                                               &evidence->places, &gap);
        }
    }
    /* A cut history can hide a merge base, so only unequal tips are certain. */
    if (cut && status == WARNING)
        current = "differs from cached upstream, history may be incomplete";
    all_listed = all_listed && names.items;
    /* Only a complete list shows that HEAD names no branch of its own. */
    size_t variants = 0;
    for (size_t i = 0; !current && all_listed && i < names.count; i++)
        variants += case_variant(names.items[i], s->branch);
    bool published = false, unsaved = false;
    if (!current && !damaged && complete && s->head[0] && !s->branch[0])
        current = detached(o, s, path, dirfd, all_listed, evidence, &published, &unsaved);
    if (published && evidence->nearby)
        note = LOCAL_PATH;
    if (!current)
        current = damaged ? "commit unavailable" :
                  variants == 1 ? CASE_DIFFERS :
                  !s->head[0] ? "no local commit" :
                  !s->branch[0] ? "detached HEAD" : "branch unavailable";
    /* Git can omit damaged refs from a successful list. Never pass on absence. */
    enum state clear = damaged ? UNKNOWN : PASS;
    check(r, "current_branch", status == PASS ? clear : status, current);
    if (gap > GAP_NONE && gap != GAP_REWRITTEN && gap != GAP_IMPORTED)
        hint(r, status, fetch_gap_hint(gap));
    rewrite_hint(r, evidence, status);
    if (current == not_a_branch)
        hint(r, status, REQUEST_HINT);
    if (unsaved)
        hint(r, status, "Keep them with git switch -c NAME before you switch to another branch");
    free(names.items);
    char summary[512];
    int n = !complete && (ahead || behind) ?
        snprintf(summary, sizeof summary,
                 "%d total, %d differ with relation unknown, %d without cached upstream",
                 other, ahead + behind, missing) :
        snprintf(summary, sizeof summary,
                 "%d total, %d ahead or divergent, %d behind, %d without cached upstream",
                 other, ahead, behind, missing);
    if (gone && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d whose cached upstream is gone", gone);
    if (requests && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d whose upstream is not a branch on the server", requests);
    if (unfetched && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d left out by the fetch settings of this clone", unfetched);
    if (rewritten && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d whose cached upstream may be only a local rewrite", rewritten);
    if (imported && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d whose cached upstream was updated by fast-import", imported);
    if (odd && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d not naming a commit", odd);
    if (elsewhere && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d on a cached remote branch", elsewhere);
    if (circular && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n,
                      ", %d matching only this same repository", circular);
    if (unjudged && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n, ", remotes not compared");
    if (!doubt)
        doubt = lost;
    if (doubt && n > 0 && (size_t)n < sizeof summary)
        n += snprintf(summary + n, sizeof summary - (size_t)n, ", %s", doubt);
    if (!all_listed && n > 0 && (size_t)n < sizeof summary)
        snprintf(summary + n, sizeof summary - (size_t)n, ", list incomplete");
    status = missing || gone || unfetched || rewritten || imported || requests || odd ||
             !all_listed || unjudged ||
             (doubt && evidence->malformed) ? UNKNOWN :
             ahead || behind || circular ? WARNING : clear;
    first->clear = status == PASS;
    check(r, "other_branches", status, summary);
    for (int i = GAP_NONE + 1; i < GAP_COUNT; i++)
        if (other_gaps[i] && i != (int)gap)
            hint(r, status, fetch_gap_hint(i));
    if (requests && current != not_a_branch)
        hint(r, status, REQUEST_HINT);
    rewrite_hint(r, evidence, status);
    if (missing || gone || unfetched || requests || ahead || behind || circular || !all_listed ||
        unjudged)
        hint(r, status, "Review individual branches with git branch -vv");
    if (!all_listed)
        incomplete_hint(r, status, "Run git branch: a warning there can name a file in .git");
    if (odd)
        hint(r, status, "Find the type of each branch object with git for-each-ref refs/heads");
    /* A path can be a network share, so this never changes the verdict. */
    if (folders || unreadable) {
        n = !folders ? 0 : snprintf(summary, sizeof summary,
            "%d only on a local path, commits may exist only on this machine", folders);
        if (unreadable && n >= 0)
            snprintf(summary + n, sizeof summary - (size_t)n,
                     "%s%d with an unreadable upstream address", n ? ", " : "", unreadable);
        if (!unhosted_cause && unreadable)
            unhosted_cause = evidence->places.cause;
        check(r, "other_remotes", SKIPPED, unhosted_cause ? unhosted_cause : summary);
    }
done:
    free(unpublished);
    free(unhosted);
    free(reply);
    free(merges);
    free(cached.list);
    free(cached.names.items);
    return note;
}

/* Git lists in the shallow file the commits where a remote cut the history it sent. A
 * commit made here is never added. Fill cuts with them, sorted, in text. False if they
 * cannot be read or there is none. */
static bool read_cuts(struct output *o, int dirfd, struct tag_scan *cuts, char **text)
{
    enum { LIST_LIMIT = 1 << 20 };
    bool reftable, complete;
    int common = open_common(o, ".", dirfd, &reftable, &complete);
    int fd = common < 0 ? -1 :
             openat(common, "shallow", O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (common >= 0)
        close(common);
    struct stat st;
    FILE *list = fd >= 0 && !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size <= LIST_LIMIT ?
                 fdopen(fd, "r") : NULL;
    if (!list) {
        if (fd >= 0)
            close(fd);
        return false;
    }
    *text = malloc(LIST_LIMIT + 1);
    cuts->items = malloc((LIST_LIMIT / 41 + 1) * sizeof *cuts->items);
    size_t len = *text && cuts->items ? fread(*text, 1, LIST_LIMIT, list) : 0;
    bool valid = len && !ferror(list);
    fclose(list);
    if (!valid)
        return false;
    (*text)[len] = 0;
    for (char *p = *text, *end; valid && *p; p = end + 1) {
        if ((valid = (end = strchr(p, '\n')) != NULL)) {
            *end = 0;
            if ((valid = valid_oid(p)))
                cuts->items[cuts->count++] = (struct tag){.id = p};
        }
    }
    if (valid)
        qsort(cuts->items, cuts->count, sizeof *cuts->items, compare_tags);
    return valid;
}

/* The part of an address after the name and password, which Git leaves out of a log.
 * prefix receives the length of the scheme before them, or 0. */
static const char *without_user(const char *url, size_t *prefix)
{
    const char *at = strchr(url, '@'), *scheme = strstr(url, "://");
    *prefix = 0;
    if (!at || local_url(url) || (!scheme && !strchr(at, ':')))
        return url;
    if (!scheme)
        return at + 1;
    const char *slash = strchr(scheme + 3, '/');
    if (at < scheme || (slash && slash < at))
        return url;
    *prefix = (size_t)(scheme + 3 - url);
    return at + 1;
}

/* Whether a remote that counts still has the address that the submodule was cloned from,
 * and id came with that clone: it is the commit cloned, or the first one checked out
 * afterwards, as git submodule update does. Nothing records the address of a later
 * fetch for long, so any other commit may come from an address used in between. */
static bool sent_by_remote(const struct evidence *e, struct output *o, int dirfd,
                           const char *id)
{
    static const char cloned[] = "clone: from ", moved[] = "checkout: ";
    size_t width = strlen(id);
    if (GIT_AT(o, dirfd, "log", "-g", "--no-show-signature", "--no-patch",
               "--format=%H %gs", "HEAD", "--") || !o->len || o->data[o->len - 1] != '\n' ||
        strlen(o->data) != o->len)
        return false;
    o->data[o->len - 1] = 0;
    char *first = strrchr(o->data, '\n'), *second = NULL;
    if (first) {
        *first++ = 0;
        second = strrchr(o->data, '\n');
        second = second ? second + 1 : o->data;
    } else
        first = o->data;
    if (strlen(first) <= width + 1 || strncmp(first + width + 1, cloned, sizeof cloned - 1) ||
        (strncmp(first, id, width) &&
         (!second || strncmp(second, id, width) || second[width] != ' ' ||
          strncmp(second + width + 1, moved, sizeof moved - 1))))
        return false;
    char *address = strdup(first + width + sizeof cloned);
    bool same = false;
    /* As configured, because the log has the address before any insteadOf. */
    if (address && !GIT_AT(o, dirfd, "config", "-z", "--get-regexp", "^remote\\..*\\.url$") &&
        o->len && !o->data[o->len - 1])
        for (size_t i = 0; !same && i < e->places.spec_count; i++) {
            const struct refspec *spec = &e->places.specs[i];
            size_t n = strlen(spec->name), prefix, size;
            if (!refspec_caches(spec->source, spec->ref) ||
                strncmp(spec->ref, "refs/remotes/", 13))
                continue;
            for (size_t at = 0; at < o->len; at += size) {
                const char *key = o->data + at;
                size = strlen(key) + 1;
                if (size <= n + sizeof "remote..url" || strncmp(key + 7, spec->name, n) ||
                    strncmp(key + 7 + n, ".url\n", 5))
                    continue;
                const char *url = key + 7 + n + 5, *rest = without_user(url, &prefix);
                same = !strncmp(address, url, prefix) && !strcmp(address + prefix, rest);
                break; /* Git fetches from the first address only. */
            }
        }
    free(address);
    return same;
}

/* What the cuts of a shallow submodule leave open about a commit that no counted ref
 * contains: nothing if a remote sent it, or if those refs lead to no cut, because
 * their history is then complete. */
enum cut_answer { CUT_UNCLEAR, CUT_SENT, CUT_ELSEWHERE };

static enum cut_answer judge_cuts(const struct evidence *e, struct output *o, int dirfd,
                                  const char *id)
{
    struct tag_scan cuts = {0};
    struct tag wanted = {.id = id};
    char *text = NULL;
    enum cut_answer answer = CUT_UNCLEAR;
    if (read_cuts(o, dirfd, &cuts, &text)) {
        char *args[GLOBS * (EXCLUDES + 1) + 4] = {"rev-list"};
        size_t n = cached_options(e, false, args, 1);
        args[n] = "--";
        cuts.confirming = true;
        if (bsearch(&wanted, cuts.items, cuts.count, sizeof wanted, compare_tags) &&
            sent_by_remote(e, o, dirfd, id))
            answer = CUT_SENT;
        else if (!git_stream(o, dirfd, args, scan_outside, &cuts) && !o->warned &&
                 !cuts.length) {
            answer = CUT_ELSEWHERE;
            for (size_t i = 0; i < cuts.count; i++)
                if (cuts.items[i].cached)
                    answer = CUT_UNCLEAR;
        }
    }
    free(cuts.items);
    free(text);
    return answer;
}

/* Compare one recorded commit as detached does with HEAD. Without a complete answer,
 * tell what is missing. */
static enum submodule_refs recorded_commit(struct output *o, int dirfd, char *id,
                                           struct evidence *e)
{
    bool warned = false;
    struct output *list = unpublished_commits(e, ".", dirfd, false, id, NULL, &warned);
    bool answered = list, found = list && !list->len;
    free(list);
    if (found)
        return SUBMODULE_REFS_FOUND;
    if (!answered) {
        char commit[65 + sizeof "^{commit}"];
        snprintf(commit, sizeof commit, "%s^{commit}", id);
        return e->known && !warned && git_last_failure() == GIT_COMPLETED &&
               GIT_AT(o, dirfd, "rev-parse", "--verify", "--quiet", commit) == 1 ?
               SUBMODULE_REFS_ELSEWHERE : SUBMODULE_REFS_UNKNOWN;
    }
    if (GIT_AT(o, dirfd, "rev-parse", "--is-shallow-repository") ||
        (strcmp(o->data, "true\n") && strcmp(o->data, "false\n")))
        return SUBMODULE_REFS_UNKNOWN;
    bool shallow = e->shallow = *o->data == 't';
    bool judged = all_judged(e, o, ".", dirfd) && !maybe_frozen(e, ".", dirfd, id);
    if (shallow) { /* git submodule update --depth fetches a commit by its ID. */
        enum cut_answer cut = e->count && judged ? judge_cuts(e, o, dirfd, id) : CUT_UNCLEAR;
        if (cut != CUT_ELSEWHERE)
            return cut == CUT_SENT ? SUBMODULE_REFS_FOUND : SUBMODULE_REFS_SHALLOW;
    }
    /* A remote that was not compared or not counted could hold the commit. */
    if (!judged || e->unconfirmed || e->count == GLOBS)
        return SUBMODULE_REFS_UNKNOWN;
    char *args[GLOBS * (EXCLUDES + 1) + 4] = {"rev-list", "-1"};
    e->thawed = e->frozen; /* Those refs exist too. */
    size_t n = cached_options(e, false, args, 2);
    e->thawed = false;
    args[n++] = "--";
    if (e->count && (git_run_at(o, dirfd, args) || o->warned))
        return SUBMODULE_REFS_UNKNOWN;
    return e->count && o->len ? SUBMODULE_REFS_UNCACHED : SUBMODULE_REFS_ABSENT;
}

/* Whether a remote that can hold the commit fetches only some of its branches. After
 * a complete comparison, the place of each such remote is known without Git. */
static bool branches_left_out(struct evidence *e, int dirfd, const char *root)
{
    for (size_t i = 0; i < e->places.spec_count; i++) {
        const struct refspec *spec = &e->places.specs[i];
        if (strncmp(spec->ref, "refs/remotes/", 13) ||
            fetch_gap(&e->places, spec->name, "refs/heads/*") != GAP_BRANCH)
            continue;
        int place = remote_place(&e->places, dirfd, ".", root, spec->name);
        if (place == 0 || place == 1)
            return true;
    }
    return false;
}

struct recorded {
    enum submodule_refs refs;
    enum push_advice advice;
};

/* Look up one commit and keep the result that matters most. False ends the pass. */
static bool add_recorded(struct recorded *found, struct output *o, int dirfd,
                         const char *root, char *id, struct evidence *evidence)
{
    enum submodule_refs *all = &found->refs;
    enum submodule_refs refs = recorded_commit(o, dirfd, id, evidence);
    if (refs == SUBMODULE_REFS_UNCACHED)
        found->advice = branches_left_out(evidence, dirfd, root) ? PUSH_AFTER_FETCH :
                        evidence->shallow ? PUSH_FULL_HISTORY : PUSH_ONLY;
    if (refs == SUBMODULE_REFS_UNCACHED || *all == SUBMODULE_REFS_FOUND ||
        (*all == SUBMODULE_REFS_ELSEWHERE && refs < 0))
        *all = refs;
    return refs != SUBMODULE_REFS_UNCACHED &&
           (refs != SUBMODULE_REFS_UNKNOWN || git_last_failure() != GIT_TIMEOUT);
}

/* A submodule visit has no branch listing or git-common-dir query. Follow the
 * gitfile and, for a linked worktree, commondir from the pinned checkout. */
static int module_directory(int parent, const char *name, const char *prefix)
{
    int fd = openat(parent, name, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
        return !*prefix && errno == ENOENT ? parent : -1;
    struct stat st;
    if (fstat(fd, &st)) {
        close(fd);
        return -1;
    }
    if (*prefix && S_ISDIR(st.st_mode))
        return fd;
    char path[GITFILE_LIMIT + 1];
    ssize_t n = S_ISREG(st.st_mode) ? read(fd, path, sizeof path) : -1;
    close(fd);
    if (n <= 0 || n != st.st_size || (size_t)n == sizeof path || memchr(path, 0, (size_t)n))
        return -1;
    while (n && (path[n - 1] == '\n' || path[n - 1] == '\r'))
        n--;
    path[n] = 0;
    return strncmp(path, prefix, strlen(prefix)) ? -1 :
           openat(parent, path + strlen(prefix), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
}

/* A packed backup can outlive both the loose ref and the reflog. Ask Git to
 * judge an incomplete file too. The usual small pack fits in the visit buffer. */
static bool packed_original(struct output *o, int common)
{
    int fd = openat(common, "packed-refs", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
        return errno != ENOENT;
    struct stat st;
    ssize_t n = !fstat(fd, &st) && S_ISREG(st.st_mode) ? read(fd, o->data, CAP) : -1;
    close(fd);
    if (n < 0 || n != st.st_size || memchr(o->data, 0, (size_t)n))
        return true;
    o->data[n] = 0;
    return strstr(o->data, " " REWRITES_BELOW) != NULL;
}

static void module_evidence(struct evidence *e, struct output *o, int dirfd, const char *root)
{
    int git = module_directory(dirfd, ".git", "gitdir: ");
    int common = git < 0 ? -1 : module_directory(git, "commondir", "");
    if (common < 0)
        e->rewrites.all = true;
    else {
        rewrites_read(&e->rewrites, packed_original(o, common), dirfd, ".", common, false);
        close(common);
    }
    if (git >= 0 && git != common)
        close(git);
    read_evidence(e, ".", root, dirfd);
}

static bool compare_recorded(void *context, struct output *o, int dirfd, const char *root,
                             char *id)
{
    struct evidence evidence = {0};
    module_evidence(&evidence, o, dirfd, root);
    bool more = add_recorded(context, o, dirfd, root, id, &evidence);
    evidence_free(&evidence);
    return more;
}

/* Keep in ids, which has one per line, those of commits that are here. False if Git did
 * not answer for each. */
static bool present_commits(struct output *o, int dirfd, char *ids)
{
    char *kept = ids, *next = ids;
    for (size_t sent; *next;) {
        if (git_feed(o, dirfd, (char *const[]){"cat-file", "--batch-check=%(objecttype)", NULL},
                     next, strlen(next), &sent, NULL, NULL) || o->warned)
            return false;
        const char *reply = o->data;
        for (char *end = next + sent; next < end;) {
            size_t width = strcspn(next, "\n"), length = strcspn(reply, "\n");
            bool here = length == 6 && !strncmp(reply, "commit", 6);
            if (reply[length] != '\n' ||
                (!here && (length != width + sizeof " missing" - 1 ||
                           strncmp(reply, next, width) || strncmp(reply + width, " missing", 8))))
                return false;
            if (here) {
                memmove(kept, next, width + 1);
                kept += width + 1;
            }
            next += width + 1;
            reply += length + 1;
        }
        if (*reply)
            return false;
    }
    *kept = 0;
    return true;
}

/* As compare_recorded for the distinct commits that other branches record, one per line.
 * One walk settles those on a counted ref, normally all of them. */
static bool compare_others(void *context, struct output *o, int dirfd, const char *root,
                           char *ids)
{
    struct recorded *found = context;
    struct evidence e = {0};
    struct tag_scan tips = {0};
    size_t lines = 0;
    for (const char *p = ids; (p = strchr(p, '\n')); p++)
        lines++;
    tips.items = malloc((lines + 1) * sizeof *tips.items);
    bool answered = tips.items && present_commits(o, dirfd, ids);
    char *text = answered && *ids ? strdup(ids) : NULL;
    if (text) {
        module_evidence(&e, o, dirfd, root);
        char *args[GLOBS * (EXCLUDES + 1) + 8] = {"rev-list", "--stdin", "--not"};
        size_t n = cached_options(&e, false, args, 3);
        args[n] = "--";
        char *save = NULL;
        for (char *p = strtok_r(ids, "\n", &save); p; p = strtok_r(NULL, "\n", &save))
            tips.items[tips.count++] = (struct tag){.id = p, .outside = !e.count};
        qsort(tips.items, tips.count, sizeof *tips.items, compare_tags);
        answered = e.known;
        const char *left = e.count ? text : "";
        for (size_t sent; answered && *left; left += sent)
            answered = !git_feed(o, dirfd, args, left, strlen(left), &sent, scan_outside, &tips) &&
                       !o->warned && !tips.length;
        if (answered)
            confirm_outside(&e, &tips, ".", dirfd, args + 3, n - 3);
    } else
        answered = answered && !*ids;
    bool more = answered || git_last_failure() != GIT_TIMEOUT;
    if (!answered && found->refs == SUBMODULE_REFS_FOUND)
        found->refs = SUBMODULE_REFS_UNKNOWN;
    for (size_t i = 0; answered && more && i < tips.count; i++)
        if (tips.items[i].outside && !tips.items[i].cached)
            more = add_recorded(found, o, dirfd, root, (char *)tips.items[i].id, &e);
    free(text);
    free(tips.items);
    evidence_free(&e);
    return more;
}

enum submodule_refs submodule_refs(const struct inspection *in, struct output *o, int dirfd,
                                   const char *root, const char *commit,
                                   enum push_advice *advice)
{
    struct recorded found = {SUBMODULE_REFS_FOUND, PUSH_ONLY};
    if (visit_submodules(in, o, dirfd, root, commit, compare_recorded, &found) &&
        found.refs != SUBMODULE_REFS_UNCACHED)
        found.refs = SUBMODULE_REFS_UNKNOWN;
    if (advice)
        *advice = found.advice;
    return found.refs;
}

/* A report from inside the submodule covers its own HEAD, which can be another commit. */
const char *submodule_refs_hint(enum submodule_refs refs, enum push_advice advice)
{
    return refs == SUBMODULE_REFS_UNCACHED && advice == PUSH_AFTER_FETCH ?
               "Find the commit with git submodule status --cached. In that submodule, run "
               "git remote set-branches REMOTE '*', then git fetch REMOTE. If this line "
               "stays, push the commit from there" :
           refs == SUBMODULE_REFS_UNCACHED && advice == PUSH_FULL_HISTORY ?
               "Push the commit listed by git submodule status --cached from that submodule. If "
               "the server refuses a shallow update, first run git fetch --unshallow there with "
               "the address that sent the commit" :
           refs == SUBMODULE_REFS_UNCACHED ?
               "Push the commit listed by git submodule status --cached from that submodule" :
           refs == SUBMODULE_REFS_SHALLOW ?
               "Run git fetch --unshallow inside each shallow submodule, with --prune if its "
               "address changed" :
           refs == SUBMODULE_REFS_ABSENT ?
               "Check git remote -v inside each submodule, then run git fetch there" :
               "Run j departure inside each submodule";
}

enum state submodule_refs_row(enum submodule_refs refs, const char **detail)
{
    *detail = refs == SUBMODULE_REFS_UNCACHED ?
                  "recorded submodule commit not found on a cached remote branch" :
              refs == SUBMODULE_REFS_ELSEWHERE ?
                  "recorded submodule commit not in its checkout, not compared" :
              refs == SUBMODULE_REFS_SHALLOW ?
                  "submodule history may be incomplete, recorded commit not compared" :
              refs == SUBMODULE_REFS_ABSENT ?
                  "submodule without a cached remote branch, recorded commit not compared" :
                  "recorded submodule commits not compared with cached remote branches";
    if (refs == SUBMODULE_REFS_UNKNOWN && git_last_failure() != GIT_FAILED)
        *detail = git_problem(*detail); /* A limit is no failure of Git. */
    return refs == SUBMODULE_REFS_UNCACHED ? WARNING :
           refs == SUBMODULE_REFS_ELSEWHERE ? SKIPPED : UNKNOWN;
}

/* The tips of the local branches that are not at head, each once and followed by head on
 * a line for visit_other_records. NULL if unavailable. */
enum { OTHER_TIPS = 4096 };
static char *other_tips(struct output *o, int dirfd, const char *path, const char *head,
                        bool *complete)
{
    if (DEPARTURE_GIT(o, dirfd, path, "for-each-ref", "--format=%(objectname)", "refs/heads"))
        return NULL;
    size_t width = strlen(head), count = 0, used = 0;
    char **items = malloc((o->len / (width + 1) + 1) * sizeof *items), *save = NULL, *list = NULL;
    *complete = !o->warned;
    bool valid = items && strlen(o->data) == o->len && whole_ids(o);
    for (char *p = valid ? strtok_r(o->data, "\n", &save) : NULL; valid && p;
         p = strtok_r(NULL, "\n", &save)) {
        valid = strlen(p) == width;
        if (valid && strcmp(p, head))
            items[count++] = p;
    }
    if (valid)
        list = malloc((count < OTHER_TIPS ? count : OTHER_TIPS) * 2 * (width + 1) + 1);
    if (list) {
        *list = 0;
        qsort(items, count, sizeof *items, compare_names);
        for (size_t i = 0, kept = 0; i < count; i++) {
            if (i && !strcmp(items[i], items[i - 1]))
                continue;
            if (kept++ == OTHER_TIPS) {
                *complete = false;
                break;
            }
            used += (size_t)sprintf(list + used, "%s %s\n", items[i], head);
        }
    }
    free(items);
    return list;
}

/* A bare git diff there would show nothing, whatever the server has. */
#define DELETE_INSTEAD ". If BRANCH is finished and git diff REMOTE/main COMMIT there shows no " \
                       "work that you still need, delete BRANCH instead"

/* The submodule commits that only other local branches record. A commit that its
 * submodule does not have here says nothing about this machine. */
static void other_submodules(struct report *r, struct output *o, const struct inspection *in,
                             const struct session *s, const char *path, int dirfd)
{
    struct recorded found = {SUBMODULE_REFS_FOUND, PUSH_ONLY};
    bool complete = false;
    char *others = other_tips(o, dirfd, path, s->head, &complete);
    if (!others || (*others && visit_other_records(in, o, dirfd, s->root, others,
                                                   compare_others, &found)) || !complete)
        if (found.refs != SUBMODULE_REFS_UNCACHED)
            found.refs = SUBMODULE_REFS_UNKNOWN;
    free(others);
    if (found.refs == SUBMODULE_REFS_UNCACHED) {
        check(r, "other_submodules", WARNING,
              "another local branch records a submodule commit on no cached remote branch");
        hint(r, WARNING, found.advice == PUSH_AFTER_FETCH ?
             "Run git ls-tree -r --full-tree refs/heads/BRANCH and find mode 160000. In that submodule, run "
             "git remote set-branches REMOTE '*', then git fetch REMOTE. If this line stays, "
             "push the commit from there" DELETE_INSTEAD :
             "Run git ls-tree -r --full-tree refs/heads/BRANCH and find mode 160000. In that submodule, "
             "push the commit unless git branch -r --contains finds it" DELETE_INSTEAD);
    } else if (found.refs < 0) {
        const char *detail = "submodule commits of other local branches not compared";
        if (found.refs != SUBMODULE_REFS_UNKNOWN)
            submodule_refs_row(found.refs, &detail);
        else if (git_last_failure() != GIT_FAILED)
            detail = git_problem(detail);
        check(r, "other_submodules", UNKNOWN, detail);
        hint(r, UNKNOWN, found.refs == SUBMODULE_REFS_UNKNOWN ?
             "Switch to each branch that matters, then run git submodule update and j departure" :
             submodule_refs_hint(found.refs, found.advice));
    }
}

bool submodule_changes(struct output *o, int dirfd, const char *path,
                       const struct session *s, char detail[80])
{
    int count = s->modified > 0 ? modified_submodules(o, dirfd, path, s) : 0;
    if (count < 0 || count > s->modified)
        strcpy(detail, "cannot tell how many modified entries are submodules");
    else
        snprintf(detail, 80, "%d of the modified entries %s", count,
                 count == 1 ? "is a submodule" : "are submodules");
    return count;
}

static void operation(struct report *r, struct output *o, const struct inspection *in, int dirfd)
{
    struct operation op;
    char detail[80];
    if (in->known)
        git_forget_failure();
    if (inspected_operation(in, &op, o, dirfd)) {
        check(r, "operation", UNKNOWN, git_problem("operation state unavailable"));
        return;
    }
    operation_text(&op, sizeof detail, detail);
    check(r, "operation", operation_pending(&op) ? WARNING : PASS, detail);
}

/* Mark the listed tags outside refs/remotes, less the refs of a remote that is this same
 * repository. strict also leaves out those of a remote that cannot be compared. */
static bool find_outside(struct tag_scan *scan, struct output *reply,
                         struct evidence *e, const char *path, int dirfd, bool strict)
{
    char *args[EXCLUDES + 8] = {"-C", dirfd >= 0 ? "." : (char *)path, "rev-list",
                                "--stdin", "--not"};
    size_t n = 5;
    for (size_t i = 0; i < e->excluded; i++)
        if (e->writers[i] > 1 || (strict && e->writers[i] < 0))
            args[n++] = e->excludes[i];
    /* With --remotes, Git would expect the excluded names without refs/remotes/. */
    args[n] = n > 5 ? "--glob=refs/remotes/*" : "--remotes";
    args[n + 1] = "--";
    bool warned;
    if (!walk_tips(e, scan, reply, dirfd, args, &warned))
        return false;
    confirm_outside(e, scan, path, dirfd, args + 5, n - 4);
    return true;
}

static int count_outside(const struct tag_scan *scan)
{
    int count = 0;
    for (size_t i = 0; i < scan->count; i++)
        count += scan->items[i].outside && !scan->items[i].cached;
    return count;
}

/* A branch can take over the commit of a tag after the branches were listed and before
 * the tags were, so that neither list has it. List the branches again. Return why they
 * do not confirm the first list, or NULL when each commit was in it or is published. */
static const char *late_branches(struct output *o, const char *path, int dirfd,
                                 const char *root, struct evidence *evidence,
                                 const struct first_list *first)
{
    static const char unread[] = "cannot list the branches again";
    if (DEPARTURE_GIT(o, dirfd, path, "for-each-ref", "--format=%(objecttype) %(objectname)",
                      "refs/heads") || o->warned || (o->len && o->data[o->len - 1] != '\n'))
        return git_problem(unread);
    size_t lines = 1;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    struct tag_scan late = {.items = malloc(lines * sizeof *late.items)};
    bool valid = late.items && first->tips.items;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p && valid;
         p = strtok_r(NULL, "\n", &save)) {
        valid = !strncmp(p, "commit ", 7) && valid_oid(p + 7);
        struct tag tip = {.id = valid ? p + 7 : NULL};
        if (valid && !bsearch(&tip, first->tips.items, first->tips.count, sizeof tip,
                              compare_tags))
            late.items[late.count++] = tip;
    }
    const char *problem = valid ? NULL : unread;
    if (valid && late.count) {
        qsort(late.items, late.count, sizeof *late.items, compare_tags);
        if (!evidence->read)
            read_evidence(evidence, path, root, dirfd);
        bool warned;
        struct output *list = unpublished_commits(evidence, path, dirfd, false, NULL, &late,
                                                  &warned);
        problem = !list ? git_problem("cannot compare a branch that changed meanwhile") :
                  list->len ? "a branch got unpublished commits during inspection" : NULL;
        free(list);
    }
    free(late.items);
    return problem;
}

/* Offline evidence covers a tag's commit, never whether the tag was pushed. Return
 * whether they pass. */
static bool tags(struct report *r, struct output *o, const char *path, int dirfd,
                 bool damaged, int common, bool reftable, const char *root,
                 struct evidence *evidence)
{
    bool complete;
    if (list_refs(o, path, dirfd,
                  "--format=%(if)%(*objectname)%(then)%(*objecttype) %(*objectname)"
                  "%(else)%(objecttype) %(objectname)%(end) %(refname:lstrip=2)",
                  "refs/tags", "  ", common, reftable, &complete, NULL)) {
        check(r, "tags", UNKNOWN, git_problem("cannot list tags"));
        return false;
    }
    size_t lines = 1;
    for (const char *p = o->data; (p = strchr(p, '\n')); p++)
        lines++;
    struct tag_scan scan = {.items = malloc(lines * sizeof *scan.items)};
    struct output *reply = malloc(sizeof *reply);
    bool valid = scan.items && reply, unjudged = false;
    int outside = 0, total = 0;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p && valid;
         p = strtok_r(NULL, "\n", &save)) {
        char *id = strchr(p, ' ');
        char *name = id ? strchr(id + 1, ' ') : NULL;
        if (!(valid = name != NULL))
            break;
        *id++ = *name = 0;
        if (!(valid = valid_oid(id)))
            break;
        total++;
        if (!strcmp(p, "commit"))
            scan.items[scan.count++] = (struct tag){.id = id};
    }
    if (valid && scan.count) {
        qsort(scan.items, scan.count, sizeof *scan.items, compare_tags);
        if (!evidence->read)
            read_evidence(evidence, path, root, dirfd);
        valid = evidence->known && find_outside(&scan, reply, evidence, path, dirfd, true);
        outside = count_outside(&scan);
        /* A remote that could not be compared, or a ref that no fetch updates, matters
         * only if it holds a tag. */
        if (valid && outside &&
            (evidence->unjudged || evidence->unaddressed || evidence->frozen))
            unjudged = !find_outside(&scan, reply, evidence, path, dirfd, false) ||
                       count_outside(&scan) != outside;
    }
    const char *cause = valid && !unjudged ? NULL :
                        evidence->places.cause ? evidence->places.cause : git_problem(NULL);
    int other = total - (int)scan.count;
    free(reply);
    free(scan.items);
    if (!valid) {
        check(r, "tags", UNKNOWN,
              cause ? cause : "cannot compare tags with cached remote branches");
        return false;
    }
    char summary[192];
    snprintf(summary, sizeof summary,
             "%d total, %d outside cached remote branches, %d without a commit%s%s%s%s",
             total, outside, other, unjudged ? ", remotes not compared" : "",
             cause ? ", " : "", cause ? cause : "",
             complete ? "" : ", list incomplete");
    /* A file or tree has no history to compare, so ask for a review. */
    enum state status = !complete || unjudged ? UNKNOWN : other || outside ? WARNING :
                        damaged ? UNKNOWN : PASS;
    check(r, "tags", status, summary);
    rewrite_hint(r, evidence, status);
    if (!complete)
        incomplete_hint(r, status, "Run git tag: a warning there can name a file in .git");
    else if (total)
        hint(r, status, "Uses cached remote branches only. Cannot tell if a tag was pushed.");
    if (outside)
        hint(r, status, "If the server has your tags, run git config --add remote.REMOTE.fetch "
                        "'+refs/tags/*:refs/remotes/REMOTE/tags/*', then git fetch REMOTE. "
                        "A tag missing from the server still warns");
    return status == PASS;
}

static void directory(struct report *r, struct output *o, const char *root)
{
    int ignored = directory_ignored(o, root);
    if (ignored < 0)
        check(r, "directory", UNKNOWN,
              git_problem("cannot tell whether Git ignores this directory"));
    else if (ignored) {
        /* For a reopened directory, the dot would name the rule that reopens it. */
        check(r, "directory", WARNING, ignored == DIRECTORY_REOPENED ?
              "files here are not in Git. Run git check-ignore -v any-name to see why" :
              "files here are not in Git. Run git check-ignore -v . to see why");
        hint(r, WARNING,
             "To include them, edit that rule. For a separate project, run git init in its");
        hint(r, WARNING,
             "top directory. If these are only build files, check again from the project root.");
    }
}

/* A bare repository has no index. With one, core.bare=true hides a checkout that still
 * has files. Git lists the main checkout by its Git directory when that is no .git
 * folder, so look in the common directory. Only a proven absence counts as none. */
static bool has_index(int common)
{
    struct stat st;
    return common < 0 || !fstatat(common, "index", &st, AT_SYMLINK_NOFOLLOW) ||
           errno != ENOENT;
}

/* From a linked worktree, Git 2.47 for example does not read core.bare in the
 * config.worktree file of a bare repository, where git sparse-checkout moves it, and
 * lists it as a checkout. Ask in the repository itself, only if it has that file and no
 * index. A HEAD log means that files were checked out once, as a bare repository keeps
 * none by default. Any doubt keeps the checkout. Overwrites o. */
static bool unlisted_bare(struct output *o, int common)
{
    struct stat st;
    return !has_index(common) && !fstatat(common, "config.worktree", &st, 0) &&
           fstatat(common, "logs/HEAD", &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT &&
           !GIT_AT(o, common, "--git-dir=.", "rev-parse", "--is-bare-repository") &&
           !o->warned && !strcmp(o->data, "true\n");
}

#define WORKTREE_CHANGED "worktree changed during inspection"

/* Why the closing snapshot does not confirm the first one, or NULL. Counts that
 * only one of them has show no change. unfinished is what kept Git from listing
 * the conflicts of the closing one, or NULL. */
static const char *drift(const struct session *before, const struct session *after,
                         const char *unfinished)
{
    if (strcmp(before->root, after->root) || strcmp(before->branch, after->branch) ||
        strcmp(before->head, after->head))
        return WORKTREE_CHANGED;
    if (before->staged >= 0 && after->staged < 0)
        return scan_cause(after)->why.text;
    if ((before->conflicts < 0) != (after->conflicts < 0))
        return unfinished ? unfinished : "index unavailable";
    return before->staged == after->staged && before->modified == after->modified &&
           before->untracked == after->untracked && before->conflicts == after->conflicts ?
           NULL : WORKTREE_CHANGED;
}

/* Git for Windows records paths such as C:/dir, which Linux Git marks prunable
 * although the checkout works in Windows. Git 2.48 and later take such a path as
 * relative and list it below the entry's own folder in worktrees. */
static bool windows_path(const char *path)
{
    for (const char *p = path; p;) {
        if (isalpha((unsigned char)p[0]) && p[1] == ':')
            return true;
        p = strstr(p, "/worktrees/");
        if (p)
            p = strchr(p + sizeof "/worktrees/" - 1, '/');
        if (p)
            p++;
    }
    return false;
}

/* Whether an entry of the worktree list, from its path to the empty field that ends
 * it, has the branch or the detached commit of s. */
static bool same_checkout(const char *entry, const char *end, const struct session *s)
{
    bool commit = false, detached = false;
    for (const char *p = entry; p < end && *p; p += strlen(p) + 1) {
        if (!strncmp(p, "branch refs/heads/", 18))
            return *s->branch && !strcmp(p + 18, s->branch);
        commit |= !strncmp(p, "HEAD ", 5) && !strcmp(p + 5, s->head);
        detached |= !strcmp(p, "detached");
    }
    return !*s->branch && commit && detached;
}

/* The path that the worktree list gives to the inspected root. Git records it as it was
 * typed, so its spelling can differ on a volume that ignores case or accent form. The
 * same directory is not enough: a link can replace a checkout that moved, and its entry
 * is not this one. Without such an entry, the root itself, which then matches none. */
static const char *listed_path(const struct output *o, const struct session *s)
{
    struct stat root, st;
    const char *found = NULL, *end = o->data + o->len;
    bool known = !stat(s->root, &root);
    for (const char *p = o->data; p < end; p += strlen(p) + 1) {
        if (strncmp(p, "worktree ", 9))
            continue;
        if (!strcmp(p + 9, s->root))
            return s->root;
        if (known && !found && p[9] == '/' && !stat(p + 9, &st) && S_ISDIR(st.st_mode) &&
            st.st_dev == root.st_dev && st.st_ino == root.st_ino && same_checkout(p, end, s))
            found = p + 9;
    }
    return found ? found : s->root;
}

static void inspect(struct report *r, struct output *o, const char *path, int dirfd,
                    struct session *seen)
{
    struct session s = {0};
    struct inspection in = {0}, closing = {0};
    int snapshot = inspect_at_fd(&s, o, dirfd, path, &in);
    /* Before another Git call replaces it. A stalled Git is not asked again. */
    const char *cause = snapshot ? git_unfinished(o) : NULL;
    const char *index = !snapshot && s.conflicts < 0 ? git_problem(NULL) : NULL;
    if (seen)
        strcpy(seen->root, s.root);
    if (cause && git_last_failure() == GIT_TIMEOUT) {
        check(r, "repository", UNKNOWN, cause);
        inspection_close(&in);
        return;
    }
    /* One listing of the index for every question about submodules before the closing
     * scan: that of the first scan, or another if it gave none. If that failed, it is the
     * answer here, and the others ask Git again. */
    bool scanned = in.listed;
    if (scanned)
        git_forget_failure();
    enum submodule_folders folders = !*s.root ? SUBMODULES_USABLE :
                                     !scanned && !inspection_list(&in, o, dirfd, s.root) ?
                                     SUBMODULES_UNKNOWN :
                                     inspected_submodules(&in, o, dirfd, s.root, false);
    const char *unlisted = folders == SUBMODULES_UNKNOWN ?
                           git_problem("submodule folders unavailable") : NULL;
    if (folders == SUBMODULE_HERE) {
        if (seen) /* Never present the project around it as the inspected one. */
            *seen->root = 0;
        check(r, "repository", UNKNOWN, OUTER_PROJECT_ONLY);
        hint(r, UNKNOWN, COPY_FOLDER_HINT);
        inspection_close(&in);
        return;
    }
    /* A confirmed root can still hold readable branches and stashes. */
    bool damaged = snapshot && *s.root;
    if (snapshot) {
        enum git_start start = damaged || cause ? GIT_STARTS : probe_git(o);
        check(r, "repository", UNKNOWN, cause ? cause : damaged ? "current branch or commit unreadable" :
              start == GIT_UNSUPPORTED ? GIT_REQUIRED :
              start == GIT_BROKEN ? GIT_CANNOT_START : "Git worktree unavailable");
        if (!damaged) {
            /* A saved project is inspected from its own root. */
            if (!cause && dirfd < 0 && folder_gone())
                hint(r, UNKNOWN, GONE_HINT);
            else if (!cause && start == GIT_STARTS && repository_refused(o, dirfd))
                hint(r, UNKNOWN, REFUSED_HINT);
            inspection_close(&in);
            return;
        }
        s.staged = s.modified = s.untracked = -1;
        index_conflicts(&s, o, dirfd, path);
        index = s.conflicts < 0 ? git_problem(NULL) : NULL;
    }
    /* A saved project is always a worktree root, which Git cannot ignore. */
    if (dirfd < 0)
        directory(r, o, s.root);
    const char *reason = cause ? "not scanned, current commit unknown" :
                         damaged ? "not scanned, current commit unreadable" :
                         s.staged < 0 ? scan_cause(&s)->why.text : NULL;
    changes(r, "staged", s.staged, reason);
    if (!snapshot)
        no_index_hint(r, &s);
    changes(r, "modified", s.modified, reason);
    changes(r, "untracked", s.untracked, reason);
    char pointers[80];
    if (!inspection_no_links(&in) &&
        submodule_changes(o, dirfd, path, &s, pointers)) {
        check(r, "submodule_changes", SKIPPED, pointers);
        hint(r, SKIPPED, SUBMODULE_CHANGES_HINT);
    }
    if (s.conflicts < 0)
        check(r, "conflicts", UNKNOWN, index ? index : "index unavailable");
    else
        check(r, "conflicts", s.conflicts ? FAIL : PASS,
              s.conflicts ? "unmerged entries" : "none");

    if (in.listed)
        git_forget_failure();
    int local, embedded = inspected_embedded(&in, o, dirfd, path, &local);
    if (embedded == MODULES_NOT_FETCHED) {
        check(r, "embedded_repos", UNKNOWN, ".gitmodules not fetched by this partial clone");
        hint(r, UNKNOWN, "Fetch it with git show HEAD:.gitmodules");
    } else if (embedded < 0)
        check(r, "embedded_repos", UNKNOWN, git_problem("index or .gitmodules unavailable"));
    else if (embedded) {
        check(r, "embedded_repos", WARNING, "embedded Git repository recorded without its files");
        hint(r, WARNING, "Find mode 160000 with git ls-files --stage :/");
    }
    if (embedded >= 0 && local) {
        check(r, "local_submodules", local < 0 ? UNKNOWN : WARNING,
              local < 0 ? git_problem("remotes leave the submodule url unclear") :
                          "submodule url leads to a local path or inside this repository");
        hint(r, local < 0 ? UNKNOWN : WARNING, "Review the urls in .gitmodules");
    }
    if (folders == SUBMODULE_UNUSABLE) {
        check(r, "submodule_files", UNKNOWN, LOOSE_SUBMODULE_FILES);
        hint(r, UNKNOWN, LOOSE_FILES_HINT);
    } else if (folders)
        check(r, "submodule_files", UNKNOWN, unlisted);
    if (in.listed)
        git_forget_failure();
    /* A folder without a usable .git has no repository to ask. */
    enum push_advice advice = PUSH_ONLY;
    enum submodule_refs refs = folders || damaged || !s.head[0] ? SUBMODULE_REFS_FOUND :
                               submodule_refs(&in, o, dirfd, s.root, s.head, &advice);
    bool stalled = refs == SUBMODULE_REFS_UNKNOWN && git_last_failure() == GIT_TIMEOUT;
    if (refs) {
        const char *detail;
        enum state state = submodule_refs_row(refs, &detail);
        check(r, "submodule_uncached", state, detail);
        hint(r, state, submodule_refs_hint(refs, advice));
    }
    if (!folders && !damaged && s.head[0] && !stalled && !inspection_no_links(&in)) {
        git_forget_failure();
        other_submodules(r, o, &in, &s, path, dirfd);
    }

    /* Without a readable commit, another check already says so. */
    unsigned links = damaged || !s.head[0] ? 0 : outside_links(o, dirfd, s.head);
    if (links & LINKS_UNFETCHED) {
        check(r, "outside_links", UNKNOWN, "symbolic links not fetched by this partial clone");
        hint(r, UNKNOWN, "Fetch with git ls-tree -r --full-tree HEAD | awk '/^120000/{print $3}' | "
                         "git cat-file --batch-check");
    } else if (links & LINKS_UNREAD)
        check(r, "outside_links", UNKNOWN,
              git_problem("symbolic links of the current commit unreadable"));
    if (links & LINKS_OUTSIDE) {
        check(r, "outside_links", WARNING, "committed symbolic link leads outside the repository");
        hint(r, WARNING, "Find mode 120000 with git ls-tree -r --full-tree HEAD");
    }

    bool reftable = false, complete = false, shallow = false;
    int common = inspected_common(&in, o, path, dirfd, &reftable, &complete, &shallow);
    const char *cut = complete ? NULL : git_problem("history may be incomplete");
    struct evidence evidence = {0};
    struct first_list first = {0};
    enum remote_note note = branches(r, o, &s, path, dirfd, damaged, complete, common,
                                     reftable, &evidence, &first);
    /* A path can be a network share, so it never changes the verdict by itself. */
    if (note == UPSTREAM_UNREADABLE)
        check(r, "upstream_remote", UNKNOWN, evidence.places.cause ? evidence.places.cause :
              "cannot read the upstream remote address");
    else if (note == UPSTREAM_PATH)
        check(r, "upstream_remote", SKIPPED,
              "local path, commits may exist only on this machine");
    else if (note == LOCAL_PATH)
        check(r, "upstream_remote", SKIPPED,
              "one remote is a local path, commits may exist only on this machine");
    if (evidence.several) {
        check(r, "push_addresses", SKIPPED,
              "several push addresses, a match proves only that one got the commits");
        hint(r, SKIPPED, "Add each as a remote, then run j receipt --remote NAME for each");
    }
    if (!complete)
        check(r, "history", UNKNOWN, cut);
    int writes = shallow ? fetch_writes_branches(&evidence.places, dirfd, path) : -1;
    if (writes >= 0)
        hint(r, UNKNOWN, writes ?
             "Run git fetch --refmap= --unshallow REMOTE BRANCH to retrieve the full history. "
             "A plain git fetch can overwrite local branches here" :
             "Run git fetch --unshallow to retrieve the full history");
    if (in.known)
        git_forget_failure();
    if (in.known ? !alternates_available_at(o, dirfd, in.cdup, in.objects) :
                   !alternates_available(o, dirfd))
        check(r, "objects", UNKNOWN, git_problem(ALTERNATES_UNAVAILABLE));

    /* Only exit 2 means absent. --verify then rejects a missing stash object. */
    int rc = DEPARTURE_GIT(o, dirfd, path, "show-ref", "--exists", "refs/stash");
    if (rc != 2 && (rc || DEPARTURE_GIT(o, dirfd, path, "show-ref", "--verify", "--quiet",
                                        "refs/stash")))
        check(r, "stash", UNKNOWN, git_problem("stash unavailable"));
    else if (rc && damaged)
        check(r, "stash", UNKNOWN, "no readable stash");
    else
        check(r, "stash", rc ? PASS : WARNING, rc ? "none" : "review git stash list");
    operation(r, o, &in, dirfd);
    enum shelf shelf = shelved_patches(dirfd, s.root);
    if (shelf) {
        /* Restored patches stay there too, so this is no alert. */
        check(r, "ide_shelf", SKIPPED, shelf == SHELF_PATCHES ?
              "a JetBrains IDE has shelved changes that Git does not see" :
              "cannot search all of .idea/shelf for changes shelved by a JetBrains IDE");
        hint(r, SKIPPED, "Open the Shelf tab in the IDE. Unshelve or export what you still "
                         "need before you leave");
    }
    /* An alert already asks for a review and another run. */
    const char *late = tags(r, o, path, dirfd, damaged, common, reftable, s.root, &evidence) &&
                       first.clear && complete ?
                       late_branches(o, path, dirfd, s.root, &evidence, &first) : NULL;
    free(first.tips.items);
    free(first.text);
    evidence_free(&evidence);

    if (DEPARTURE_GIT(o, dirfd, path, "worktree", "list", "--porcelain", "-z") ||
        !o->len) {
        check(r, "worktrees", UNKNOWN, git_problem("worktree list unavailable"));
        if (common >= 0)
            close(common);
        inspection_close(&in);
        return;
    }
    int total = 0, bare = 0, here = 0, prunable = 0;
    bool windows = false, marked = false, linked_here = false, indexed = false;
    const char *root = NULL, *own = listed_path(o, &s);
    for (size_t i = 0; i < o->len; i += strlen(o->data + i) + 1) {
        const char *field = o->data + i;
        if (root && !strcmp(field, "bare")) {
            marked = true;
            /* Chosen by GIT_WORK_TREE, it is the current checkout, already in here. */
            if (strcmp(root, own)) {
                indexed = has_index(common);
                bare += !indexed;
            }
        }
        if (!strncmp(field, "worktree ", 9)) {
            total++;
            root = field + 9;
            here |= !strcmp(root, own);
            linked_here |= total > 1 && !strcmp(root, own); /* The main one is first. */
        } else if (!strncmp(field, "prunable", 8)) {
            prunable++;
            windows |= root && windows_path(root);
        }
    }
    if (linked_here && !marked)
        bare = unlisted_bare(o, common);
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
              /* Pruning would break such a checkout, so never suggest it. */
              windows ? "a worktree may belong to Windows Git, it must be checked there" :
              stale ? "other entries look stale, check git worktree list before git worktree prune" :
              more ? "inspect other worktrees with git worktree list" : "current only");
    if (indexed && more && linked >= 0 && linked < total)
        hint(r, WARNING, "The (bare) entry can still hold edits. "
                         "See its index in the departure guide");

    struct session after = {0};
    /* Unknown counts are already reported. Still compare the root and HEAD. */
    snapshot_set_scan(s.staged >= 0);
    int final = damaged ? 0 : inspect_at_fd(&after, o, dirfd, path, &closing);
    snapshot_set_scan(true);
    const char *unfinished = final || after.conflicts < 0 ? git_problem(NULL) : NULL;
    /* The facts read once at the start must still hold. Without counts, there is no
     * second listing to compare. */
    const char *moved =
        in.known && !closing.known ? "cannot recheck worktree" :
        (in.known && !inspection_same(&in, &closing)) ||
        (scanned && s.staged >= 0 && !inspection_same_links(&in, &closing)) ?
        WORKTREE_CHANGED : NULL;
    int letters = !final && after.staged >= 0 ? inspected_letters(&closing, dirfd, s.root) : 0;
    inspection_close(&in);
    inspection_close(&closing);
    /* Git also stops comparing a submodule damaged meanwhile. Look for commits
     * only now, so that one pass covers every scan above. */
    enum submodule_folders last = folders ? SUBMODULES_USABLE :
                                  unusable_submodules(o, dirfd, s.root, true);
    if (last == SUBMODULE_NO_COMMIT) {
        check(r, "submodule_commit", UNKNOWN, NO_SUBMODULE_COMMIT);
        hint(r, UNKNOWN, NO_COMMIT_HINT);
    } else if (last == SUBMODULES_UNKNOWN)
        check(r, "submodule_files", UNKNOWN, git_problem("submodule folders unavailable"));
    if (damaged)
        return;
    if (letters < 0)
        check(r, "letter_case", UNKNOWN, UNREAD_LETTERS);
    else if (letters) {
        check(r, "letter_case", WARNING, RENAMED_LETTERS);
        hint(r, WARNING, BACK_LETTERS_HINT);
        hint(r, WARNING, LIST_LETTERS_HINT);
        hint(r, WARNING, FILE_LETTERS_HINT);
        hint(r, WARNING, FOLDER_LETTERS_HINT);
    }
    const char *problem =
        last == SUBMODULE_UNUSABLE || last == SUBMODULE_HERE ? WORKTREE_CHANGED :
        !final ? drift(&s, &after, unfinished) :
        unfinished ? unfinished : "cannot recheck worktree";
    problem = problem ? problem : late ? late : moved;
    if (problem) {
        check(r, "snapshot", UNKNOWN, problem);
        return;
    }
    /* Last, to cover the closing scan. If .git was damaged meanwhile, Git answered
     * from a repository above it. */
    char root_now[sizeof s.root];
    if (dirfd >= 0 ? !saved_root_selected(o, dirfd, path) :
                     worktree_root(o, path, root_now, sizeof root_now) || strcmp(s.root, root_now))
        check(r, "snapshot", UNKNOWN,
              git_problem("repository changed or unavailable during inspection"));
}

static void inspect_saved(struct report *r, struct output *o, const char *project,
                          struct session *seen)
{
    struct history *h = malloc(sizeof *h);
    if (!h || history_load(h)) {
        check(r, "project", UNKNOWN, "cannot read private history");
        free(h);
        return;
    }
    size_t number = history_project(h, project);
    if (!number)
        check(r, "project", FAIL, "no saved project has this name. Check j recent");
    else if (number > SESSION_LIMIT)
        check(r, "project", FAIL,
              "several saved projects match. Use a longer path, such as --project team/api");
    else if (!saved_git_allowed()) {
        char detail[96];
        snprintf(detail, sizeof detail, "%s override prevents saved project checks",
                 saved_git_override());
        check(r, "project", UNKNOWN, detail);
    } else {
        const char *root = h->items[number - 1].root;
        struct saved_worktree worktree;
        if (saved_worktree_open(&worktree, root) != SAVED_WORKTREE_AVAILABLE) {
            check(r, "repository", UNKNOWN, "saved worktree unavailable");
            hint(r, UNKNOWN, "Run j resume --project with the same name for the next step");
        } else {
            if (!r->json && !r->row)
                puts("Run follow-up commands in the selected worktree. Check its push destination.");
            inspect(r, o, root, worktree.fd, seen);
            if (saved_worktree_unchanged(&worktree, root) != SAVED_WORKTREE_AVAILABLE)
                check(r, "repository", UNKNOWN, "saved worktree changed during inspection");
            saved_worktree_close(&worktree);
        }
    }
    free(h);
}

void departure_inspect(struct report *r, const char *project, struct session *seen)
{
    if (seen)
        *seen->root = 0;
    check(r, "live_remote", SKIPPED, "offline, cached refs may be stale");
    check(r, "scope", SKIPPED, "ignored files and submodules excluded");
    struct output *o = malloc(sizeof *o);
    if (!o)
        check(r, "runtime", UNKNOWN, "out of memory");
    else if (project)
        inspect_saved(r, o, project, seen);
    else
        inspect(r, o, ".", -1, seen);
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
    r.follow = r.json;
    if (r.json)
        begin(&r);
    else
        puts("Jalonne | Departure check");
    departure_inspect(&r, project, NULL);
    if (r.json)
        return end(&r);
    if (!project)
        puts("Cached refs only. Push destination may differ. Try j receipt.");
    else if (!r.code)
        puts("Cached refs only. Push destination may differ. Run j receipt there.");
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r.code;
}
