#define _POSIX_C_SOURCE 200809L
#include "missing.h"
#include "rules.h"
#include "snapshot.h"
#include <dirent.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char other_case[] = "this revision has the path with different letter case";
static const char ignored[] = "in the working tree, but ignored by Git and not in this revision";
static const char uncommitted[] = "in the working tree, but not in this revision";

static char lower(char c)
{
    return c >= 'A' && c <= 'Z' ? (char)(c + ('a' - 'A')) : c;
}

/* ASCII letters only. Other scripts would need locale or Unicode tables. */
static bool same_letters(const char *a, const char *b)
{
    while (*a && lower(*a) == lower(*b)) {
        a++;
        b++;
    }
    return *a == *b;
}

static bool complete(const struct output *listing, size_t width)
{
    const char *name;
    for (size_t pos = 0, n; pos < listing->len; pos += n + 1)
        if (!(n = tree_record(listing, pos, width, &name)))
            return false;
    return true;
}

/* True for an entry with the exact name, as something else: give no reason. */
static bool listed(const struct output *listing, const char *path, const char **hint)
{
    for (size_t pos = 0; pos < listing->len; pos += strlen(listing->data + pos) + 1) {
        const char *record = listing->data + pos, *name = strchr(record, '\t') + 1;
        if (!strcmp(name, path)) {
            *hint = NULL;
            return true;
        }
        if ((!strncmp(record, "100644 ", 7) || !strncmp(record, "100755 ", 7)) &&
            same_letters(name, path))
            *hint = other_case;
    }
    return false;
}

/* Open the top level only if Git finds the same repository from there and can
 * look up names without writing. */
static int open_root(struct output *o)
{
    if (!saved_git_allowed() || GIT(o, "rev-parse", "--show-toplevel", "--absolute-git-dir"))
        return -1;
    char *expected = strdup(o->data), *end = expected ? strchr(expected, '\n') : NULL;
    int fd = -1;
    if (end) {
        *end = 0;
        fd = open(expected, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        *end = '\n';
    }
    if (fd >= 0 && (GIT_AT(o, fd, "rev-parse", "--show-toplevel", "--absolute-git-dir") ||
                    strcmp(o->data, expected))) {
        close(fd);
        fd = -1;
    }
    free(expected);
    if (fd < 0)
        return -1;
    /* A lookup can expand a sparse index, and Git then writes tree objects. */
    int sparse = GIT_AT(o, fd, "config", "--type=bool", "--get", "index.sparse");
    if (sparse != 1 && (sparse || strcmp(o->data, "false\n"))) {
        close(fd);
        return -1;
    }
    return fd;
}

/* On a file system that ignores case, opening a name proves nothing about its
 * spelling. True when the directory holds it in different letter case only. */
static bool respelled(int dir, const char *name)
{
    int fd = openat(dir, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    DIR *entries = fd >= 0 ? fdopendir(fd) : NULL;
    if (!entries) {
        if (fd >= 0)
            close(fd);
        return true;
    }
    bool other = false;
    for (struct dirent *entry; (entry = readdir(entries));) {
        if (!strcmp(entry->d_name, name)) {
            other = false;
            break;
        }
        other = other || same_letters(entry->d_name, name);
    }
    closedir(entries);
    return other;
}

/* Follow no symlink, as Git tracks nothing below one. */
static bool regular_at(int root, const char *path)
{
    char name[1024];
    struct stat st;
    int dir = root;
    bool found = false;
    for (;;) {
        size_t n = strcspn(path, "/");
        if (n >= sizeof name)
            break;
        memcpy(name, path, n);
        name[n] = 0;
        if (!path[n]) {
            found = !fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW) && S_ISREG(st.st_mode) &&
                    !respelled(dir, name);
            break;
        }
        int next = openat(dir, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (next >= 0 && respelled(dir, name)) {
            close(next);
            next = -1;
        }
        if (dir != root)
            close(dir);
        dir = next;
        if (dir < 0)
            return false;
        path += n + 1;
    }
    if (dir != root)
        close(dir);
    return found;
}

/* Git must report the same bytes: a file system may ignore case or accents, and
 * a file inside another repository is not listed. False when a lookup fails. */
static bool worktree(struct output *o, int root, const char *path, const char **hint)
{
    char *arg = (char *)path;
    if (GIT_AT(o, root, "ls-files", "-z", "-t", "--cached", "--others", "--", arg))
        return false;
    if (o->len != strlen(path) + 3 || o->data[1] != ' ' || strcmp(o->data + 2, path))
        return true;
    if (o->data[0] == 'H') {
        *hint = uncommitted;
        return true;
    }
    if (o->data[0] != '?')
        return true;
    if (GIT_AT(o, root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard",
               "--", arg))
        return false;
    if (!o->len)
        *hint = uncommitted;
    else if (o->len == strlen(path) + 1 && !strcmp(o->data, path))
        *hint = ignored;
    return true;
}

void missing_hints(const struct output *listing, size_t width, const char *const paths[],
                   const char *hints[], size_t count)
{
    struct output *scratch = NULL; /* The caller may still need the listing. */
    int root = -1;
    bool usable = listing && complete(listing, width);
    for (size_t i = 0; i < count; i++) {
        hints[i] = NULL;
        if (!paths[i] || (usable && listed(listing, paths[i], &hints[i])) || hints[i])
            continue;
        if (!scratch) {
            scratch = malloc(sizeof *scratch);
            if (!scratch)
                continue;
            root = open_root(scratch);
        }
        /* Stop after a failure so that a stuck Git costs one time limit. */
        if (root >= 0 && regular_at(root, paths[i]) &&
            !worktree(scratch, root, paths[i], &hints[i])) {
            close(root);
            root = -1;
        }
    }
    if (root >= 0)
        close(root);
    free(scratch);
}
