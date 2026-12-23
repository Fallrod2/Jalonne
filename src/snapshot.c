#define _XOPEN_SOURCE 700
#include "snapshot.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

/* Git -C changes directories, but inherited repository paths still take
 * precedence. Refuse these before inspecting a separately saved worktree.
 * Never strip them globally, as current-worktree commands may depend on them. */
bool saved_git_allowed(void)
{
    static const char *const overrides[] = {
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_IMPLICIT_WORK_TREE",
        "GIT_CONFIG"
    };
    for (size_t i = 0; i < sizeof overrides / sizeof *overrides; i++)
        if (getenv(overrides[i]))
            return false;
    if (getenv("GIT_CONFIG_COUNT") || getenv("GIT_CONFIG_PARAMETERS"))
        return false;
    for (char **entry = environ; *entry; entry++)
        if (!strncmp(*entry, "GIT_CONFIG_KEY_", sizeof "GIT_CONFIG_KEY_" - 1) ||
            !strncmp(*entry, "GIT_CONFIG_VALUE_", sizeof "GIT_CONFIG_VALUE_" - 1))
            return false;
    return true;
}

static bool unavailable_error(int error)
{
    return error == ENOENT || error == ENOTDIR || error == ELOOP;
}

static enum saved_worktree_state close_after(int fd, enum saved_worktree_state state)
{
    int saved = errno;
    if (close(fd))
        return SAVED_WORKTREE_ERROR;
    if (state == SAVED_WORKTREE_ERROR)
        errno = saved;
    return state;
}

/* Git follows a symbolic link at .git, so record both the link and the object it
 * leads to. Replacing either one, or any link in between, changes the identity. */
static enum saved_worktree_state worktree_identity(const char *root,
                                                    struct saved_worktree *worktree)
{
    struct stat root_status, entry_status, marker_status;
    char marker[sizeof ((struct session *)0)->root + 5];
    int n = snprintf(marker, sizeof marker, "%s/.git", root);
    if (n < 0 || (size_t)n >= sizeof marker) {
        errno = ENAMETOOLONG;
        return SAVED_WORKTREE_ERROR;
    }
    if (lstat(root, &root_status))
        return unavailable_error(errno) ? SAVED_WORKTREE_UNAVAILABLE : SAVED_WORKTREE_ERROR;
    if (!S_ISDIR(root_status.st_mode))
        return SAVED_WORKTREE_UNAVAILABLE;
    if (lstat(marker, &entry_status) || stat(marker, &marker_status))
        return unavailable_error(errno) ? SAVED_WORKTREE_UNAVAILABLE : SAVED_WORKTREE_ERROR;
    if (!S_ISDIR(marker_status.st_mode) && !S_ISREG(marker_status.st_mode))
        return SAVED_WORKTREE_UNAVAILABLE;
    worktree->root_device = root_status.st_dev;
    worktree->root_inode = root_status.st_ino;
    worktree->entry_device = entry_status.st_dev;
    worktree->entry_inode = entry_status.st_ino;
    worktree->marker_device = marker_status.st_dev;
    worktree->marker_inode = marker_status.st_ino;
    worktree->marker_directory = S_ISDIR(marker_status.st_mode);
    return SAVED_WORKTREE_AVAILABLE;
}

enum saved_worktree_state saved_worktree_unchanged(const struct saved_worktree *worktree,
                                                    const char *root)
{
    struct saved_worktree after = {.fd = -1};
    enum saved_worktree_state state = worktree_identity(root, &after);
    if (state != SAVED_WORKTREE_AVAILABLE)
        return state;
    return after.root_device == worktree->root_device &&
                   after.root_inode == worktree->root_inode &&
                   after.entry_device == worktree->entry_device &&
                   after.entry_inode == worktree->entry_inode &&
                   after.marker_device == worktree->marker_device &&
                   after.marker_inode == worktree->marker_inode &&
                   after.marker_directory == worktree->marker_directory ?
               SAVED_WORKTREE_AVAILABLE : SAVED_WORKTREE_UNAVAILABLE;
}

enum saved_worktree_state saved_worktree_open(struct saved_worktree *worktree,
                                              const char *root)
{
    memset(worktree, 0, sizeof *worktree);
    worktree->fd = -1;
    char *actual = realpath(root, NULL);
    if (!actual)
        return unavailable_error(errno) ? SAVED_WORKTREE_UNAVAILABLE : SAVED_WORKTREE_ERROR;
    bool canonical = !strcmp(actual, root);
    free(actual);
    if (!canonical)
        return SAVED_WORKTREE_UNAVAILABLE;
    enum saved_worktree_state state = worktree_identity(root, worktree);
    if (state != SAVED_WORKTREE_AVAILABLE)
        return state;
    int fd = open(root, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0)
        return unavailable_error(errno) ? SAVED_WORKTREE_UNAVAILABLE : SAVED_WORKTREE_ERROR;
    struct stat opened;
    if (fstat(fd, &opened))
        return close_after(fd, SAVED_WORKTREE_ERROR);
    if (!S_ISDIR(opened.st_mode) || opened.st_dev != worktree->root_device ||
        opened.st_ino != worktree->root_inode)
        return close_after(fd, SAVED_WORKTREE_UNAVAILABLE);
    state = saved_worktree_unchanged(worktree, root);
    if (state != SAVED_WORKTREE_AVAILABLE)
        return close_after(fd, state);
    worktree->fd = fd;
    return SAVED_WORKTREE_AVAILABLE;
}

void saved_worktree_close(struct saved_worktree *worktree)
{
    if (worktree->fd >= 0)
        close(worktree->fd);
    worktree->fd = -1;
}

static int read_line(const struct output *o, char *dest, size_t size)
{
    if (o->len < 2 || o->len > size || o->data[o->len - 1] != '\n' ||
        memchr(o->data, 0, o->len) || memchr(o->data, '\n', o->len - 1))
        return -1;
    memcpy(dest, o->data, o->len - 1);
    dest[o->len - 1] = 0;
    return 0;
}

bool valid_oid(const char *s)
{
    size_t n = strlen(s);
    return (n == 40 || n == 64) && strspn(s, "0123456789abcdef") == n;
}

bool resolve_commit(struct output *o, const char *id, char dest[65])
{
    return resolve_commit_at(o, ".", id, dest);
}

bool resolve_commit_at(struct output *o, const char *path, const char *id, char dest[65])
{
    char ref[80];
    if (id && !valid_oid(id))
        return false;
    int n = snprintf(ref, sizeof ref, "%s^{commit}", id ? id : "HEAD");
    return n > 0 && (size_t)n < sizeof ref &&
           !GIT(o, "-C", (char *)path, "rev-parse", "--verify", ref) &&
           !read_line(o, dest, 65) && valid_oid(dest) && (!id || !strcmp(dest, id));
}

int scan_changes(struct session *s, struct output *o, const char *path)
{
    s->staged = s->modified = s->untracked = -1;
    int filters = GIT(o, "-C", (char *)path, "config", "--name-only", "--get-regexp",
                      "^filter\\..*\\.(clean|process)$");
    if (filters != 1)
        return filters == 0 ? 1 : -1;
    if (GIT(o, "-C", (char *)path, "status", "--porcelain=v1", "-z", "--no-renames",
            "--untracked-files=all", "--ignore-submodules=all"))
        return -1;
    int staged = 0, modified = 0, untracked = 0;
    for (size_t i = 0; i < o->len;) {
        const char *p = o->data + i;
        size_t n = strlen(p);
        if (n < 4 || i + n >= o->len || p[2] != ' ')
            return -1;
        if (!strncmp(p, "??", 2))
            untracked++;
        else {
            staged += p[0] != ' ';
            modified += p[1] != ' ';
        }
        i += n + 1;
    }
    s->staged = staged;
    s->modified = modified;
    s->untracked = untracked;
    return 0;
}

int snapshot_at(struct session *s, struct output *o, const char *path)
{
    memset(s, 0, sizeof *s);
    char *dir = (char *)path;
    if (GIT(o, "-C", dir, "rev-parse", "--show-toplevel") ||
        read_line(o, s->root, sizeof s->root) || *s->root != '/')
        return -1;
    if (*path == '/' && strcmp(path, s->root))
        return -1;
    int rc = GIT(o, "-C", dir, "symbolic-ref", "--quiet", "HEAD");
    if (rc == 0) {
        if (read_line(o, s->branch, sizeof s->branch) ||
            strncmp(s->branch, "refs/heads/", 11) || !s->branch[11])
            return -1;
        memmove(s->branch, s->branch + 11, strlen(s->branch + 11) + 1);
    } else if (rc != 1)
        return -1;
    rc = GIT(o, "-C", dir, "rev-parse", "--verify", "--quiet", "HEAD^{commit}");
    if (rc == 0) {
        if (read_line(o, s->head, sizeof s->head) ||
            !valid_oid(s->head))
            return -1;
    } else if (rc != 1 || !*s->branch)
        return -1;
    scan_changes(s, o, path);
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

int revision_at_fd(struct session *s, struct output *o, int dirfd, const char *root)
{
    memset(s, 0, sizeof *s);
    char observed[sizeof s->root];
    if (GIT_AT(o, dirfd, "rev-parse", "--show-toplevel") ||
        read_line(o, observed, sizeof observed) || strcmp(observed, root))
        return -1;
    strcpy(s->root, root);
    int rc = GIT_AT(o, dirfd, "symbolic-ref", "--quiet", "HEAD");
    if (rc == 0) {
        if (read_line(o, s->branch, sizeof s->branch) ||
            strncmp(s->branch, "refs/heads/", 11) || !s->branch[11])
            return -1;
        memmove(s->branch, s->branch + 11, strlen(s->branch + 11) + 1);
    } else if (rc != 1)
        return -1;
    rc = GIT_AT(o, dirfd, "rev-parse", "--verify", "--quiet", "HEAD^{commit}");
    if (rc == 0) {
        if (read_line(o, s->head, sizeof s->head) || !valid_oid(s->head))
            return -1;
    } else if (rc != 1 || !*s->branch)
        return -1;
    s->staged = s->modified = s->untracked = -1;
    return 0;
}

int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root)
{
    if (revision_at_fd(s, o, dirfd, root))
        return -1;
    int filters = GIT_AT(o, dirfd, "config", "--name-only", "--get-regexp",
                         "^filter\\..*\\.(clean|process)$");
    if (filters == 1 && !GIT_AT(o, dirfd, "status", "--porcelain=v1", "-z",
                                "--no-renames", "--untracked-files=all",
                                "--ignore-submodules=all")) {
        int staged = 0, modified = 0, untracked = 0;
        bool valid = true;
        for (size_t i = 0; i < o->len;) {
            const char *p = o->data + i;
            size_t n = strlen(p);
            if (n < 4 || i + n >= o->len || p[2] != ' ') {
                valid = false;
                break;
            }
            if (!strncmp(p, "??", 2))
                untracked++;
            else {
                staged += p[0] != ' ';
                modified += p[1] != ' ';
            }
            i += n + 1;
        }
        if (valid) {
            s->staged = staged;
            s->modified = modified;
            s->untracked = untracked;
        }
    }
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

int snapshot(struct session *s, struct output *o)
{
    return snapshot_at(s, o, ".");
}

/* Git never searches a ceiling directory or its parents. */
static bool search_ceiling(const char *dir)
{
    const char *p = getenv("GIT_CEILING_DIRECTORIES");
    bool match = false;
    while (p && *p && !match) {
        size_t n = strcspn(p, ":");
        char *entry = *p == '/' ? strndup(p, n) : NULL;
        char *actual = entry ? realpath(entry, NULL) : NULL;
        match = actual && !strcmp(actual, dir);
        free(actual);
        free(entry);
        p += n + (p[n] == ':');
    }
    return match;
}

/* Git skips an empty .git directory. One with any content can be a damaged
 * clone. Every other kind of entry and any error count as a marker. */
static bool marker_present(const char *path)
{
    struct stat st;
    if (lstat(path, &st))
        return errno != ENOENT;
    if (!S_ISDIR(st.st_mode))
        return true;
    DIR *dir = opendir(path);
    if (!dir)
        return true;
    struct dirent *entry;
    do {
        errno = 0;
        entry = readdir(dir);
    } while (entry && (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")));
    bool present = entry || errno;
    closedir(dir);
    return present;
}

/* Look for .git where Git does: from the current directory upwards, on one
 * filesystem by default. Any lookup error counts as a possible repository.
 * path has room for a "/.git" suffix. */
static bool search_marker(char *path)
{
    struct stat start, parent;
    if (stat(path, &start))
        return true;
    for (size_t n = strlen(path);;) {
        strcpy(path + (n > 1 ? n : 0), "/.git");
        if (marker_present(path))
            return true;
        if (n == 1)
            return false;
        while (path[n - 1] != '/')
            n--;
        n -= n > 1;
        path[n] = 0;
        if (search_ceiling(path))
            return false;
        if (stat(path, &parent))
            return true;
        if (parent.st_dev != start.st_dev && !getenv("GIT_DISCOVERY_ACROSS_FILESYSTEM"))
            return false;
    }
}

static bool repository_possible(void)
{
    if (getenv("GIT_DIR"))
        return true;
    char *dir = realpath(".", NULL);
    char *path = dir ? malloc(strlen(dir) + sizeof "/.git") : NULL;
    bool possible = !path || search_marker(strcpy(path, dir));
    free(path);
    free(dir);
    return possible;
}

bool worktree_absent(struct output *o)
{
    /* Bare repositories and Git directories are readable without a worktree. */
    return !repository_possible() ||
           (!GIT(o, "rev-parse", "--is-inside-work-tree") && !strcmp(o->data, "false\n"));
}

static bool count_field(const char **cursor, const char *end, unsigned *value)
{
    const char *p = *cursor;
    if (p == end || *p < '0' || *p > '9')
        return false;
    unsigned result = 0;
    do {
        unsigned digit = (unsigned)(*p - '0');
        if (result > (UINT_MAX - digit) / 10)
            return false;
        result = result * 10 + digit;
        p++;
    } while (p != end && *p >= '0' && *p <= '9');
    *cursor = p;
    *value = result;
    return true;
}

static bool parse_counts(const struct output *o, unsigned *ahead, unsigned *behind)
{
    if (o->len < 4 || o->data[o->len - 1] != '\n' ||
        memchr(o->data, 0, o->len))
        return false;
    const char *p = o->data;
    const char *end = o->data + o->len - 1;
    return count_field(&p, end, ahead) && p != end && *p++ == '\t' &&
           count_field(&p, end, behind) && p == end;
}

int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind)
{
    char *dir = (char *)path;
    if (GIT(o, "-C", dir, "rev-parse", "--is-shallow-repository",
            "--symbolic-full-name", "@{upstream}") ||
        strncmp(o->data, "false\nrefs/remotes/", 19) ||
        GIT(o, "-C", dir, "rev-list", "--left-right", "--count", "HEAD...@{upstream}", "--"))
        return -1;
    return parse_counts(o, ahead, behind) ? 0 : -1;
}

int cached_counts_at_fd(struct output *o, int dirfd, unsigned *ahead, unsigned *behind)
{
    if (GIT_AT(o, dirfd, "rev-parse", "--is-shallow-repository",
               "--symbolic-full-name", "@{upstream}") ||
        strncmp(o->data, "false\nrefs/remotes/", 19) ||
        GIT_AT(o, dirfd, "rev-list", "--left-right", "--count",
               "HEAD...@{upstream}", "--"))
        return -1;
    return parse_counts(o, ahead, behind) ? 0 : -1;
}
