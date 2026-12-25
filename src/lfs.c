#include "lfs.h"
#include <stdlib.h>
#include <string.h>

/* Git LFS never reads a larger file as a pointer. A full batch of scripts fits in
 * one reply of Git. */
enum { BATCH = 16, POINTER_LIMIT = 1024, SCRIPT_LIMIT = 64 * 1024 };
_Static_assert((int)BATCH * (int)SCRIPT_LIMIT <= (int)CAP, "a batch fits in one reply");
static const char digits[] = "0123456789";

struct blob {
    size_t size, index;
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
 * Leave blob->path NULL for anything but a regular file. A size of limit stands
 * for any larger one. */
static size_t sized_record(struct output *o, size_t pos, size_t width, size_t limit,
                           struct blob *blob)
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
    blob->size = length > 8 ? limit : strtoul(size, NULL, 10);
    if (blob->size > limit)
        blob->size = limit;
    memcpy(blob->oid, oid, width);
    blob->oid[width] = 0;
    blob->path = tab + 1;
    return n;
}

/* Receives the complete content of paths[index], valid only during the call. */
typedef void (*content_visitor)(void *context, size_t index, const char *data, size_t size);

/* Pass each regular file of at most BATCH paths that is smaller than limit to visit.
 * Return false when a file could not be read. */
static bool inspect(struct output *o, char *commit, char *const paths[], size_t count,
                    size_t limit, content_visitor visit, void *context)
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
        n = sized_record(o, pos, width, limit, &blob);
        if (!n)
            return false;
        for (size_t i = 0; blob.path && blob.size < limit && i < count; i++)
            if (!strcmp(paths[i], blob.path) && found < BATCH) {
                blobs[found] = blob;
                blobs[found++].index = i;
                break;
            }
    }
    for (size_t i = 0; i < found; i++) {
        show[1 + i] = blobs[i].oid;
        total += blobs[i].size;
    }
    /* Git writes blobs one after the other, without a separator. */
    if (total && (git_run(o, show) || o->len != total))
        return false;
    const char *data = o->data;
    for (size_t i = 0; i < found; data += blobs[i++].size)
        visit(context, blobs[i].index, data, blobs[i].size);
    return true;
}

struct pointer_search {
    struct report *r;
    char *const *paths;
};

static void report_pointer(void *context, size_t index, const char *data, size_t size)
{
    const struct pointer_search *search = context;
    struct report *r = search->r;
    if (!pointer(data, size))
        return;
    /* Report the caller's spelling, which outlives the reply of Git. */
    r->hint = "only a Git LFS pointer is in this commit; its content was not verified";
    check(r, "lfs_content", SKIPPED, search->paths[index]);
}

void lfs_pointers(struct report *r, struct output *o, char *commit,
                  char *const paths[], size_t count)
{
    bool complete = true;
    for (size_t first = 0; complete && first < count; first += BATCH) {
        struct pointer_search search = {r, paths + first};
        complete = inspect(o, commit, paths + first,
                           count - first < BATCH ? count - first : BATCH,
                           POINTER_LIMIT, report_pointer, &search);
    }
    if (!complete)
        check(r, "lfs_content", SKIPPED, "some required files not checked for Git LFS pointers");
}

#define MARKED "a UTF-8 byte order mark comes before #!"
#define RETURNED "the first line ends with a carriage return"
#define NO_START "; the script may not start on Linux or macOS"

/* A byte order mark or a carriage return can each stop a script from starting. */
static void note_script(void *context, size_t index, const char *data, size_t size)
{
    const char **notes = context;
    bool marked = size >= 3 && !memcmp(data, "\xef\xbb\xbf", 3);
    if (marked) {
        data += 3;
        size -= 3;
    }
    bool script = size >= 2 && !memcmp(data, "#!", 2);
    const char *end = script ? memchr(data, '\n', size) : NULL;
    bool returned = end && end[-1] == '\r';
    notes[index] = NULL;
    if (script && marked)
        notes[index] = returned ? MARKED " and " RETURNED NO_START : MARKED NO_START;
    else if (returned)
        notes[index] = "first line ends with a carriage return" NO_START;
}

void script_line_ends(struct output *o, char *commit, char *const paths[],
                      const char *notes[], size_t count)
{
    for (size_t i = 0; i < count; i++)
        notes[i] = "first line not checked for a carriage return: "
                   "file too large, or a Git object unreadable";
    bool complete = true;
    for (size_t first = 0; complete && first < count; first += BATCH)
        complete = inspect(o, commit, paths + first,
                           count - first < BATCH ? count - first : BATCH,
                           SCRIPT_LIMIT, note_script, notes + first);
}
