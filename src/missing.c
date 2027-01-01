#define _POSIX_C_SOURCE 200809L
#include "missing.h"
#include "names.h"
#include "snapshot.h"
#include <dirent.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char other_case[] = "this revision has the path with different letter case";
static const char accents[] =
    "this revision has the path with its accented letters stored in another form";
static const char ignored[] = "in the working tree, but ignored by Git and not in this revision";
static const char uncommitted[] = "in the working tree, but not in this revision";

static const char subfolder[] =
    "this revision has this path only in a subfolder; paths start at the repository root";

static const char added_extension[] = "this revision has this name with an added extension";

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

/* The modes that tree_header accepts. A regular file with the executable bit
 * satisfies every requirement, so it explains nothing. */
const char *entry_hint(const char *record)
{
    if (!strncmp(record, "040000 ", 7))
        return "this revision has a directory with this name; require a file inside it";
    if (!strncmp(record, "120000 ", 7))
        return "this revision has a symbolic link with this name, not a regular file";
    if (!strncmp(record, "160000 ", 7))
        return "this revision has a submodule with this name, not a regular file";
    if (!strncmp(record, "100644 ", 7))
        return "this revision has the file without the executable bit";
    return NULL;
}

/* A regular file whose name ends with a slash and the whole path. */
static bool in_subfolder(const char *record, const char *name, const char *path)
{
    size_t n = strlen(name), len = strlen(path);
    return (!strncmp(record, "100644 ", 7) || !strncmp(record, "100755 ", 7)) && n > len &&
           name[n - len - 1] == '/' && !strcmp(name + n - len, path);
}

/* A regular file at the same path with exactly one nonempty extra suffix. */
static bool with_extension(const char *record, const char *name, const char *path)
{
    size_t len = strlen(path);
    return (!strncmp(record, "100644 ", 7) || !strncmp(record, "100755 ", 7)) &&
           !strncmp(name, path, len) && name[len] == '.' && name[len + 1] &&
           !strpbrk(name + len + 1, "./");
}

/* Git lists nothing below a link or a submodule, so no file can be there. */
static const char *parent_hint(const char *record, const char *name, const char *path)
{
    size_t n = strlen(name);
    if (strncmp(name, path, n) || path[n] != '/')
        return NULL;
    if (!strncmp(record, "120000 ", 7))
        return "this revision has a symbolic link at a parent of this path, not a folder";
    if (!strncmp(record, "160000 ", 7))
        return "this revision has a submodule at a parent of this path, not a folder";
    return NULL;
}

void compare_name(struct near_name *near, const char *record, const char *name,
                  const char *path)
{
    const char *parent = parent_hint(record, name, path);
    if (parent)
        near->parent = parent;
    if (in_subfolder(record, name, path))
        near->deeper = subfolder;
    if (with_extension(record, name, path))
        near->extension = added_extension;
    if (!strcmp(name, path)) {
        near->exact = true;
        near->hint = entry_hint(record);
    } else if (!near->exact && !near->letters &&
               (!strncmp(record, "100644 ", 7) || !strncmp(record, "100755 ", 7))) {
        near->letters = same_letters(name, path);
        if (near->letters)
            near->hint = other_case;
        else if (same_name(name, path, true))
            near->hint = accents;
    }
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

/* What one reply says about a queried path. */
struct sighting {
    size_t records; /* About this name or below it. */
    bool exact;
    char tag; /* Of the last exact record. */
};

/* Match each NUL-terminated record, "TAG NAME" or only "NAME", to the queried
 * paths. False for a malformed reply. In the tagged one, a name that no path asked
 * for is not an error: a file system may ignore case or accents, and Git reports
 * a nested repository by its directory. It proves nothing about a path. The other
 * query repeats names that Git just gave exactly, so there it is one. */
static bool sightings(const struct output *o, bool tagged, const char *const paths[],
                      struct sighting found[], size_t count)
{
    memset(found, 0, count * sizeof *found);
    for (size_t pos = 0; pos < o->len;) {
        const char *record = o->data + pos;
        size_t n = strlen(record), skip = tagged ? 2 : 0;
        if (pos + n >= o->len || n <= skip ||
            (tagged && (!strchr("HSMRCK?", record[0]) || record[1] != ' ')))
            return false;
        bool expected = tagged;
        for (size_t i = 0; i < count; i++) {
            size_t len = paths[i] ? strlen(paths[i]) : 0;
            const char *name = record + skip;
            if (!len || strncmp(name, paths[i], len) || (name[len] && name[len] != '/'))
                continue;
            expected = true;
            found[i].records++;
            if (!name[len]) {
                found[i].exact = true;
                found[i].tag = record[0];
            }
        }
        if (!expected)
            return false;
        pos += n + 1;
    }
    return true;
}

static int list_paths(struct output *o, int root, char *const options[],
                      const char *const paths[], size_t count)
{
    char *args[MISSING_LIMIT + 8];
    size_t n = 0;
    while (options[n]) {
        args[n] = options[n];
        n++;
    }
    for (size_t i = 0; i < count; i++)
        if (paths[i])
            args[n++] = (char *)paths[i];
    args[n] = NULL;
    return git_run_at(o, root, args);
}

/* Two queries for all paths together. Git must report the same bytes, once. A
 * reason that needs the second query is not guessed when that query fails. */
static void worktree(struct output *o, int root, const char *paths[], const char *hints[],
                     size_t count)
{
    static char *const listed_files[] = {
        "ls-files", "-z", "-t", "--cached", "--others", "--", NULL};
    static char *const ignored_files[] = {
        "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", NULL};
    struct sighting found[MISSING_LIMIT];
    bool untracked = false;
    if (list_paths(o, root, listed_files, paths, count) ||
        !sightings(o, true, paths, found, count))
        return;
    for (size_t i = 0; i < count; i++) {
        bool alone = found[i].exact && found[i].records == 1;
        if (alone && found[i].tag == 'H')
            hints[i] = uncommitted;
        if (alone && found[i].tag == '?')
            untracked = true;
        else
            paths[i] = NULL;
    }
    if (!untracked || list_paths(o, root, ignored_files, paths, count) ||
        !sightings(o, false, paths, found, count))
        return;
    for (size_t i = 0; i < count; i++)
        if (paths[i] && !found[i].records)
            hints[i] = uncommitted;
        else if (paths[i] && found[i].exact && found[i].records == 1)
            hints[i] = ignored;
}

void missing_hints(const char *const paths[], const char *hints[], size_t count)
{
    /* A stuck Git costs one time limit in a report, even for two sets of paths. */
    static bool stalled;
    const char *present[MISSING_LIMIT];
    bool any = false;
    stalled = stalled || git_last_failure() == GIT_TIMEOUT;
    for (size_t i = 0; i < count; i++) {
        present[i] = hints[i] ? NULL : paths[i];
        any = any || present[i];
    }
    if (!any || stalled)
        return;
    struct output *scratch = malloc(sizeof *scratch);
    if (!scratch)
        return;
    int root = open_root(scratch);
    if (root >= 0) {
        any = false;
        for (size_t i = 0; i < count; i++) {
            if (present[i] && !regular_at(root, present[i]))
                present[i] = NULL;
            any = any || present[i];
        }
        if (any)
            worktree(scratch, root, present, hints, count);
        close(root);
    }
    stalled = git_last_failure() == GIT_TIMEOUT;
    free(scratch);
}
