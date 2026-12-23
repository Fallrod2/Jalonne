#define _XOPEN_SOURCE 700
#include "snapshot.h"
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

static enum saved_worktree_state worktree_identity(const char *root,
                                                    struct saved_worktree *worktree)
{
    struct stat root_status, marker_status;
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
    if (lstat(marker, &marker_status))
        return unavailable_error(errno) ? SAVED_WORKTREE_UNAVAILABLE : SAVED_WORKTREE_ERROR;
    if (!S_ISDIR(marker_status.st_mode) && !S_ISREG(marker_status.st_mode))
        return SAVED_WORKTREE_UNAVAILABLE;
    worktree->root_device = root_status.st_dev;
    worktree->root_inode = root_status.st_ino;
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
    /* A marker swapped for a FIFO since lstat must not block the inspection. */
    int flags = O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC;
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

/* Tags of an ls-files -v -z stream: one byte, a space, a nonempty path and NUL. */
struct flag_scan {
    bool absent, assumed;
    unsigned position;
};

static int scan_flags(void *context, const char *data, size_t len)
{
    struct flag_scan *scan = context;
    for (size_t i = 0; i < len; i++) {
        char c = data[i];
        if (scan->position == 3) {
            const char *end = memchr(data + i, 0, len - i);
            if (!end)
                return 0;
            i = (size_t)(end - data);
            scan->position = 0;
            continue;
        }
        if (!c || (scan->position == 1 && c != ' '))
            return -1;
        if (!scan->position) {
            scan->absent |= c == 'S';
            scan->assumed |= c != 'S' && c != 'H' && c != 'M';
        }
        scan->position++;
    }
    return 0;
}

/* Publish counts only when both streams succeeded and ended on a record. Return
 * 2 if an index flag can still hide an edit, -1 if unavailable. Submodule
 * pointers belong to this repository. "dirty" compares them without starting
 * Git in a submodule. */
static int read_status(struct session *s, struct output *o, const char *path, int dirfd)
{
    char *dir = dirfd >= 0 ? "." : (char *)path;
    struct flag_scan flags = {0};
    /* List the whole worktree, as status does, even from a nested directory.
     * Without --sparse, Git expands a sparse index and can write tree objects. */
    if (git_stream(o, dirfd, (char *const[]){
            "-C", dir, "--no-literal-pathspecs", CHECK_PRESENT_FILES,
            "ls-files", "-v", "-z", "--sparse", "--full-name", "--", ":/", NULL},
            scan_flags, &flags) || o->warned || flags.position)
        return -1;
    /* Sparse checkout explains absent files. Otherwise one may be a deletion. */
    if (flags.assumed ||
        (flags.absent && (SCAN_GIT(o, dirfd, path, "config", "--type=bool", "--get",
                                   "core.sparseCheckout") || strcmp(o->data, "true\n"))))
        return 2;
    struct status_scan scan = {0};
    if (git_stream(o, dirfd, (char *const[]){
            "-C", dir, CHECK_PRESENT_FILES, "status", "--porcelain=v1", "-z", "--no-renames",
            "--untracked-files=all", "--ignore-submodules=dirty", NULL},
            scan_status, &scan) || o->warned || scan.position)
        return -1;
    s->staged = scan.staged;
    s->modified = scan.modified;
    s->untracked = scan.untracked;
    return 0;
}

int scan_changes(struct session *s, struct output *o, const char *path)
{
    s->staged = s->modified = s->untracked = -1;
    int filters = GIT(o, "-C", (char *)path, "config", "--name-only", "--get-regexp",
                      "^filter\\..*\\.(clean|process)$");
    if (filters != 1)
        return filters == 0 ? 1 : -1;
    return read_status(s, o, path, -1);
}

/* Git also returns 1 for HEAD^{commit} when the branch names a missing or
 * damaged commit. Only a HEAD without any object ID is unborn. */
static bool unborn(struct output *o, int dirfd, const char *path)
{
    int rc = path ? GIT(o, "-C", (char *)path, "rev-parse", "--verify", "--quiet", "HEAD") :
                    GIT_AT(o, dirfd, "rev-parse", "--verify", "--quiet", "HEAD");
    return rc == 1;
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
    } else if (rc != 1 || !*s->branch || !unborn(o, -1, path))
        return -1;
    scan_changes(s, o, path);
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root)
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
    } else if (rc != 1 || !*s->branch || !unborn(o, dirfd, NULL))
        return -1;

    s->staged = s->modified = s->untracked = -1;
    int filters = GIT_AT(o, dirfd, "config", "--name-only", "--get-regexp",
                         "^filter\\..*\\.(clean|process)$");
    if (filters == 1)
        read_status(s, o, NULL, dirfd);
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

int snapshot(struct session *s, struct output *o)
{
    return snapshot_at(s, o, ".");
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

#define INDEX_GIT(out, dirfd, root, ...) \
    ((dirfd) >= 0 ? GIT_AT((out), (dirfd), __VA_ARGS__) : \
                    GIT((out), "-C", (char *)(root), __VA_ARGS__))

static int path_order(const void *left, const void *right)
{
    return strcmp(*(const char *const *)left, *(const char *const *)right);
}

/* Sort the submodule.NAME.path values of git config -z --list for lookup.
 * The caller frees the single block holding the pointers and their text. */
static const char **declared_paths(const struct output *o, size_t *count)
{
    size_t entries = 0;
    for (size_t i = 0; i < o->len; i += strlen(o->data + i) + 1)
        entries++;
    const char **paths = malloc(entries * sizeof *paths + o->len + 1);
    if (!paths)
        return NULL;
    const char *text = memcpy(paths + entries, o->data, o->len + 1);
    *count = 0;
    for (size_t i = 0; i < o->len; i += strlen(text + i) + 1) {
        const char *key = text + i;
        const char *value = strchr(key, '\n');
        /* Git ignores an empty submodule name and a path without a value. */
        if (value && value - key > (ptrdiff_t)sizeof "submodule..path" - 1 &&
            !strncmp(key, "submodule.", 10) && !strncmp(value - 5, ".path", 5))
            paths[(*count)++] = value + 1;
    }
    qsort(paths, *count, sizeof *paths, path_order);
    return paths;
}

int embedded_repositories(struct output *o, int dirfd, const char *root)
{
    /* Modes alone let a large index without links fit in the bounded reply. */
    if (INDEX_GIT(o, dirfd, root, "ls-files", "--format=%(objectmode)") || o->len % 7)
        return -1;
    bool linked = false;
    for (size_t i = 0; i < o->len; i += 7) {
        if (o->data[i + 6] != '\n')
            return -1;
        linked |= !strncmp(o->data + i, "160000", 6);
    }
    if (!linked)
        return 0;
    if (INDEX_GIT(o, dirfd, root, "ls-files", "-z", "--", ".gitmodules"))
        return -1;
    if (strcmp(o->data, ".gitmodules"))
        return 1;
    /* Read the recorded file, as an ignored or edited copy does not travel.
     * --list fails on an unmerged or malformed file, unlike --get-regexp. */
    if (INDEX_GIT(o, dirfd, root, "config", "--blob=:.gitmodules", "--no-includes",
                  "-z", "--list"))
        return -1;
    size_t count;
    const char **paths = declared_paths(o, &count);
    if (!paths)
        return -1;
    int result = INDEX_GIT(o, dirfd, root, "ls-files", "-z",
                           "--format=%(objectmode) %(path)") ? -1 : 0;
    for (size_t i = 0; !result && i < o->len;) {
        const char *entry = o->data + i;
        size_t n = strlen(entry);
        if (n < 8 || i + n >= o->len || entry[6] != ' ')
            result = -1;
        else if (!strncmp(entry, "160000", 6)) {
            const char *path = entry + 7;
            if (!bsearch(&path, paths, count, sizeof *paths, path_order))
                result = 1;
        }
        i += n + 1;
    }
    free(paths);
    return result;
}
