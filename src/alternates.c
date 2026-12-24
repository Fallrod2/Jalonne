#define _POSIX_C_SOURCE 200809L
#include "alternates.h"
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

/* Git ignores lists nested below LEVELS. The other limits only bound the work. */
enum { LEVELS = 5, ENTRIES = 256, LIST_LIMIT = 1024 * 1024 };

struct chain {
    struct { dev_t device; ino_t inode; } seen[ENTRIES + 1];
    size_t stores, entries;
};

/* Decode a C-style quoted path. dest can be NULL, or p to decode in place.
 * Return the end of the quoted text, or NULL if Git would read it literally. */
static char *unquote(char *p, char *dest)
{
    static const char names[] = "abfnrtv\\\"", values[] = "\a\b\f\n\r\t\v\\\"";
    for (p++; *p != '"';) {
        char c = *p++;
        if (c == '\\' && *p) {
            const char *name = strchr(names, *p);
            if (name)
                c = values[name - names];
            else if (*p >= '0' && *p <= '3' && p[1] >= '0' && p[1] <= '7' &&
                     p[2] >= '0' && p[2] <= '7') {
                c = (char)((*p - '0') * 64 + (p[1] - '0') * 8 + p[2] - '0');
                p += 2;
            } else
                return NULL;
            p++;
        } else if (!c || c == '\\')
            return NULL;
        if (dest)
            *dest++ = c;
    }
    if (dest)
        *dest = 0;
    return p + 1;
}

/* Take one entry, empty for a comment, and return the rest of the list. */
static char *next_entry(char *p, char separator, const char **entry)
{
    char *end = *p == '"' ? unquote(p, NULL) : NULL;
    *entry = *p == '#' ? "" : p;
    if (end)
        unquote(p, p);
    else if (!(end = strchr(p, separator)))
        end = p + strlen(p);
    if (*end)
        *end++ = 0;
    return end;
}

/* False if this store is already part of the chain, as with a cycle. */
static bool remember(struct chain *c, const struct stat *st)
{
    for (size_t i = 0; i < c->stores; i++)
        if (c->seen[i].device == st->st_dev && c->seen[i].inode == st->st_ino)
            return false;
    c->seen[c->stores].device = st->st_dev;
    c->seen[c->stores++].inode = st->st_ino;
    return true;
}

/* Set list to NULL without a file. The caller frees it. */
static bool read_list(int store, char **list)
{
    static const char name[] = "info/alternates";
    struct stat st;
    *list = NULL;
    if (fstatat(store, name, &st, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT;
    int fd = openat(store, name, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
        return false;
    bool complete = false;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size <= LIST_LIMIT &&
        (*list = malloc((size_t)st.st_size + 1))) {
        size_t used = 0;
        ssize_t n;
        do {
            n = read(fd, *list + used, (size_t)st.st_size - used);
            if (n > 0)
                used += (size_t)n;
        } while (n > 0 || (n < 0 && errno == EINTR));
        (*list)[used] = 0;
        complete = !n;
    }
    close(fd);
    return complete;
}

/* Git reads no pack from a directory it cannot list. A store can lack one. */
static bool packs_listed(int store)
{
    struct stat st;
    if (fstatat(store, "pack", &st, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT;
    int packs = openat(store, "pack", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (packs < 0)
        return false;
    close(packs);
    return true;
}

/* Relative entries start at base. Walk in Git's order to agree on nesting. */
static bool follow(struct chain *c, int base, char *list, char separator, int level)
{
    if (*list && level > LEVELS)
        return false;
    while (*list) {
        const char *entry;
        list = next_entry(list, separator, &entry);
        if (!*entry)
            continue;
        if (c->entries++ == ENTRIES)
            return false;
        int store = openat(base, entry, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (store < 0)
            return false;
        struct stat st;
        char *nested = NULL;
        bool complete = !fstat(store, &st) &&
                        (!remember(c, &st) ||
                         (packs_listed(store) && read_list(store, &nested) &&
                          (!nested || follow(c, store, nested, '\n', level + 1))));
        free(nested);
        close(store);
        if (!complete)
            return false;
    }
    return true;
}

static bool inspect(struct output *o, int dirfd, int top, int objects)
{
    const char *variable = getenv("GIT_ALTERNATE_OBJECT_DIRECTORIES");
    char *list, *inherited = NULL;
    struct stat st;
    bool complete = read_list(objects, &list);
    if (complete && (list || (variable && *variable))) {
        /* Any lookup makes Git visit the stores. If a dead mount blocks it, its
         * time limit ends the inspection before this process opens them. */
        static char absent[] = "1111111111111111111111111111111111111111";
        int rc = dirfd >= 0 ? GIT_AT(o, dirfd, "cat-file", "-e", absent) :
                              GIT(o, "cat-file", "-e", absent);
        struct chain c = {0};
        complete = rc >= 0 && !fstat(objects, &st) && remember(&c, &st) &&
                   (!variable || (top >= 0 && (inherited = strdup(variable)) &&
                                  follow(&c, top, inherited, ':', 0))) &&
                   (!list || follow(&c, objects, list, '\n', 0));
    }
    free(inherited);
    free(list);
    return complete;
}

bool alternates_available_at(struct output *o, int dirfd, const char *cdup,
                             const char *path)
{
    int from = dirfd >= 0 ? dirfd : AT_FDCWD;
    int top = openat(from, *cdup ? cdup : ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    int objects = openat(from, path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    bool complete = objects >= 0 && inspect(o, dirfd, top, objects);
    if (top >= 0)
        close(top);
    if (objects >= 0)
        close(objects);
    return complete;
}

bool alternates_available(struct output *o, int dirfd)
{
    /* The first line leads to the top of the worktree, where Git resolves
     * relative entries of its environment. It is empty at the top. */
    int rc = dirfd >= 0 ?
        GIT_AT(o, dirfd, "rev-parse", "--show-cdup", "--git-path", "objects") :
        GIT(o, "rev-parse", "--show-cdup", "--git-path", "objects");
    char *path = rc ? NULL : memchr(o->data, '\n', o->len);
    if (!path || o->data[o->len - 1] != '\n' || memchr(o->data, 0, o->len))
        return false;
    *path++ = 0;
    o->data[o->len - 1] = 0;
    return alternates_available_at(o, dirfd, o->data, path);
}
