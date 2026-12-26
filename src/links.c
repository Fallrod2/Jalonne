#define _POSIX_C_SOURCE 200809L
#include "links.h"
#include "modules.h"
#include "rules.h"
#include "snapshot.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

/* No supported system can create a link with a target of TARGET bytes or more. */
enum { MAX_LINKS = 16384, TARGET = 4096 };

struct link {
    char id[65];
    size_t depth; /* Folders above the link, up to the root. */
};

/* Links found so far, plus the ls-tree record being read. */
struct listing {
    struct link *items;
    size_t count, capacity, width, used, depth;
    bool path, named;
    char head[80];
};

static int add_link(struct listing *l)
{
    if (l->count == l->capacity) {
        size_t capacity = l->capacity ? 2 * l->capacity : 64;
        struct link *items = capacity > MAX_LINKS ? NULL :
                             realloc(l->items, capacity * sizeof *items);
        if (!items)
            return -1;
        l->items = items;
        l->capacity = capacity;
    }
    struct link *link = &l->items[l->count++];
    memcpy(link->id, l->head + sizeof "120000 blob " - 1, l->width);
    link->id[l->width] = 0;
    link->depth = l->depth;
    return 0;
}

/* Keep only the links, so that the size of the tree does not matter. */
static int scan_listing(void *context, const char *data, size_t len)
{
    struct listing *l = context;
    for (size_t i = 0; i < len; i++) {
        char c = data[i];
        if (l->path && c) {
            l->named = true;
            l->depth += c == '/';
        } else if (l->path) {
            if (!l->named || (!strncmp(l->head, "120000 ", 7) && add_link(l)))
                return -1;
            l->path = l->named = false;
            l->used = l->depth = 0;
        } else if (c == '\t') {
            l->head[l->used] = 0;
            if (!tree_header(l->head, l->head + l->used, l->width))
                return -1;
            l->path = true;
        } else {
            if (l->used == sizeof l->head - 1)
                return -1;
            l->head[l->used++] = c;
        }
    }
    return 0;
}

/* Follow the text only. The depth starts at the folder that holds the link. */
static bool climbs(const char *target, size_t depth, const char *separators)
{
    while (*target) {
        size_t n = strcspn(target, separators);
        if (n == 2 && !strncmp(target, "..", 2)) {
            if (!depth--)
                return true;
        } else if (n && !(n == 1 && *target == '.'))
            depth++;
        target += n + (target[n] != 0);
    }
    return false;
}

/* A backslash and a drive letter mean something on Windows only. Elsewhere they are part
 * of a name, so also judge the text as the system that ignores them would. */
static bool leaves(const char *target, size_t depth)
{
    return *target == '/' || *target == '\\' || drive_path(target) ||
           climbs(target, depth, "/") ||
           (strchr(target, '\\') && climbs(target, depth, "/\\"));
}

/* The cat-file --batch record being read. Git answers in the order asked. */
struct contents {
    const struct link *links;
    size_t count, at, used, kept;
    unsigned long long left;
    bool body, large, absent;
    unsigned found;
    char head[128], text[TARGET];
};

static int read_header(struct contents *c)
{
    c->head[c->used] = 0;
    if (c->at == c->count || strlen(c->head) != c->used)
        return -1;
    const char *id = c->links[c->at].id, *rest = c->head + strlen(id);
    if (strncmp(c->head, id, strlen(id)))
        return -1;
    c->used = 0;
    if (!strcmp(rest, " missing")) { /* As in a partial clone. */
        c->absent = true;
        c->at++;
        return 0;
    }
    size_t digits = strncmp(rest, " blob ", 6) ? 0 : strspn(rest + 6, "0123456789");
    if (!digits || digits > 18 || rest[6 + digits])
        return -1;
    c->left = strtoull(rest + 6, NULL, 10);
    c->large = c->left >= TARGET;
    c->kept = 0;
    c->body = true;
    return 0;
}

static int scan_contents(void *context, const char *data, size_t len)
{
    struct contents *c = context;
    for (size_t i = 0; i < len;) {
        if (c->body && c->left) {
            size_t n = len - i < c->left ? len - i : (size_t)c->left;
            if (!c->large) {
                memcpy(c->text + c->kept, data + i, n);
                c->kept += n;
            }
            c->left -= n;
            i += n;
            continue;
        }
        char byte = data[i++];
        if (c->body) {
            if (byte != '\n')
                return -1;
            /* A checkout ends the target at the first NUL, and so does this. */
            c->text[c->kept] = 0;
            if (c->large)
                c->found |= LINKS_UNREAD;
            else if (leaves(c->text, c->links[c->at].depth))
                c->found |= LINKS_OUTSIDE;
            c->at++;
            c->body = false;
        } else if (byte == '\n') {
            if (read_header(c))
                return -1;
        } else {
            if (c->used == sizeof c->head - 1)
                return -1;
            c->head[c->used++] = byte;
        }
    }
    return 0;
}

static unsigned judge(struct output *o, int dirfd, const char *commit,
                      const struct listing *l)
{
    size_t line = l->width + 1, first = 0;
    char *ids = malloc(l->count * line);
    if (!ids)
        return LINKS_UNREAD;
    for (size_t i = 0; i < l->count; i++) {
        memcpy(ids + i * line, l->items[i].id, l->width);
        ids[i * line + l->width] = '\n';
    }
    unsigned found = 0;
    bool absent = false, damaged = false;
    while (first < l->count) {
        size_t sent;
        struct contents c = {.links = l->items + first, .count = l->count - first};
        int rc = git_feed(o, dirfd, (char *const[]){"cat-file", "--batch", "--buffer", NULL},
                          ids + first * line, c.count * line, &sent, scan_contents, &c);
        if (rc || !sent || c.at != sent / line || c.used || c.body) {
            found |= LINKS_UNREAD;
            break;
        }
        found |= c.found;
        absent |= c.absent;
        damaged |= o->warned; /* Git also calls an unreadable object missing. */
        first += c.at;
    }
    free(ids);
    if (absent && !damaged && !(found & LINKS_UNREAD) &&
        only_unfetched(o, dirfd, ".", commit, NULL))
        found |= LINKS_UNFETCHED;
    return absent ? found | LINKS_UNREAD : found;
}

unsigned outside_links(struct output *o, int dirfd, const char *commit)
{
    struct listing l = {.width = strlen(commit)};
    unsigned found = LINKS_UNREAD;
    /* A full ID always names the object, even if a branch or tag has that name.
     * Git warns about such a ref, and a warning would discard the listing. */
    if (!git_stream(o, dirfd, (char *const[]){"-c", "core.warnAmbiguousRefs=false",
                    "ls-tree", "-r", "-z", "--full-tree", (char *)commit, NULL},
                    scan_listing, &l) &&
        !o->warned && !l.used && !l.path)
        found = l.count ? judge(o, dirfd, commit, &l) : 0;
    free(l.items);
    return found;
}
