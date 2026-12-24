#define _XOPEN_SOURCE 700
#include "snapshot.h"
#include "modules.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static bool scan_enabled = true;

void snapshot_set_scan(bool enabled)
{
    scan_enabled = enabled;
}

/* Git -C changes directories, but inherited repository paths still take
 * precedence. Refuse these before inspecting a separately saved worktree.
 * Never strip them globally, as current-worktree commands may depend on them. */
const char *saved_git_override(void)
{
    static const char *const overrides[] = {
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_IMPLICIT_WORK_TREE",
        "GIT_CONFIG"
    };
    for (size_t i = 0; i < sizeof overrides / sizeof *overrides; i++)
        if (getenv(overrides[i]))
            return overrides[i];
    if (getenv("GIT_CONFIG_COUNT"))
        return "GIT_CONFIG_COUNT";
    if (getenv("GIT_CONFIG_PARAMETERS"))
        return "GIT_CONFIG_PARAMETERS";
    /* Report only the fixed prefix: the rest of the name is caller data. */
    for (char **entry = environ; *entry; entry++) {
        if (!strncmp(*entry, "GIT_CONFIG_KEY_", sizeof "GIT_CONFIG_KEY_" - 1))
            return "GIT_CONFIG_KEY_*";
        if (!strncmp(*entry, "GIT_CONFIG_VALUE_", sizeof "GIT_CONFIG_VALUE_" - 1))
            return "GIT_CONFIG_VALUE_*";
    }
    return NULL;
}

bool saved_git_allowed(void)
{
    return !saved_git_override();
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

/* Read a gitfile from the start of its open descriptor. Reject an oversized one
 * instead of comparing a prefix. */
static enum saved_worktree_state read_gitfile(int fd, char text[GITFILE_LIMIT + 1],
                                              size_t *length)
{
    size_t used = 0;
    while (used <= GITFILE_LIMIT) {
        ssize_t n = pread(fd, text + used, GITFILE_LIMIT + 1 - used, (off_t)used);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0)
            return SAVED_WORKTREE_ERROR;
        if (!n) {
            *length = used;
            return SAVED_WORKTREE_AVAILABLE;
        }
        used += (size_t)n;
    }
    return SAVED_WORKTREE_UNAVAILABLE;
}

static enum saved_worktree_state open_marker(struct saved_worktree *worktree, int root_fd)
{
    /* Follow a link here as Git does: the recorded identity below decides.
     * A marker swapped for a FIFO since stat must not block the inspection. */
    int flags = O_RDONLY | O_NONBLOCK | O_CLOEXEC;
    int fd = openat(root_fd, ".git", flags);
    if (fd < 0)
        return unavailable_error(errno) ? SAVED_WORKTREE_UNAVAILABLE : SAVED_WORKTREE_ERROR;
    struct stat opened;
    if (fstat(fd, &opened))
        return close_after(fd, SAVED_WORKTREE_ERROR);
    if (opened.st_dev != worktree->marker_device || opened.st_ino != worktree->marker_inode)
        return close_after(fd, SAVED_WORKTREE_UNAVAILABLE);
    if (!worktree->marker_directory) {
        char text[GITFILE_LIMIT + 1];
        enum saved_worktree_state state = read_gitfile(fd, text, &worktree->marker_length);
        if (state != SAVED_WORKTREE_AVAILABLE)
            return close_after(fd, state);
        memcpy(worktree->marker_text, text, worktree->marker_length);
    }
    worktree->marker_fd = fd;
    return SAVED_WORKTREE_AVAILABLE;
}

enum saved_worktree_state saved_worktree_unchanged(const struct saved_worktree *worktree,
                                                    const char *root)
{
    struct saved_worktree after = {.fd = -1, .marker_fd = -1};
    enum saved_worktree_state state = worktree_identity(root, &after);
    if (state != SAVED_WORKTREE_AVAILABLE)
        return state;
    if (after.root_device != worktree->root_device ||
        after.root_inode != worktree->root_inode ||
        after.entry_device != worktree->entry_device ||
        after.entry_inode != worktree->entry_inode ||
        after.marker_device != worktree->marker_device ||
        after.marker_inode != worktree->marker_inode ||
        after.marker_directory != worktree->marker_directory)
        return SAVED_WORKTREE_UNAVAILABLE;
    if (worktree->marker_directory)
        return SAVED_WORKTREE_AVAILABLE;
    /* The open descriptor still is the marker, so read its current bytes there. */
    char text[GITFILE_LIMIT + 1];
    size_t length;
    state = read_gitfile(worktree->marker_fd, text, &length);
    if (state != SAVED_WORKTREE_AVAILABLE)
        return state;
    return length == worktree->marker_length && !memcmp(text, worktree->marker_text, length) ?
               SAVED_WORKTREE_AVAILABLE : SAVED_WORKTREE_UNAVAILABLE;
}

enum saved_worktree_state saved_worktree_open(struct saved_worktree *worktree,
                                              const char *root)
{
    memset(worktree, 0, sizeof *worktree);
    worktree->fd = worktree->marker_fd = -1;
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
    state = open_marker(worktree, fd);
    if (state == SAVED_WORKTREE_AVAILABLE)
        state = saved_worktree_unchanged(worktree, root);
    if (state != SAVED_WORKTREE_AVAILABLE) {
        int saved = errno;
        saved_worktree_close(worktree);
        errno = saved;
        return close_after(fd, state);
    }
    worktree->fd = fd;
    return SAVED_WORKTREE_AVAILABLE;
}

void saved_worktree_close(struct saved_worktree *worktree)
{
    if (worktree->fd >= 0)
        close(worktree->fd);
    if (worktree->marker_fd >= 0)
        close(worktree->marker_fd);
    worktree->fd = worktree->marker_fd = -1;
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

/* 1 for any entry, 0 without one, -1 if unreadable. */
static int entry_at(int fd, const char *name)
{
    struct stat st;
    if (!fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW))
        return 1;
    return errno == ENOENT ? 0 : -1;
}

int pending_operation(struct operation *op, struct output *o, int dirfd)
{
    /* Operation state lives in the Git directory of each linked worktree. */
    enum { MERGE, PICK, REVERT, MERGE_STASH, REFS };
    static char *const refs[REFS] = {
        "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "MERGE_AUTOSTASH"
    };
    enum { REBASE, APPLY, APPLYING, REBASE_STASH, APPLY_STASH, SEQUENCE, ENTRIES };
    static const char *const entries[ENTRIES] = {
        "rebase-merge", "rebase-apply", "rebase-apply/applying",
        "rebase-merge/autostash", "rebase-apply/autostash", "sequencer"
    };
    bool ref[REFS], entry[ENTRIES];
    char dir[sizeof ((struct session *)0)->root];
    op->kind = NULL;
    op->autostash = false;
    if (dirfd >= 0 ? GIT_AT(o, dirfd, "rev-parse", "--show-ref-format", "--git-dir") :
                     GIT(o, "rev-parse", "--show-ref-format", "--git-dir"))
        return -1;
    bool files = !strncmp(o->data, "files\n", 6);
    char *path = memchr(o->data, '\n', o->len);
    if (!path)
        return -1;
    o->len -= (size_t)(++path - o->data);
    memmove(o->data, path, o->len);
    if (read_line(o, dir, sizeof dir))
        return -1;
    int fd = openat(dirfd >= 0 ? dirfd : AT_FDCWD, dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    bool readable = true;
    for (size_t i = 0; i < REFS && readable; i++) {
        /* The files backend never packs these refs, so no file means no ref.
         * Let Git read an existing file, and every ref of another backend. */
        ref[i] = false;
        if (files && !entry_at(fd, refs[i]))
            continue;
        int rc = dirfd >= 0 ? GIT_AT(o, dirfd, "show-ref", "--exists", refs[i]) :
                              GIT(o, "show-ref", "--exists", refs[i]);
        /* 2 means absent. Any other failure leaves the ref unknown. */
        readable = rc == 0 || rc == 2;
        ref[i] = !rc;
    }
    for (size_t i = 0; i < ENTRIES; i++) {
        int found = entry_at(fd, entries[i]);
        readable = readable && found >= 0;
        entry[i] = found > 0;
    }
    close(fd);
    if (!readable)
        return -1;
    /* A rebase or am session can stop inside a merge or a pick of its own. */
    op->kind = entry[APPLYING] ? "am" :
               entry[REBASE] || entry[APPLY] ? "rebase" :
               ref[MERGE] ? "merge" :
               ref[PICK] ? "cherry-pick" :
               ref[REVERT] ? "revert" :
               entry[SEQUENCE] ? "cherry-pick or revert" : "none";
    op->autostash = ref[MERGE_STASH] || entry[REBASE_STASH] || entry[APPLY_STASH];
    return 0;
}

bool operation_pending(const struct operation *op)
{
    return op->kind && (op->autostash || strcmp(op->kind, "none"));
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

/* Totals of a porcelain v1 -z stream, plus the position in the current record.
 * Paths are skipped, not stored, so memory stays fixed for any reply size. */
struct status_scan {
    int staged, modified, untracked;
    unsigned position;
    char code[2];
};

/* Each record is two status bytes, a space, a nonempty path and NUL. */
static int scan_status(void *context, const char *data, size_t len)
{
    struct status_scan *scan = context;
    for (size_t i = 0; i < len; i++) {
        char c = data[i];
        if (scan->position == 4) {
            const char *end = memchr(data + i, 0, len - i);
            if (!end)
                return 0;
            i = (size_t)(end - data);
            if (scan->staged == INT_MAX || scan->modified == INT_MAX ||
                scan->untracked == INT_MAX)
                return -1;
            if (scan->code[0] == '?' && scan->code[1] == '?')
                scan->untracked++;
            else {
                scan->staged += scan->code[0] != ' ';
                scan->modified += scan->code[1] != ' ';
            }
            scan->position = 0;
            continue;
        }
        if (!c || (scan->position == 2 && c != ' '))
            return -1;
        if (scan->position < 2)
            scan->code[scan->position] = c;
        scan->position++;
    }
    return 0;
}

#define SCAN_GIT(out, dirfd, path, ...) \
    ((dirfd) >= 0 ? GIT_AT((out), (dirfd), __VA_ARGS__) : \
                    GIT((out), "-C", (char *)(path), __VA_ARGS__))
/* For one command only, Git then ignores skip-worktree on files that exist. */
#define CHECK_PRESENT_FILES "-c", "core.sparseCheckout=true", \
                            "-c", "sparse.expectFilesOutsideOfPatterns=false"

/* Tags of an ls-files -v -z stream: one byte, a space, a nonempty path and NUL.
 * Paths are relative to the open directory. */
struct flag_scan {
    int directory;
    bool absent, assumed;
    bool outside; /* A collapsed directory of a sparse index exists on disk. */
    unsigned position;
    char tag;
    size_t length;
    char path[sizeof ((struct session *)0)->root];
};

/* Look for a skip-worktree entry on disk, as Git does before comparing it. A path
 * too long for the buffer is too long for the filesystem as well. */
static void scan_skipped(struct flag_scan *scan)
{
    struct stat st;
    if (scan->length >= sizeof scan->path ||
        fstatat(scan->directory, scan->path, &st, AT_SYMLINK_NOFOLLOW))
        scan->absent = true;
    else
        scan->outside |= scan->path[scan->length - 1] == '/';
}

static int scan_flags(void *context, const char *data, size_t len)
{
    struct flag_scan *scan = context;
    for (size_t i = 0; i < len; i++) {
        char c = data[i];
        if (scan->position == 3) {
            const char *end = memchr(data + i, 0, len - i);
            size_t n = end ? (size_t)(end - data) - i : len - i;
            if (scan->tag == 'S') {
                if (n < sizeof scan->path - scan->length) {
                    memcpy(scan->path + scan->length, data + i, n);
                    scan->length += n;
                    scan->path[scan->length] = 0;
                } else
                    scan->length = sizeof scan->path;
            }
            if (!end)
                return 0;
            if (scan->tag == 'S')
                scan_skipped(scan);
            i += n;
            scan->position = 0;
            continue;
        }
        if (!c || (scan->position == 1 && c != ' '))
            return -1;
        if (!scan->position) {
            scan->tag = c;
            scan->assumed |= c != 'S' && c != 'H' && c != 'M';
        } else if (scan->position == 2) {
            scan->path[0] = c;
            scan->length = 1;
        }
        scan->position++;
    }
    return 0;
}

enum { FILTER_LIMIT = 8, FILTER_NAME = 64, ATTR_BATCH = 2048, ATTR_BYTES = 64 * 1024 };
#define FILTER_KEYS "config", "--name-only", "--get-regexp", "^filter\\..*\\.(clean|process)$"

/* Configured drivers that no path selects, with the settings that disable them. */
struct idle_filters {
    size_t count;
    char name[FILTER_LIMIT][FILTER_NAME];
    char disable[FILTER_LIMIT][3][FILTER_NAME + sizeof "filter..required=true"];
};

/* Parse filter.NAME.clean and filter.NAME.process keys, one per line. */
static bool read_filters(struct idle_filters *idle, const struct output *o)
{
    for (size_t i = 0; i < o->len;) {
        const char *key = o->data + i;
        const char *end = memchr(key, '\n', o->len - i);
        if (!end || memchr(key, 0, (size_t)(end - key)) || strncmp(key, "filter.", 7))
            return false;
        const char *name = key + 7, *dot = end;
        while (dot > name && *--dot != '.') {}
        size_t n = (size_t)(dot - name);
        /* git -c would split the key at an equals sign. */
        if (!n || n >= FILTER_NAME || memchr(name, '=', n))
            return false;
        size_t k = 0;
        while (k < idle->count &&
               (strncmp(idle->name[k], name, n) || idle->name[k][n]))
            k++;
        if (k == idle->count) {
            if (k == FILTER_LIMIT)
                return false;
            memcpy(idle->name[k], name, n);
            idle->name[k][n] = 0;
            static const char *const settings[] = {"clean=", "process=", "required=true"};
            for (size_t j = 0; j < 3; j++)
                snprintf(idle->disable[k][j], sizeof idle->disable[k][j], "filter.%s.%s",
                         idle->name[k], settings[j]);
            idle->count++;
        }
        i += (size_t)(end - key) + 1;
    }
    return idle->count;
}

/* args holds check-attr, its options and count paths. Every reply must name its
 * path. Git exits 0 after skipping an attributes file, so a warning also fails. */
static bool paths_unselected(const struct idle_filters *idle, struct output *o, int dirfd,
                             char *const args[], size_t count)
{
    if (git_run_at(o, dirfd, args) || o->warned)
        return false;
    size_t i = 0;
    for (size_t k = 0; k < count; k++) {
        const char *field[3];
        for (size_t j = 0; j < 3; j++) {
            if (i >= o->len)
                return false;
            field[j] = o->data + i;
            i += strlen(field[j]) + 1;
        }
        /* Attribute values never contain a newline. */
        if (i > o->len || strcmp(field[0], args[4 + k]) || strcmp(field[1], "filter") ||
            strchr(field[2], '\n'))
            return false;
        for (size_t j = 0; j < idle->count; j++)
            if (!strcmp(field[2], idle->name[j]))
                return false;
    }
    return i == o->len;
}

/* Ask Git for the filter attribute of every path in one list. */
static bool list_unselected(const struct idle_filters *idle, struct output *o, int dirfd,
                            struct output *list, bool tracked)
{
    /* Cover the whole worktree from a nested directory. An attr: pathspec would
     * skip untracked files below a directory without the attribute. */
    if ((tracked ? GIT_AT(list, dirfd, "--no-literal-pathspecs", KEEP_SPARSE_INDEX, "ls-files",
                          "-z", "--cached", "--sparse", "--", ":/") :
                   GIT_AT(list, dirfd, "--no-literal-pathspecs", "ls-files", "-z",
                          "--others", "--exclude-standard", "--", ":/")) || list->warned)
        return false;
    /* A collapsed sparse directory hides the paths it contains. Stop before a query,
     * which could expand the index. Untracked repositories end with a slash too. */
    for (size_t i = 1; tracked && i < list->len; i++)
        if (!list->data[i] && list->data[i - 1] == '/')
            return false;
    char *args[4 + ATTR_BATCH + 1] = {"check-attr", "-z", "filter", "--"};
    size_t count = 0, bytes = 0;
    for (size_t i = 0; i < list->len;) {
        char *path = list->data + i;
        size_t n = strlen(path);
        if (!n || i + n >= list->len)
            return false;
        args[4 + count++] = path;
        bytes += n + 1;
        i += n + 1;
        if (count == ATTR_BATCH || bytes >= ATTR_BYTES || i == list->len) {
            args[4 + count] = NULL;
            if (!paths_unselected(idle, o, dirfd, args, count))
                return false;
            count = bytes = 0;
        }
    }
    return true;
}

/* o holds the configured filter keys. True only if Git reports that no tracked
 * or untracked path selects any of them. Ignored files are outside the scan. */
static bool filters_idle(struct idle_filters *idle, struct output *o, const char *path,
                         int dirfd)
{
    if (!read_filters(idle, o))
        return false;
    int fd = dirfd >= 0 ? dirfd : open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    struct output *list = fd >= 0 ? malloc(sizeof *list) : NULL;
    bool unselected = list && list_unselected(idle, o, fd, list, true) &&
                      list_unselected(idle, o, fd, list, false);
    free(list);
    if (fd >= 0 && fd != dirfd)
        close(fd);
    return unselected;
}

/* The queries before status take time. Do not start it with a new, unchecked filter. */
static bool filters_unchanged(const struct idle_filters *idle, struct output *o,
                              const char *path, int dirfd)
{
    struct idle_filters now = {0};
    return !SCAN_GIT(o, dirfd, path, FILTER_KEYS) && read_filters(&now, o) &&
           now.count == idle->count && !memcmp(now.name, idle->name, sizeof now.name);
}

/* Publish counts only when both streams succeeded and ended on a record. Return
 * 2 if an index flag can still hide an edit, 3 if only a write could tell, -1 if
 * unavailable. Submodule pointers belong to this repository. "dirty" compares
 * them without starting Git in a submodule. */
static int read_status(struct session *s, struct output *o, const char *path, int dirfd,
                       struct idle_filters *idle)
{
    char *dir = dirfd >= 0 ? "." : (char *)path;
    struct flag_scan flags = {.directory = dirfd};
    if (dirfd < 0)
        flags.directory = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (flags.directory < 0)
        return -1;
    /* List the whole worktree, as status does, even from a nested directory.
     * Without --sparse, Git expands a sparse index and can write tree objects. */
    int failed = git_stream(o, dirfd, (char *const[]){
        "-C", dir, "--no-literal-pathspecs", KEEP_SPARSE_INDEX,
        "ls-files", "-v", "-z", "--sparse", "--", ":/", NULL},
        scan_flags, &flags);
    if (dirfd < 0)
        close(flags.directory);
    if (failed || o->warned || flags.position)
        return -1;
    /* Sparse checkout explains absent files. Otherwise one may be a deletion. */
    if (flags.assumed ||
        (flags.absent && (SCAN_GIT(o, dirfd, path, "config", "--type=bool", "--get",
                                   "core.sparseCheckout") || strcmp(o->data, "true\n"))))
        return 2;
    /* Status expands a sparse index to compare files in a collapsed directory.
     * Git then writes the tree objects it lacks, which only staged changes need. */
    if (flags.outside) {
        int staged = SCAN_GIT(o, dirfd, path, KEEP_SPARSE_INDEX, "diff", "--cached", "--quiet",
                              "--no-ext-diff", "-O/dev/null", "--ignore-submodules=dirty");
        if (staged || o->warned)
            return staged == 1 ? 3 : -1;
    }
    if (idle->count && !filters_unchanged(idle, o, path, dirfd))
        return 1;
    /* Disable the idle filters as well. If attributes change after the proof, Git
     * then fails on a path that needs a required filter instead of running it. */
    static char *const status[] = {
        "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
        "--ignore-submodules=dirty", NULL
    };
    char *args[6 + FILTER_LIMIT * 6 + sizeof status / sizeof *status] = {
        "-C", dir, CHECK_PRESENT_FILES
    };
    size_t n = 6;
    for (size_t i = 0; i < idle->count * 3; i++) {
        args[n++] = "-c";
        args[n++] = idle->disable[i / 3][i % 3];
    }
    memcpy(args + n, status, sizeof status);
    struct status_scan scan = {0};
    if (git_stream(o, dirfd, args, scan_status, &scan) || o->warned || scan.position)
        return -1;
    s->staged = scan.staged;
    s->modified = scan.modified;
    s->untracked = scan.untracked;
    return 0;
}

static int scan_worktree(struct session *s, struct output *o, const char *path, int dirfd)
{
    struct idle_filters idle = {0};
    s->staged = s->modified = s->untracked = -1;
    if (!scan_enabled)
        return s->scan = -1;
    int filters = SCAN_GIT(o, dirfd, path, FILTER_KEYS);
    if (filters == 0 && filters_idle(&idle, o, path, dirfd))
        filters = 1;
    else if (git_last_failure() == GIT_TIMEOUT)
        filters = -1; /* Unproven for lack of time. */
    s->scan = filters == 1 ? read_status(s, o, path, dirfd, &idle) : filters == 0 ? 1 : -1;
    return s->scan;
}

int scan_changes(struct session *s, struct output *o, const char *path)
{
    return scan_worktree(s, o, path, -1);
}

/* After HEAD^{commit} fails, distinguish an ID (0) from an unborn branch (1)
 * and an inconclusive query (-1). A missing object can still have an ID. */
static int head_status(struct output *o, int dirfd, const char *path)
{
    int rc = path ? GIT(o, "-C", (char *)path, "rev-parse", "--verify", "--quiet", "HEAD") :
                    GIT_AT(o, dirfd, "rev-parse", "--verify", "--quiet", "HEAD");
    if (rc)
        return rc == 1 ? 1 : -1;
    char id[65];
    return !read_line(o, id, sizeof id) && valid_oid(id) ? 0 : -1;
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
    } else if (rc != 1 || !*s->branch || head_status(o, -1, path) != 1)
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
    } else {
        /* A missing object can return 1, a corrupt loose object 128. */
        if (rc != 1 && rc != 128)
            return -1;
        int head = head_status(o, dirfd, NULL);
        if (head == 0)
            return SNAPSHOT_COMMIT_UNREADABLE;
        if (rc != 1 || !*s->branch || head != 1)
            return -1;
    }
    s->staged = s->modified = s->untracked = -1;
    return 0;
}

int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root)
{
    int rc = revision_at_fd(s, o, dirfd, root);
    if (rc)
        return rc;
    scan_worktree(s, o, ".", dirfd);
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

/* Paths of index links, plus the record being read. Other entries need no
 * memory, so only the number of links limits the size of the index. */
struct link_scan {
    bool collapsed, unmerged; /* A sparse directory, a conflicted .gitmodules. */
    bool raw, header, wanted; /* Raw diff records instead of an index listing. */
    char modules[65];         /* Object ID of the recorded .gitmodules. */
    size_t width, length, used;
    char record[sizeof ((struct session *)0)->root + 80];
    char links[CAP];
};

static int add_link(struct link_scan *scan, const char *path)
{
    size_t size = strlen(path) + 1;
    if (size > sizeof scan->links - scan->used)
        return -1;
    memcpy(scan->links + scan->used, path, size);
    scan->used += size;
    return 0;
}

/* "MODE ID STAGE PATH" */
static int scan_index_entry(struct link_scan *scan)
{
    char *id = scan->record + 7;
    if (scan->length < 7 + 40 + 4)
        return -1;
    size_t width = scan->width = strspn(id, "0123456789abcdef");
    if ((width != 40 && width != 64) || scan->length < 7 + width + 4 ||
        id[-1] != ' ' || id[width] != ' ' || id[width + 2] != ' ')
        return -1;
    const char *path = id + width + 3;
    if (!strncmp(scan->record, "160000", 6))
        return add_link(scan, path);
    scan->collapsed |= !strncmp(scan->record, "040000", 6);
    /* Git does not follow a .gitmodules recorded as a symbolic link. */
    if (!strncmp(scan->record, "100", 3) && !strcmp(path, ".gitmodules")) {
        scan->unmerged |= id[width + 1] != '0';
        memcpy(scan->modules, id, width);
        scan->modules[width] = 0;
    }
    return 0;
}

/* ":OLDMODE NEWMODE OLDID NEWID STATUS", then the path as its own record. */
static int scan_raw_entry(struct link_scan *scan)
{
    scan->header = !scan->header;
    if (!scan->header)
        return !scan->length || (scan->wanted && add_link(scan, scan->record)) ? -1 : 0;
    if (scan->length < 15 || scan->record[0] != ':' || scan->record[7] != ' ')
        return -1;
    scan->wanted = !strncmp(scan->record + 8, "160000 ", 7);
    return 0;
}

static int scan_links(void *context, const char *data, size_t len)
{
    struct link_scan *scan = context;
    while (len) {
        const char *end = memchr(data, 0, len);
        size_t n = end ? (size_t)(end - data) : len;
        if (n >= sizeof scan->record - scan->length)
            return -1;
        memcpy(scan->record + scan->length, data, n);
        scan->length += n;
        if (!end)
            return 0;
        scan->record[scan->length] = 0;
        if (scan->raw ? scan_raw_entry(scan) : scan_index_entry(scan))
            return -1;
        scan->length = 0;
        data += n + 1;
        len -= n + 1;
    }
    return 0;
}

/* Find every link without letting Git expand a sparse index, which can write
 * tree objects. The listing shows a collapsed directory as one entry. Only a
 * comparison with the empty tree names the links inside it. */
static int read_links(struct link_scan *scan, struct output *o, int dirfd, const char *root)
{
    char *dir = dirfd >= 0 ? "." : (char *)root;
    memset(scan, 0, offsetof(struct link_scan, record));
    if (git_stream(o, dirfd, (char *const[]){
            "-C", dir, KEEP_SPARSE_INDEX, "ls-files", "-z", "--sparse",
            "--format=%(objectmode) %(objectname) %(stage) %(path)", NULL},
            scan_links, scan) || o->warned || scan->length)
        return -1;
    if (!scan->collapsed)
        return 0;
    scan->raw = true;
    char *empty = scan->width == 40 ?
        "4b825dc642cb6eb9a060e54bf8d69288fbee4904" :
        "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321";
    if (git_stream(o, dirfd, (char *const[]){
            "-C", dir, KEEP_SPARSE_INDEX, "diff", "--cached", "--raw", "-z",
            "--no-renames", "--no-relative", "-O/dev/null",
            "--ignore-submodules=dirty", empty, "--", NULL},
            scan_links, scan) || o->warned || scan->length || scan->header)
        return -1;
    return 0;
}

/* 1 if a link has no usable declaration, 0 if all do, -1 if unavailable. */
static int undeclared(const struct link_scan *scan, struct output *o, int dirfd,
                      const char *root)
{
    char blob[80];
    if (scan->unmerged)
        return -1;
    if (!*scan->modules)
        return 1;
    /* Read the recorded file, as an ignored or edited copy does not travel. Name
     * its object, because ":.gitmodules" would expand a sparse index. */
    snprintf(blob, sizeof blob, "--blob=%s", scan->modules);
    if (SCAN_GIT(o, dirfd, root, "config", blob, "--no-includes", "-z", "--list") ||
        o->warned)
        return -1;
    size_t count;
    struct declaration *found = submodule_declarations(o, &count);
    if (!found)
        return -1;
    int result = 0;
    for (size_t i = 0; !result && i < scan->used; i += strlen(scan->links + i) + 1) {
        const char *path = scan->links + i;
        size_t low = 0, high = count;
        while (low < high) {
            size_t middle = low + (high - low) / 2;
            if (strcmp(found[middle].path, path) < 0)
                low = middle + 1;
            else
                high = middle;
        }
        result = low == count || strcmp(found[low].path, path) || !found[low].usable;
    }
    free(found);
    return result;
}

int embedded_repositories(struct output *o, int dirfd, const char *root)
{
    struct link_scan *scan = malloc(sizeof *scan);
    int result = scan ? read_links(scan, o, dirfd, root) : -1;
    if (!result && scan->used)
        result = undeclared(scan, o, dirfd, root);
    free(scan);
    return result;
}
