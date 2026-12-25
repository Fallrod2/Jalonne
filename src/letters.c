#define _XOPEN_SOURCE 700
#include "letters.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

/* COMPARED bounds the work for many accented names in one folder, SEARCHED the bytes read
 * for tracked names that share an entry. */
enum { MAX_DEPTH = 64, MAX_ENTRIES = 1000000, MAX_COMPARED = 10000000, MAX_PATH = 4096 };
#define MAX_SEARCHED ((size_t)512 * 1024 * 1024)

enum letter { LETTER_OTHER, LETTER_UPPER, LETTER_LOWER, LETTER_CASELESS };

/* Letters that have a decomposed form. In a paired range, capitals have the parity of
 * its first character. Whatever is not listed is never judged. */
static const struct {
    unsigned first, last;
    enum { UPPER, LOWER, PAIRED, CASELESS } kind;
} ranges[] = {
    {0x00C0, 0x00D6, UPPER}, {0x00D8, 0x00DE, UPPER}, {0x00E0, 0x00F6, LOWER},
    {0x00F8, 0x00FF, LOWER}, {0x0100, 0x0137, PAIRED}, {0x0139, 0x0148, PAIRED},
    {0x014A, 0x0177, PAIRED}, {0x0178, 0x0178, UPPER}, {0x0179, 0x017E, PAIRED},
    {0x01A0, 0x01A1, PAIRED}, {0x01AF, 0x01B0, PAIRED}, {0x01CD, 0x01DC, PAIRED},
    {0x01DE, 0x01EF, PAIRED}, {0x01F8, 0x021F, PAIRED}, {0x0226, 0x0233, PAIRED},
    {0x0386, 0x038F, UPPER}, {0x0391, 0x03AB, UPPER}, {0x03AC, 0x03CE, LOWER},
    {0x0400, 0x042F, UPPER}, {0x0430, 0x045F, LOWER}, {0x0620, 0x064A, CASELESS},
    {0x1100, 0x1112, CASELESS}, {0x1E00, 0x1E95, PAIRED}, {0x1EA0, 0x1EFF, PAIRED},
    {0x3041, 0x30FF, CASELESS}, {0xAC00, 0xD7A3, CASELESS},
};

static enum letter letter(unsigned c)
{
    if (c < 0x80)
        return c >= 'A' && c <= 'Z' ? LETTER_UPPER : c >= 'a' && c <= 'z' ? LETTER_LOWER :
               LETTER_OTHER;
    for (size_t i = 0; i < sizeof ranges / sizeof *ranges; i++)
        if (c >= ranges[i].first && c <= ranges[i].last)
            return ranges[i].kind == UPPER ? LETTER_UPPER :
                   ranges[i].kind == LOWER ? LETTER_LOWER :
                   ranges[i].kind == CASELESS ? LETTER_CASELESS :
                   (c - ranges[i].first) % 2 ? LETTER_LOWER : LETTER_UPPER;
    return LETTER_OTHER;
}

/* Accents, and the parts after the first of a decomposed Hangul syllable. */
static bool combining(unsigned c)
{
    return (c >= 0x0300 && c <= 0x036F) || (c >= 0x0653 && c <= 0x0655) ||
           (c >= 0x1160 && c <= 0x11FF) || c == 0x3099 || c == 0x309A;
}

/* The next character. An invalid byte stands for itself, above every character. */
static unsigned next_character(const char **text)
{
    const unsigned char *p = (const unsigned char *)*text;
    unsigned c = *p++, more = c < 0xC2 ? 0 : c < 0xE0 ? 1 : c < 0xF0 ? 2 : c < 0xF5 ? 3 : 0;
    if (c >= 0x80 && !more)
        c += 0x110000;
    else if (more) {
        unsigned value = c & (0x3F >> more);
        for (unsigned i = 0; i < more; i++) {
            if ((p[i] & 0xC0) != 0x80) {
                *text = (const char *)p;
                return c + 0x110000;
            }
            value = value << 6 | (p[i] & 0x3F);
        }
        p += more;
        c = value;
    }
    *text = (const char *)p;
    return c;
}

/* The next character without the accents that follow it, or 0 at the end. */
static unsigned next_letter(const char **text, bool *accented)
{
    unsigned c = **text ? next_character(text) : 0;
    *accented = false;
    for (const char *after = *text; c && *after && combining(next_character(&after));) {
        *accented = true;
        *text = after;
    }
    return c;
}

enum letter_case compare_letters(const char *tracked, const char *present)
{
    enum letter_case result = LETTERS_SAME;
    for (;;) {
        bool ignored;
        unsigned a = next_letter(&tracked, &ignored), b = next_letter(&present, &ignored);
        if (a == b) {
            if (!a)
                return result;
            continue;
        }
        if (!a || !b)
            return LETTERS_UNKNOWN;
        enum letter x = letter(a), y = letter(b);
        if (!x || !y || (x != y && (x == LETTER_CASELESS || y == LETTER_CASELESS)))
            result = LETTERS_UNKNOWN;
        else if (x != y && result == LETTERS_SAME)
            result = LETTERS_CHANGED;
    }
}

/* A key that every spelling of one entry shares: small ASCII letters, and a slash, which
 * no name contains, for each other or accented letter. It is no longer than the name. */
static void fold_name(const char *name, char *key)
{
    bool accented;
    for (unsigned c; (c = next_letter(&name, &accented));)
        *key++ = accented || c >= 0x80 ? '/' : c >= 'A' && c <= 'Z' ? (char)(c + 32) : (char)c;
    *key = 0;
}

struct entry {
    char *key; /* Followed by the name, in the same allocation. */
    const char *name;
    ino_t inode;
};

/* A folder on the way to the current path. */
struct folder {
    int fd; /* Negative if nothing can be compared there. */
    size_t length; /* Of its path with the final slash, in the index. */
    bool renamed; /* It or a folder above has another letter case. */
    struct entry *entries;
    size_t count;
};

struct walk {
    const char *paths;
    size_t length, entries, compared, searched;
    enum letter_case result;
    char path[MAX_PATH]; /* The current path of the index. */
    struct folder folders[MAX_DEPTH + 1];
    size_t depth;
};

static int entry_order(const void *left, const void *right)
{
    const struct entry *a = left, *b = right;
    int order = strcmp(a->key, b->key);
    return order ? order : strcmp(a->name, b->name);
}

static bool add_entry(struct folder *folder, size_t *size, const struct dirent *found)
{
    if (folder->count == *size) {
        size_t wanted = *size ? 2 * *size : 64;
        struct entry *grown = realloc(folder->entries, wanted * sizeof *grown);
        if (!grown)
            return false;
        folder->entries = grown;
        *size = wanted;
    }
    size_t length = strlen(found->d_name) + 1;
    char *key = malloc(2 * length);
    if (!key)
        return false;
    fold_name(found->d_name, key);
    memcpy(key + length, found->d_name, length);
    folder->entries[folder->count++] = (struct entry){key, key + length, found->d_ino};
    return true;
}

/* Read the names in an open folder. */
static bool read_folder(struct walk *w, struct folder *folder)
{
    int fd = openat(folder->fd, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    DIR *dir = fd < 0 ? NULL : fdopendir(fd);
    if (!dir) {
        if (fd >= 0)
            close(fd);
        return false;
    }
    size_t size = 0;
    bool complete = false;
    for (;;) {
        errno = 0;
        const struct dirent *found = readdir(dir);
        if (!found) {
            complete = !errno;
            break;
        }
        if (!strcmp(found->d_name, ".") || !strcmp(found->d_name, ".."))
            continue;
        if (++w->entries > MAX_ENTRIES || !add_entry(folder, &size, found))
            break;
    }
    closedir(dir);
    if (folder->count)
        qsort(folder->entries, folder->count, sizeof *folder->entries, entry_order);
    return complete;
}

static void leave_folder(struct walk *w)
{
    struct folder *folder = &w->folders[--w->depth];
    for (size_t i = 0; i < folder->count; i++)
        free(folder->entries[i].key);
    free(folder->entries);
    if (w->depth && folder->fd >= 0) /* The caller owns the first one. */
        close(folder->fd);
}

/* Open a folder that the index names below the last one. */
static void enter_folder(struct walk *w, int fd, size_t length, bool renamed)
{
    struct folder *folder = &w->folders[w->depth++];
    *folder = (struct folder){.fd = fd, .length = length, .renamed = renamed};
    if (fd >= 0 && !read_folder(w, folder)) {
        w->result = LETTERS_UNKNOWN;
        if (w->depth > 1)
            close(fd);
        folder->fd = -1;
    }
}

static char small(char c)
{
    return c >= 'A' && c <= 'Z' ? (char)(c + 32) : c;
}

/* Whether the index has the folder that ends at length in w->path, in any ASCII letter
 * case, with exactly this name in it. One pass over the index: such names are rare. */
static bool also_tracked(struct walk *w, size_t length, const char *name)
{
    size_t rest = strlen(name);
    if (w->length > MAX_SEARCHED - w->searched)
        return false;
    w->searched += w->length;
    for (size_t i = 0; i < w->length; i += strlen(w->paths + i) + 1) {
        const char *path = w->paths + i;
        size_t n = 0;
        while (n < length && small(path[n]) == small(w->path[n]))
            n++;
        if (n == length && !strncmp(path + n, name, rest) &&
            (!path[n + rest] || path[n + rest] == '/'))
            return true;
    }
    return false;
}

/* Find the entry that a tracked name without an exact match opens. NULL if it is not
 * the only one that can be. */
static const struct entry *other_spelling(struct walk *w, const struct folder *folder,
                                          const char *key, const struct stat *st)
{
    size_t low = 0, high = folder->count;
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        if (strcmp(folder->entries[middle].key, key) < 0)
            low = middle + 1;
        else
            high = middle;
    }
    const struct entry *found = NULL;
    bool plain = !strchr(key, '/'); /* Then the key alone identifies it. */
    for (; low < folder->count && !strcmp(folder->entries[low].key, key); low++) {
        const struct entry *entry = &folder->entries[low];
        if (++w->compared > MAX_COMPARED)
            return NULL;
        if (!plain && entry->inode != st->st_ino)
            continue;
        if (found)
            return NULL;
        found = entry;
    }
    return found;
}

/* Compare the last name in w->path, of a folder or not, with the names in the last folder.
 * present tells whether it opens an entry there. */
static enum letter_case check_name(struct walk *w, const char *name, bool is_folder,
                                   bool *present)
{
    const struct folder *folder = &w->folders[w->depth - 1];
    char key[MAX_PATH];
    fold_name(name, key);
    struct entry wanted = {.key = key, .name = name};
    *present = folder->fd >= 0 && folder->count &&
               bsearch(&wanted, folder->entries, folder->count, sizeof wanted, entry_order);
    if (folder->fd < 0 || *present)
        return LETTERS_SAME;
    struct stat st;
    if (fstatat(folder->fd, name, &st, AT_SYMLINK_NOFOLLOW))
        /* Git itself reports a deleted entry. */
        return errno == ENOENT ? LETTERS_SAME : LETTERS_UNKNOWN;
    *present = true;
    const struct entry *entry = other_spelling(w, folder, key, &st);
    enum letter_case found = entry ? compare_letters(name, entry->name) : LETTERS_UNKNOWN;
    /* Git never reports a folder that it tracks in two letter cases, although some of its
     * files are then on disk below a name that Git does not have for them. */
    if (found == LETTERS_SAME || is_folder)
        return found;
    /* Two tracked files that share one entry were not renamed. Git compares it with both. */
    if (entry && also_tracked(w, folder->length, entry->name))
        return LETTERS_SAME;
    return w->searched + w->length > MAX_SEARCHED ? LETTERS_UNKNOWN : found;
}

/* Whether an open folder holds nothing but folders. Finder leaves its own file behind.
 * Closes fd. */
static bool only_folders(struct walk *w, int fd, size_t depth)
{
    DIR *dir = fd < 0 ? NULL : fdopendir(fd);
    if (!dir) {
        if (fd >= 0)
            close(fd);
        return false;
    }
    bool only = depth <= MAX_DEPTH;
    while (only) {
        errno = 0;
        const struct dirent *found = readdir(dir);
        if (!found) {
            only = !errno;
            break;
        }
        const char *name = found->d_name;
        if (!strcmp(name, ".") || !strcmp(name, "..") || !strcmp(name, ".DS_Store"))
            continue;
        only = ++w->entries <= MAX_ENTRIES &&
               only_folders(w, openat(dirfd(dir), name,
                                      O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC),
                            depth + 1);
    }
    closedir(dir);
    return only;
}

/* A sparse index names a folder outside the checkout without its paths, so nothing can
 * be compared if files are there. Git tracks no empty folder, such as one left for a
 * submodule. */
static void check_collapsed(struct walk *w)
{
    const struct folder *folder = &w->folders[w->depth - 1];
    if (folder->count &&
        !only_folders(w, openat(folder->fd, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC), w->depth))
        w->result = LETTERS_UNKNOWN;
}

/* Compare the names in a path that the path before it did not have. */
static void check_path(struct walk *w, const char *path, size_t size)
{
    while (w->depth > 1 && strncmp(path, w->path, w->folders[w->depth - 1].length))
        leave_folder(w);
    if (size > sizeof w->path) {
        w->result = LETTERS_UNKNOWN;
        return;
    }
    memcpy(w->path, path, size);
    for (;;) {
        const struct folder *parent = &w->folders[w->depth - 1];
        char *name = w->path + parent->length, *slash = strchr(name, '/');
        if (slash)
            *slash = 0;
        bool present, renamed = parent->renamed;
        enum letter_case found = check_name(w, name, slash != NULL, &present);
        if (found == LETTERS_UNKNOWN)
            w->result = found;
        renamed |= found == LETTERS_CHANGED;
        if (!slash) { /* A folder of another name counts once it holds a tracked entry. */
            if (present && renamed)
                w->result = LETTERS_CHANGED;
            return;
        }
        if (w->depth > MAX_DEPTH) {
            *slash = '/';
            w->result = LETTERS_UNKNOWN;
            return;
        }
        int fd = parent->fd < 0 ? -1 :
                 openat(parent->fd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        /* Git reports files behind a link, or in place of their folder, as deleted. */
        if (fd < 0 && parent->fd >= 0 && errno != ENOENT && errno != ENOTDIR && errno != ELOOP)
            w->result = LETTERS_UNKNOWN;
        *slash = '/';
        enter_folder(w, fd, (size_t)(slash - w->path) + 1, renamed);
        if (!slash[1]) {
            check_collapsed(w);
            return;
        }
    }
}

enum letter_case tracked_letters(const char *paths, size_t length, int root)
{
    if (!length)
        return LETTERS_SAME;
    struct walk *w = paths[length - 1] ? NULL : malloc(sizeof *w);
    if (!w)
        return LETTERS_UNKNOWN;
    w->paths = paths;
    w->length = length;
    w->entries = w->compared = w->searched = w->depth = 0;
    w->result = LETTERS_SAME;
    *w->path = 0;
    enter_folder(w, root, 0, false);
    for (size_t i = 0, size; i < length && w->result != LETTERS_CHANGED; i += size) {
        size = strlen(paths + i) + 1;
        check_path(w, paths + i, size);
    }
    while (w->depth)
        leave_folder(w);
    enum letter_case result = w->result;
    free(w);
    return result;
}
