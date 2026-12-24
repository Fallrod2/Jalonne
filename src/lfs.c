#include "lfs.h"
#include <stdlib.h>
#include <string.h>

/* Git LFS never reads a larger file as a pointer. */
enum { BATCH = 16, POINTER_LIMIT = 1024 };
static const char digits[] = "0123456789";

struct blob {
    size_t size;
    char oid[65];
    char *path;
};

/* Consume text at the start of the remaining bytes. */
static bool skip(const char **p, size_t *left, const char *text)
{
    size_t n = strlen(text);
    if (*left < n || memcmp(*p, text, n))
        return false;
    *p += n;
    *left -= n;
    return true;
}

/* A version line, optional extension lines, then the ID and size of the content. */
static bool pointer(const char *p, size_t left)
{
    if (!skip(&p, &left, "version https://git-lfs.github.com/spec/v1\n") &&
        !skip(&p, &left, "version https://hawser.github.com/spec/v1\n"))
        return false;
    while (skip(&p, &left, "ext-")) {
        const char *end = memchr(p, '\n', left);
        if (!end)
            return false;
        left -= (size_t)(end + 1 - p);
        p = end + 1;
    }
    if (!skip(&p, &left, "oid sha256:"))
        return false;
    size_t n = 0;
    while (n < left && p[n] && strchr("0123456789abcdef", p[n]))
        n++;
    p += n;
    left -= n;
    if (n != 64 || !skip(&p, &left, "\nsize "))
        return false;
    for (n = 0; n < left && p[n] && strchr(digits, p[n]);)
        n++;
    return n && (n == left || (n + 1 == left && p[n] == '\n'));
}

/* Read one record of ls-tree -l at pos. Return its length, or 0 when it is
 * malformed or the size of a file is unknown, as for an object missing here.
 * Leave blob->path NULL for anything but a regular file small enough. */
static size_t sized_record(struct output *o, size_t pos, size_t width, struct blob *blob)
{
    char *record = o->data + pos, *tab = strchr(record, '\t');
    size_t n = strlen(record);
    blob->path = NULL;
    if (pos + n >= o->len || !tab || !tab[1])
        return 0;
    if (strncmp(record, "100644 blob ", 12) && strncmp(record, "100755 blob ", 12))
        return n;
    const char *oid = record + 12, *size = oid + width;
    if (strspn(oid, "0123456789abcdef") != width || *size != ' ')
        return 0;
    size += strspn(size, " ");
    size_t length = strspn(size, digits);
    if (!length || size + length != tab)
        return 0;
    blob->size = length > 4 ? POINTER_LIMIT : strtoul(size, NULL, 10);
    if (blob->size && blob->size < POINTER_LIMIT) {
        memcpy(blob->oid, oid, width);
        blob->oid[width] = 0;
        blob->path = tab + 1;
    }
    return n;
}

/* Return false when a file could not be read. */
static bool inspect(struct report *r, struct output *o, char *commit,
                    char *const paths[], size_t count)
{
    char *list[BATCH + 7] = {"ls-tree", "-z", "-l", "--full-tree", commit, "--"};
    char *show[BATCH + 2] = {"show"};
    struct blob blobs[BATCH];
    size_t found = 0, total = 0, width = strlen(commit);
    memcpy(list + 6, paths, count * sizeof *paths);
    if (width >= sizeof blobs->oid || git_run(o, list))
        return false;
    for (size_t pos = 0, n; pos < o->len; pos += n + 1) {
        struct blob blob;
        n = sized_record(o, pos, width, &blob);
        if (!n)
            return false;
        /* Report the caller's spelling, which outlives this reply. */
        for (size_t i = 0; blob.path && i < count; i++)
            if (!strcmp(paths[i], blob.path) && found < BATCH) {
                blobs[found] = blob;
                blobs[found++].path = paths[i];
                break;
            }
    }
    if (!found)
        return true;
    for (size_t i = 0; i < found; i++) {
        show[1 + i] = blobs[i].oid;
        total += blobs[i].size;
    }
    /* Git writes blobs one after the other, without a separator. */
    if (git_run(o, show) || o->len != total)
        return false;
    const char *data = o->data;
    for (size_t i = 0; i < found; data += blobs[i++].size)
        if (pointer(data, blobs[i].size)) {
            r->hint = "only a Git LFS pointer is in this commit; its content was not verified";
            check(r, "lfs_content", SKIPPED, blobs[i].path);
        }
    return true;
}

void lfs_pointers(struct report *r, struct output *o, char *commit,
                  char *const paths[], size_t count)
{
    bool complete = true;
    for (size_t first = 0; complete && first < count; first += BATCH)
        complete = inspect(r, o, commit, paths + first,
                           count - first < BATCH ? count - first : BATCH);
    if (!complete)
        check(r, "lfs_content", SKIPPED, "some required files not checked for Git LFS pointers");
}
