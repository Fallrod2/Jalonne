#define _XOPEN_SOURCE 700
#include "snapshot.h"
#include "codes.h"
#include "letters.h"
#include "modules.h"
#include "receipt.h"
#include "rewrites.h"
#include "rules.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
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

/* files and dir are the replies of rev-parse --show-ref-format and --git-dir. */
static int operation_in(struct operation *op, struct output *o, int dirfd, bool files,
                        const char *dir)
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

int pending_operation(struct operation *op, struct output *o, int dirfd)
{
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
    return operation_in(op, o, dirfd, files, dir);
}

enum { MAX_REF_DEPTH = 64, MAX_REF_ENTRIES = 1000000 };

/* Follow links as Git does. The limits end a walk through links that form a loop. */
static bool readable_below(int parent, const char *name, int depth, int *visited)
{
    struct stat st;
    if (fstatat(parent, name, &st, 0)) {
        char target[14];
        if (errno != ENOENT)
            return false;
        /* Nothing there, or an old symbolic ref such as origin/HEAD, which names
         * another ref. Any other dangling link can hide refs. */
        ssize_t n = readlinkat(parent, name, target, sizeof target);
        return n < 0 ? errno == ENOENT : n > 13 && !memcmp(target, "refs/remotes/", 13);
    }
    if (!S_ISDIR(st.st_mode)) /* Git reports a ref that it cannot read. */
        return true;
    int fd = depth > MAX_REF_DEPTH ? -1 :
             openat(parent, name, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    DIR *dir = fd < 0 ? NULL : fdopendir(fd);
    if (!dir) {
        bool absent = depth <= MAX_REF_DEPTH && fd < 0 && errno == ENOENT;
        if (fd >= 0)
            close(fd);
        return absent;
    }
    bool readable = true;
    while (readable) {
        errno = 0;
        struct dirent *entry = readdir(dir);
        if (!entry) {
            readable = !errno;
            break;
        }
        /* Git ignores hidden entries and its own lock files. */
        size_t n = strlen(entry->d_name);
        if (*entry->d_name == '.' || (n >= 5 && !strcmp(entry->d_name + n - 5, ".lock")))
            continue;
        readable = ++*visited <= MAX_REF_ENTRIES &&
                   readable_below(fd, entry->d_name, depth + 1, visited);
    }
    closedir(dir);
    return readable;
}

bool refs_readable(struct output *o, int dirfd)
{
    if (GIT_AT(o, dirfd, "rev-parse", "--show-ref-format", "--git-common-dir"))
        return false;
    char *path = memchr(o->data, '\n', o->len);
    if (!path || o->data[o->len - 1] != '\n' || memchr(o->data, 0, o->len))
        return false;
    *path++ = 0;
    o->data[o->len - 1] = 0;
    /* Without its tables Git cannot read HEAD either, so no caller gets here. */
    if (!strcmp(o->data, "reftable"))
        return true;
    if (strcmp(o->data, "files"))
        return false;
    int common = openat(dirfd, path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    int refs = common < 0 ? -1 :
               openat(common, "refs", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    int visited = 0;
    bool readable = refs >= 0 &&
        readable_below(refs, "heads", 0, &visited) &&
        readable_below(refs, "remotes", 0, &visited) &&
        readable_below(refs, "tags", 0, &visited);
    if (refs >= 0)
        close(refs);
    if (common >= 0)
        close(common);
    return readable;
}

bool operation_pending(const struct operation *op)
{
    return op->kind && (op->autostash || strcmp(op->kind, "none"));
}

void operation_text(const struct operation *op, int room, char text[80])
{
    if (!op->kind) {
        strcpy(text, room < 27 ? "operation unknown" : "operation state unavailable");
        return;
    }
    if (!strcmp(op->kind, "none")) {
        strcpy(text, !op->autostash ? "none" :
                     room < 23 ? "autostash pending" : "edits held in autostash");
        return;
    }
    int n = snprintf(text, 80, "unfinished %s, %s", op->kind,
                     op->autostash ? "edits held in autostash" : "review git status");
    if (n > room)
        n = snprintf(text, 80, "unfinished %s%s", op->kind,
                     op->autostash ? ", autostash pending" : "");
    /* Name the hidden edits first, so that clipping cannot remove them. */
    if (n > room && op->autostash)
        snprintf(text, 80, "autostash pending, %s", op->kind);
}

bool valid_oid(const char *s)
{
    size_t n = strlen(s);
    return (n == 40 || n == 64) && strspn(s, "0123456789abcdef") == n;
}

/* Use the pinned directory when dirfd is valid, or path otherwise. */
#define SCAN_GIT(out, dirfd, path, ...) \
    ((dirfd) >= 0 ? GIT_AT((out), (dirfd), __VA_ARGS__) : \
                    GIT((out), "-C", (char *)(path), __VA_ARGS__))

/* Git ends every record with this byte, NUL with -z. Without it, the end of the reply
 * is missing even if Git exited 0, and the last record can mean something else. */
static bool ends_with(const struct output *o, char last)
{
    return !o->len || o->data[o->len - 1] == last;
}

bool resolve_commit(struct output *o, const char *id, char dest[65])
{
    return resolve_commit_at_fd(o, -1, id, dest);
}

bool resolve_commit_at_fd(struct output *o, int dirfd, const char *id, char dest[65])
{
    char ref[80];
    if (id && !valid_oid(id))
        return false;
    int n = snprintf(ref, sizeof ref, "%s^{commit}", id ? id : "HEAD");
    return n > 0 && (size_t)n < sizeof ref &&
           !SCAN_GIT(o, dirfd, ".", "rev-parse", "--verify", ref) &&
           !read_line(o, dest, 65) && valid_oid(dest) && (!id || !strcmp(dest, id));
}

/* Entries are sorted by path, with one entry per stage. */
void index_conflicts(struct session *s, struct output *o, int dirfd, const char *path)
{
    s->conflicts = -1;
    char *dir = dirfd >= 0 ? "." : (char *)path;
    char *const args[] = {"-C", dir, "--no-literal-pathspecs", KEEP_SPARSE_INDEX,
                          "ls-files", "--unmerged", "-z", "--sparse", "--full-name",
                          "--", ":/", NULL};
    if ((dirfd >= 0 ? git_run_at(o, dirfd, args) : git_run(o, args)) ||
        (o->len && o->data[o->len - 1]))
        return;
    const char *previous = "";
    int conflicts = 0;
    for (size_t i = 0; i < o->len; i += strlen(o->data + i) + 1) {
        const char *name = strchr(o->data + i, '\t');
        if (!name)
            return;
        conflicts += strcmp(previous, name) != 0;
        previous = name;
    }
    s->conflicts = conflicts;
}

/* Porcelain v1 marks an unmerged path with U, AA or DD. It also counts once as
 * staged and once as modified. */
static bool unmerged(const char *code)
{
    return code[0] == 'U' || code[1] == 'U' ||
           (code[0] == code[1] && (code[0] == 'A' || code[0] == 'D'));
}

/* Totals of a porcelain v1 -z stream, plus the position in the current record.
 * Paths are skipped, not stored, so memory stays fixed for any reply size. */
struct status_scan {
    int staged, modified, untracked, conflicts;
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
                scan->conflicts += unmerged(scan->code);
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

/* For one command only, Git then ignores skip-worktree on files that exist. */
#define CHECK_PRESENT_FILES "-c", "core.sparseCheckout=true", \
                            "-c", "sparse.expectFilesOutsideOfPatterns=false"

/* Tags of an ls-files -v -z stream: one byte, a space, a nonempty path and NUL.
 * Paths are relative to the open directory. */
struct flag_scan {
    int directory;
    bool absent, assumed;
    bool outside; /* A collapsed directory of a sparse index exists on disk. */
    bool present; /* A skip-worktree file exists on disk. */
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
    else if (scan->path[scan->length - 1] == '/')
        scan->outside = true;
    else
        scan->present = true;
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

struct link_scan;
static int scan_links(void *context, const char *data, size_t len);
static void reset_links(struct link_scan *links);
static bool links_complete(const struct link_scan *links);
struct path_list;
static void keep_names(struct link_scan *links, struct path_list *names);

/* An ls-files -v --stage -z stream: a tag, a space, "MODE ID STAGE", a tab, a
 * nonempty path and NUL. Pass each scan the records of its own listing. */
struct index_scan {
    struct flag_scan flags;
    struct link_scan *links;
    bool refused; /* The links are unusable. The flags still count. */
    enum { INDEX_TAG, INDEX_ENTRY, INDEX_PATH } part;
};

static void pass_links(struct index_scan *scan, const char *data, size_t len)
{
    scan->refused = scan->refused || scan_links(scan->links, data, len);
}

static int scan_index(void *context, const char *data, size_t len)
{
    struct index_scan *scan = context;
    if (!scan->links)
        return scan_flags(&scan->flags, data, len);
    while (len) {
        size_t n = 1;
        if (scan->part == INDEX_TAG) {
            if (scan_flags(&scan->flags, data, 1))
                return -1;
            scan->part = scan->flags.position == 2 ? INDEX_ENTRY : INDEX_TAG;
        } else if (scan->part == INDEX_ENTRY) {
            const char *tab = memchr(data, '\t', len);
            n = tab ? (size_t)(tab - data) : len;
            if (memchr(data, 0, n))
                return -1;
            pass_links(scan, data, n);
            if (tab) {
                pass_links(scan, " ", 1);
                scan->part = INDEX_PATH;
                n++;
            }
        } else {
            const char *end = memchr(data, 0, len);
            n = end ? (size_t)(end - data) + 1 : len;
            if (scan_flags(&scan->flags, data, n))
                return -1;
            pass_links(scan, data, n);
            scan->part = end ? INDEX_TAG : INDEX_PATH;
        }
        data += n;
        len -= n;
    }
    return 0;
}

/* The untracked cache can repeat omissions made under another core.ignoreCase. */
#define UNCACHED "core.untrackedCache=false"

/* Whether .GIT also names the root's .git entry. */
static bool ignores_case(int dirfd, const char *root)
{
    int fd = dirfd >= 0 ? dirfd : open(root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    struct stat marker, other;
    bool ignored = fd >= 0 && !fstatat(fd, ".git", &marker, AT_SYMLINK_NOFOLLOW) &&
                   !fstatat(fd, ".GIT", &other, AT_SYMLINK_NOFOLLOW) &&
                   marker.st_dev == other.st_dev && marker.st_ino == other.st_ino;
    if (fd >= 0 && fd != dirfd)
        close(fd);
    return ignored;
}

/* A copied checkout or global configuration can set core.ignoreCase on a
 * case-sensitive filesystem. Git then omits a new file whose name differs from
 * a tracked one only by case. Keep the setting only on a volume that ignores case.
 * Without that evidence, override it and risk an extra alert. */
static char *case_setting(int dirfd, const char *root)
{
    return ignores_case(dirfd, root) ? UNCACHED : "core.ignoreCase=false";
}

enum { ATTR_BATCH = 2048, ATTR_BYTES = 64 * 1024, PATHS_LIMIT = 8 * 1024 * 1024 };

/* Configured drivers that no path selects, with the settings that disable them. */
struct idle_filters {
    size_t count;
    char name[FILTER_LIMIT][FILTER_NAME];
    char disable[FILTER_LIMIT][3][FILTER_NAME + sizeof "filter..required=true"];
    char *fold; /* See case_setting. The proof and status must see the same files. */
};

int configured_filters(struct output *o, int dirfd, const char *path, bool *no_exclusion)
{
    *no_exclusion = false;
    int rc = SCAN_GIT(o, dirfd, path, "config", "-z", "--get-regexp",
                      "^filter\\..*\\.(clean|process)$|^remote\\..*\\.fetch$");
    if (rc) {
        *no_exclusion = rc == 1; /* Git exits 1 when there is none. */
        return rc;
    }
    bool excluded = false, valid = o->len && ends_with(o, 0);
    size_t used = 0;
    for (size_t at = 0; valid && at < o->len;) {
        /* A key, then a newline and the value if there is one. */
        char *key = o->data + at;
        size_t size = strlen(key), n = strcspn(key, "\n");
        at += size + 1;
        if (!strncmp(key, "filter.", 7)) {
            memmove(o->data + used, key, n);
            used += n;
            o->data[used++] = '\n';
        } else if (!strncmp(key, "remote.", 7))
            excluded |= n < size && key[n + 1] == '^';
        else
            valid = false;
    }
    o->len = valid ? used : 0;
    o->data[o->len] = 0;
    *no_exclusion = valid && !excluded;
    return valid ? !used : -1;
}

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

/* Git also matches attribute patterns as core.ignoreCase says. */
#define ATTR_COMMAND(fold) "-c", UNCACHED, "-c", (fold), "check-attr", "-z", "filter", "--"
enum { ATTR_PATHS = 8 };

/* args holds ATTR_COMMAND and count paths. Every reply must name its path. Git exits
 * 0 after skipping an attributes file, so a warning also fails. */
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
        if (i > o->len || strcmp(field[0], args[ATTR_PATHS + k]) || strcmp(field[1], "filter") ||
            strchr(field[2], '\n'))
            return false;
        for (size_t j = 0; j < idle->count; j++)
            if (!strcmp(field[2], idle->name[j]))
                return false;
    }
    return i == o->len;
}

/* A list of paths, read whole before the first query about them. */
struct path_list {
    char *data;
    size_t len, size;
    bool full; /* Git listed more than PATHS_LIMIT. */
};

static int add_paths(void *context, const char *data, size_t len)
{
    struct path_list *list = context;
    if (len > PATHS_LIMIT - list->len) {
        list->full = true;
        return -1;
    }
    if (len > list->size - list->len) {
        size_t size = 2 * (list->len + len);
        size = size < PATHS_LIMIT ? size : PATHS_LIMIT;
        char *grown = realloc(list->data, size);
        if (!grown)
            return -1;
        list->data = grown;
        list->size = size;
    }
    memcpy(list->data + list->len, data, len);
    list->len += len;
    return 0;
}

/* A stream that must repeat a list that was read before. */
struct repeat {
    const struct path_list *list;
    size_t at;
};

static int repeats_list(void *context, const char *data, size_t len)
{
    struct repeat *repeat = context;
    if (len > repeat->list->len - repeat->at ||
        memcmp(repeat->list->data + repeat->at, data, len))
        return -1;
    repeat->at += len;
    return 0;
}

/* The characters of a value in an attr: pathspec that every locale accepts. */
static bool plain_names(const struct idle_filters *idle)
{
    static const char plain[] =
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_";
    for (size_t k = 0; k < idle->count; k++)
        if (strspn(idle->name[k], plain) != strlen(idle->name[k]))
            return false;
    return true;
}

/* Ask one process for the tracked paths that select no driver of plain_names. Only the
 * whole list again, from a Git that neither failed nor warned, shows that none selects
 * one. An empty or cut reply is shorter than the list and proves nothing. */
static bool tracked_unselected(const struct idle_filters *idle, struct output *o, int dirfd,
                               const struct path_list *list)
{
    static const char start[] = ":(top,exclude,attr:filter=";
    char specs[FILTER_LIMIT][sizeof start + FILTER_NAME + 1];
    char *args[16 + FILTER_LIMIT] = {"--no-literal-pathspecs", KEEP_SPARSE_INDEX,
                                     "-c", idle->fold, "ls-files", "-z", "--cached", "--sparse",
                                     "--", ":/"};
    size_t n = 0;
    while (args[n])
        n++;
    for (size_t k = 0; k < idle->count; k++) {
        snprintf(specs[k], sizeof specs[k], "%s%s)", start, idle->name[k]);
        args[n++] = specs[k];
    }
    struct repeat repeat = {.list = list};
    return !git_stream(o, dirfd, args, repeats_list, &repeat) && !o->warned &&
           repeat.at == list->len;
}

/* Ask Git which filter attribute the paths of one list have. */
static bool list_unselected(const struct idle_filters *idle, struct output *o, int dirfd,
                            struct path_list *list, bool tracked)
{
    list->len = 0;
    /* Cover the whole worktree from a nested directory. An attr: pathspec would
     * skip untracked files below a directory without the attribute. */
    char *const cached[] = {"--no-literal-pathspecs", KEEP_SPARSE_INDEX, "ls-files", "-z",
                            "--cached", "--sparse", "--", ":/", NULL};
    char *const others[] = {"--no-literal-pathspecs", "-c", UNCACHED, "-c", idle->fold,
                            "ls-files", "-z", "--others", "--exclude-standard", "--", ":/", NULL};
    if (git_stream(o, dirfd, tracked ? cached : others, add_paths, list) || o->warned)
        return false;
    if (!list->len)
        return true;
    /* A list cut inside a path proves nothing about the paths after it. */
    if (list->data[list->len - 1])
        return false;
    /* A collapsed sparse directory hides the paths it contains. Stop before a query,
     * which could expand the index. Untracked repositories end with a slash too. */
    for (size_t i = 1; tracked && i < list->len; i++)
        if (!list->data[i] && list->data[i - 1] == '/')
            return false;
    /* Every check-attr process reads the whole index again. */
    if (tracked && plain_names(idle))
        return tracked_unselected(idle, o, dirfd, list);
    char *args[ATTR_PATHS + ATTR_BATCH + 1] = {ATTR_COMMAND(idle->fold)};
    size_t count = 0, bytes = 0;
    for (size_t i = 0; i < list->len;) {
        char *path = list->data + i;
        size_t n = strlen(path);
        if (!n)
            return false;
        args[ATTR_PATHS + count++] = path;
        bytes += n + 1;
        i += n + 1;
        if (count == ATTR_BATCH || bytes >= ATTR_BYTES || i == list->len) {
            args[ATTR_PATHS + count] = NULL;
            if (!paths_unselected(idle, o, dirfd, args, count))
                return false;
            count = bytes = 0;
        }
    }
    return true;
}

/* FILTERS_UNUSED only if Git reports that no tracked or untracked path selects any
 * filter of read_filters. Ignored files are outside the scan. */
static enum filter_proof filters_idle(const struct idle_filters *idle, struct output *o,
                                      const char *path, int dirfd)
{
    int fd = dirfd >= 0 ? dirfd : open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    struct path_list list = {0};
    bool unselected = fd >= 0 && list_unselected(idle, o, fd, &list, true) &&
                      list_unselected(idle, o, fd, &list, false);
    free(list.data);
    if (fd >= 0 && fd != dirfd)
        close(fd);
    return unselected ? FILTERS_UNUSED : list.full ? PATHS_OVER_LIMIT : FILTERS_UNPROVEN;
}

enum filter_proof filters_unused(struct output *o)
{
    struct idle_filters idle = {0};
    if (!read_filters(&idle, o) || GIT(o, "rev-parse", "--show-toplevel") || o->warned ||
        o->data[0] != '/' || o->data[o->len - 1] != '\n' || strlen(o->data) != o->len)
        return FILTERS_UNPROVEN;
    o->data[o->len - 1] = 0;
    idle.fold = case_setting(-1, o->data);
    return filters_idle(&idle, o, ".", -1);
}

/* Add the options that disable these drivers after the first n arguments. */
static size_t disable_filters(const struct idle_filters *idle, char *args[], size_t n)
{
    for (size_t i = 0; i < idle->count * 3; i++) {
        args[n++] = "-c";
        args[n++] = (char *)idle->disable[i / 3][i % 3];
    }
    return n;
}

/* The queries before status take time. Do not start it with a new, unchecked filter. */
static bool filters_unchanged(const struct idle_filters *idle, struct output *o,
                              const char *path, int dirfd)
{
    struct idle_filters now = {0};
    bool ignored;
    return !configured_filters(o, dirfd, path, &ignored) && read_filters(&now, o) &&
           now.count == idle->count && !memcmp(now.name, idle->name, sizeof now.name);
}

/* The volume ignores case, so the next listing must keep its paths. */
static void want_names(struct inspection *in)
{
    in->folds = true;
    in->named = false;
    if (!in->names)
        in->names = calloc(1, sizeof *in->names);
    if (in->names) {
        in->names->len = 0;
        in->names->full = false;
    }
}

/* Publish counts only when both streams succeeded and ended on a record. Return
 * 2 if an index flag can still hide an edit, 3 if only a write could tell, -1 if
 * unavailable. Submodule pointers belong to this repository. "dirty" compares
 * them without starting Git in a submodule. */
static int read_status(struct session *s, struct output *o, const char *path, int dirfd,
                       struct idle_filters *idle, struct inspection *in)
{
    char *dir = dirfd >= 0 ? "." : (char *)path;
    struct index_scan index = {.flags = {.directory = dirfd}, .links = in ? in->links : NULL};
    struct flag_scan flags = index.flags;
    if (dirfd < 0)
        /* With links, the listing below names every path from the top. */
        flags.directory = open(index.links ? s->root : path,
                               O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (flags.directory < 0)
        return -1;
    index.flags.directory = flags.directory;
    if (index.links)
        reset_links(index.links);
    if (in && in->letters && !strcmp(idle->fold, UNCACHED)) { /* See case_setting. */
        want_names(in);
        if (index.links)
            keep_names(index.links, in->names);
    }
    /* List the whole worktree, as status does, even from a nested directory.
     * Without --sparse, Git expands a sparse index and can write tree objects. */
    int failed = git_stream(o, dirfd, (char *const[]){
        "-C", dir, "--no-literal-pathspecs", KEEP_SPARSE_INDEX,
        "ls-files", "-v", "-z", "--sparse", index.links ? "--stage" : "--cached",
        /* .gitmodules names paths from the top, even in a repository found above. */
        index.links ? "--full-name" : "--cached", "--", ":/", NULL},
        scan_index, &index);
    if (dirfd < 0)
        close(flags.directory);
    flags = index.flags;
    if (failed || o->warned || flags.position)
        return -1;
    if (in)
        in->listed = index.links && !index.refused && links_complete(index.links);
    if (in && in->names)
        in->named = index.links && !index.refused && !in->names->full;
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
    char *args[10 + FILTER_LIMIT * 6 + sizeof status / sizeof *status] = {
        "-C", dir, CHECK_PRESENT_FILES, "-c", UNCACHED, "-c", idle->fold
    };
    size_t n = disable_filters(idle, args, 10);
    memcpy(args + n, status, sizeof status);
    struct status_scan scan = {0};
    if (git_stream(o, dirfd, args, scan_status, &scan) || o->warned || scan.position)
        return -1;
    s->staged = scan.staged;
    s->modified = scan.modified;
    s->untracked = scan.untracked;
    s->conflicts = scan.conflicts;
    /* Only with sparse checkout does a plain git status compare such a file. */
    s->hidden = flags.present && scan.modified &&
        (SCAN_GIT(o, dirfd, path, "config", "--type=bool", "--get", "core.sparseCheckout") ||
         strcmp(o->data, "true\n"));
    return 0;
}

static int scan_worktree(struct session *s, struct output *o, const char *path, int dirfd,
                         const char *root, struct inspection *in)
{
    struct idle_filters idle = {0};
    s->staged = s->modified = s->untracked = s->conflicts = -1;
    s->hidden = s->no_exclusion = false;
    s->settings = (struct scan_settings){0};
    if (!scan_enabled)
        return s->scan = -1;
    int filters = configured_filters(o, dirfd, path, &s->no_exclusion);
    idle.fold = case_setting(dirfd, root);
    enum filter_proof proof = filters == 0 && read_filters(&idle, o) ?
                              filters_idle(&idle, o, path, dirfd) : FILTERS_UNPROVEN;
    s->scan = filters == 1 || proof == FILTERS_UNUSED ?
                  read_status(s, o, path, dirfd, &idle, in) :
              proof == PATHS_OVER_LIMIT ? 4 : filters == 0 ? 1 : -1;
    if (!s->scan) {
        s->settings.fold = idle.fold;
        s->settings.count = idle.count;
        memcpy(s->settings.name, idle.name, sizeof idle.name);
    }
    /* Name the cause here, before another Git call replaces it. */
    enum git_failure failure = s->scan ? git_last_failure() : GIT_COMPLETED;
    if (failure == GIT_TIMEOUT)
        s->scan = -2;
    else if (failure == GIT_KILLED || failure == GIT_NOT_STARTED)
        s->scan = failure == GIT_KILLED ? -3 : -4;
    return s->scan;
}

int scan_changes(struct session *s, struct output *o, const char *path, const char *root)
{
    return scan_worktree(s, o, path, -1, root, NULL);
}

const struct scan_cause *scan_cause(const struct session *s)
{
    static const struct scan_cause
        filtered = {{CODE_GIT_FILTERS,
                     "Git filters block the scan, run git status if you trust the filter"},
                    "Git filters", "git status   /   if you trust the filter",
                    "git status  (if trusted)"},
        flagged = {{CODE_INDEX_FLAGS, "index flags may hide edits, check git ls-files -v :/"},
                   "index flags", "git ls-files -v :/", "git ls-files -v :/"},
        sparse = {{CODE_SPARSE_FILES, "files outside the sparse checkout, run git status"},
                  "sparse files", "git status", "git status"},
        crowded = {{CODE_CHANGES_UNKNOWN, PATHS_OVER_TEXT
                    ", run git status if you trust your Git filters"},
                   "path limit", "git status   /   if you trust filters",
                   "git status  (if trusted)"},
        stalled = {{CODE_CHANGES_UNKNOWN, "Git scan timed out, see JALONNE_GIT_TIMEOUT"},
                   "Git timed out", "git status   /   see JALONNE_GIT_TIMEOUT", "git status"},
        killed = {{CODE_CHANGES_UNKNOWN, "Git process was killed"},
                  "Git killed", "git status", "git status"},
        unstarted = {{CODE_CHANGES_UNKNOWN, "Git could not start"},
                     "Git not run", "j doctor", "j doctor"},
        failed = {{CODE_CHANGES_UNKNOWN, "Git scan failed, check git status"},
                  "scan failed", "git status", "git status"},
        edited = {{CODE_CHANGED, "files changed during inspection"},
                  "files changed", "git status", "git status"};
    if (s->staged >= 0)
        return NULL;
    switch (s->scan) {
    case 0: return &edited; /* A later scan gave other counts. */
    case 1: return &filtered;
    case 2: return &flagged;
    case 3: return &sparse;
    case 4: return &crowded;
    case -2: return &stalled;
    case -3: return &killed;
    case -4: return &unstarted;
    default: return &failed;
    }
}

void scan_text(const struct session *s, int room, char text[48])
{
    const struct scan_cause *cause = scan_cause(s);
    const char *brief = cause ? cause->brief : "";
    if (snprintf(text, 48, "changes unknown (%s)", brief) > room &&
        snprintf(text, 48, "unknown, %s", brief) > room)
        snprintf(text, 48, "%s", brief);
}

/* After HEAD^{commit} fails, distinguish an ID (0) from an unborn branch (1)
 * and an inconclusive query (-1). A missing object can still have an ID. */
static int head_status(struct output *o, int dirfd, const char *path)
{
    int rc = SCAN_GIT(o, dirfd, path, "rev-parse", "--verify", "--quiet", "HEAD");
    if (rc)
        return rc == 1 ? 1 : -1;
    char id[65];
    return !read_line(o, id, sizeof id) && valid_oid(id) ? 0 : -1;
}

static bool same_file(const struct stat *a, const struct stat *b)
{
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino;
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

/* Identity of the Git directory that Git selects from path. The reply is one
 * path, which can itself contain a newline. */
static bool selected_repository(struct output *o, const char *path, struct stat *selected)
{
    if (GIT(o, "-C", (char *)path, "rev-parse", "--absolute-git-dir") ||
        o->len < 2 || o->data[o->len - 1] != '\n' || memchr(o->data, 0, o->len))
        return false;
    o->data[o->len - 1] = 0;
    return !stat(o->data, selected);
}

/* Git never searches a ceiling directory or its parents. Length of the closest
 * GIT_CEILING_DIRECTORIES entry above cwd, plus one, or zero without one. As in
 * Git, entries are resolved until an empty one, cwd itself is no ceiling, and
 * relative or unresolvable entries are ignored. */
static size_t discovery_ceiling(const char *cwd)
{
    size_t closest = 0, n;
    bool literal = false;
    for (const char *entry = getenv("GIT_CEILING_DIRECTORIES"); entry;
         entry = entry[n] ? entry + n + 1 : NULL) {
        n = strcspn(entry, ":");
        if (!n)
            literal = true;
        if (*entry != '/')
            continue;
        char *copy = strndup(entry, n);
        char *resolved = copy && !literal ? realpath(copy, NULL) : NULL;
        const char *ceiling = literal ? copy : resolved;
        if (ceiling) {
            size_t length = strlen(ceiling);
            if (ceiling[length - 1] == '/')
                length--;
            if (!strncmp(cwd, ceiling, length) && cwd[length] == '/' &&
                cwd[length + 1] && length + 1 > closest)
                closest = length + 1;
        }
        free(resolved);
        free(copy);
    }
    return closest;
}

/* Look for a repository where Git does, from path upwards. The first .git that is
 * not an empty directory must be the selected repository. Git stops with an error
 * at an invalid .git file, so a regular file is the one it selected. Without a
 * selection, the search ends at a ceiling or filesystem boundary, as in Git.
 * Return 0 if the selected repository comes first, or if there is no candidate and
 * no selection, 1 for any other candidate, -1 if unknown. */
static int search_upwards(const char *path, const struct stat *selected)
{
    static const char marker[] = "/.git";
    char entry[4096 + sizeof marker];
    struct stat start, here, st;
    char *dir = realpath(path, NULL);
    size_t n = dir ? strlen(dir) : 4096;
    if (n < 4096)
        memcpy(entry, dir, n + 1);
    free(dir);
    if (n >= 4096 || stat(entry, &start))
        return -1;
    size_t ceiling = selected ? 0 : discovery_ceiling(entry);
    /* Any value lifts the boundary: at worst this inspects more parents. */
    bool across = selected || getenv("GIT_DISCOVERY_ACROSS_FILESYSTEM");
    if (n == 1)
        n = 0;
    for (;;) {
        entry[n ? n : 1] = 0;
        if (stat(entry, &here))
            return -1;
        if (!across && here.st_dev != start.st_dev)
            return 0;
        memcpy(entry + n, marker, sizeof marker);
        if (marker_present(entry)) {
            bool usable = !stat(entry, &st);
            if (selected && usable && (S_ISREG(st.st_mode) || same_file(&st, selected)))
                return 0;
            return usable || !lstat(entry, &st) ? 1 : -1;
        }
        /* Git also accepts the directory itself, as from inside .git. */
        if (selected && same_file(&here, selected))
            return 0;
        if (!n)
            return selected ? -1 : 0;
        while (entry[--n] != '/') {}
        if (n < ceiling)
            return 0;
    }
}

/* Git passes over a .git it cannot use and selects a repository above it. */
int unusable_marker(struct output *o, const char *path)
{
    struct stat selected;
    if (getenv("GIT_DIR"))
        return 0; /* An explicit choice, not a search. */
    return selected_repository(o, path, &selected) ? search_upwards(path, &selected) : -1;
}

static bool owned_root(struct output *o, const char *path, const char *root,
                       const struct stat *selected)
{
    char marker[sizeof ((struct session *)0)->root + 5], dir[4096];
    struct stat own;
    int n = snprintf(marker, sizeof marker, "%s/.git", root);
    if (n < 0 || (size_t)n >= sizeof marker)
        return false;
    if (!marker_present(marker))
        return true;
    if (stat(marker, &own))
        return false;
    /* Submodules and linked worktrees use a file that names the directory. */
    if (S_ISREG(own.st_mode) &&
        (GIT(o, "-C", (char *)path, "rev-parse", "--resolve-git-dir", marker) ||
         read_line(o, dir, sizeof dir) || stat(dir, &own)))
        return false;
    return same_file(&own, selected);
}

/* dir is the absolute Git directory that Git selected from path, and root its top level. */
static bool own_root(struct output *o, const char *path, const char *root, const char *dir)
{
    struct stat selected;
    return getenv("GIT_DIR") || (!stat(dir, &selected) && !search_upwards(path, &selected) &&
                                 owned_root(o, path, root, &selected));
}

/* core.worktree or GIT_WORK_TREE can name a directory that does not contain
 * path. Git then reports that directory as clean and never looks at path.
 * A parent holding another repository can hide path too, by ignoring it. So can
 * a repository Git selects above a damaged .git.
 * GIT_DIR is an explicit choice, so it may select a second repository there. */
int worktree_root(struct output *o, const char *path, char *root, size_t size)
{
    static const char inside[] = "true\n";
    size_t skip = sizeof inside - 1;
    *root = 0;
    if (GIT(o, "-C", (char *)path, "rev-parse", "--is-inside-work-tree", "--show-toplevel",
            "--absolute-git-dir") ||
        o->len < skip || memcmp(o->data, inside, skip) || memchr(o->data, 0, o->len))
        return -1;
    /* Exactly two more lines. A path that contains a newline is refused. */
    char *top = o->data + skip, *dir = strchr(top, '\n');
    char *end = dir ? strchr(dir + 1, '\n') : NULL;
    if (*top != '/' || !end || end != o->data + o->len - 1 || (size_t)(dir - top) >= size)
        return -1;
    *dir++ = *end = 0;
    strcpy(root, top);
    if (own_root(o, path, root, dir))
        return 0;
    /* Callers take a root left after a failure for a damaged repository here. */
    *root = 0;
    return -1;
}

/* dir is the absolute Git directory that Git selected from dirfd. */
static bool own_marker(int dirfd, const char *dir)
{
    struct stat own, selected;
    return !stat(dir, &selected) && !fstatat(dirfd, ".git", &own, 0) &&
           (S_ISREG(own.st_mode) || same_file(&own, &selected));
}

bool saved_root_selected(struct output *o, int dirfd, const char *root)
{
    char dir[4096];
    size_t n = strlen(root);
    if (GIT_AT(o, dirfd, "rev-parse", "--show-toplevel", "--absolute-git-dir") ||
        o->len <= n || memcmp(o->data, root, n) || o->data[n] != '\n')
        return false;
    o->len -= n + 1;
    memmove(o->data, o->data + n + 1, o->len + 1);
    return !read_line(o, dir, sizeof dir) && own_marker(dirfd, dir);
}

/* Read the branch and commit of a worktree whose root is already verified. */
static int read_revision(struct session *s, struct output *o, const char *path, int dirfd)
{
    int rc = SCAN_GIT(o, dirfd, path, "symbolic-ref", "--quiet", "HEAD");
    if (rc == 0) {
        if (read_line(o, s->branch, sizeof s->branch) ||
            strncmp(s->branch, "refs/heads/", 11) || !s->branch[11])
            return -1;
        memmove(s->branch, s->branch + 11, strlen(s->branch + 11) + 1);
    } else if (rc != 1)
        return -1;
    rc = SCAN_GIT(o, dirfd, path, "rev-parse", "--verify", "--quiet", "HEAD^{commit}");
    if (rc == 0) {
        if (read_line(o, s->head, sizeof s->head) || !valid_oid(s->head))
            return -1;
    } else {
        /* A missing object can return 1, a corrupt loose object 128. */
        if (rc != 1 && rc != 128)
            return -1;
        int head = head_status(o, dirfd, path);
        if (head == 0)
            return SNAPSHOT_COMMIT_UNREADABLE;
        if (rc != 1 || !*s->branch || head != 1)
            return -1;
    }
    s->staged = s->modified = s->untracked = s->conflicts = -1;
    return 0;
}

int revision_at_fd(struct session *s, struct output *o, int dirfd, const char *root)
{
    memset(s, 0, sizeof *s);
    if (!saved_root_selected(o, dirfd, root))
        return -1;
    strcpy(s->root, root);
    return read_revision(s, o, ".", dirfd);
}

int revision_again(const struct session *s, struct output *o, int dirfd)
{
    char same[sizeof s->head + sizeof s->branch + 16];
    snprintf(same, sizeof same, "%s\n%s%s\n", s->head, *s->branch ? "refs/heads/" : "HEAD",
             s->branch);
    int rc = SCAN_GIT(o, dirfd, ".", "rev-parse", "HEAD^{commit}", "--symbolic-full-name", "HEAD");
    if (rc < 0)
        return -1;
    const char *second = rc ? NULL : strchr(o->data, '\n');
    if (second && second[1])
        return strcmp(o->data, same) ? SNAPSHOT_MOVED : 0;
    /* Git names no branch without a commit, or if a branch is called HEAD. */
    struct session now = {0};
    rc = read_revision(&now, o, ".", dirfd);
    return rc ? rc : strcmp(now.branch, s->branch) || strcmp(now.head, s->head) ?
        SNAPSHOT_MOVED : 0;
}

/* Accept only one complete line per question. Any other reply, such as an extra line
 * from a path with a newline, leaves the decision to the separate queries. */
static bool parse_inspection(struct session *s, struct output *o, int dirfd,
                             const char *root, bool tracking, struct inspection *in)
{
    enum { DIRECTORY, CDUP, OBJECTS, FORMAT, LOCAL, COMMON, SHALLOW, COMMIT, BRANCH, UPSTREAM,
           FIELDS };
    static const char inside[] = "true\n";
    size_t skip = sizeof inside - 1, count = tracking ? FIELDS : UPSTREAM;
    if (o->warned || o->len <= skip || o->len > sizeof in->text ||
        memchr(o->data, 0, o->len) || memcmp(o->data, inside, skip))
        return false;
    memcpy(in->text, o->data, o->len);
    char *field[FIELDS], *top = in->text + skip, *end = in->text + o->len;
    /* A saved root is known, so it can contain a newline. */
    size_t left = o->len - skip, n = dirfd >= 0 ? strlen(root) : strcspn(o->data + skip, "\n");
    if (*top != '/' || n >= left || top[n] != '\n' || n >= sizeof s->root ||
        (dirfd >= 0 && memcmp(top, root, n)))
        return false;
    top[n] = 0;
    char *p = top + n + 1;
    for (size_t i = 0; i < count; i++) {
        char *line = memchr(p, '\n', (size_t)(end - p));
        if (!line)
            return false;
        *line = 0;
        field[i] = p;
        p = line + 1;
    }
    const char *branch = field[BRANCH];
    bool detached = !strcmp(branch, "HEAD");
    if (p != end || !*field[OBJECTS] || !*field[COMMON] ||
        !*field[LOCAL] || strlen(field[LOCAL]) >= sizeof s->root ||
        (strcmp(field[SHALLOW], "true") && strcmp(field[SHALLOW], "false")) ||
        !valid_oid(field[COMMIT]) ||
        (!detached && (strncmp(branch, "refs/heads/", 11) || !branch[11] ||
                       strlen(branch) >= sizeof s->branch)) ||
        !(dirfd >= 0 ? own_marker(dirfd, field[DIRECTORY]) :
                       own_root(o, ".", top, field[DIRECTORY])))
        return false;
    strcpy(s->root, top);
    strcpy(s->branch, detached ? "" : branch + 11);
    strcpy(s->head, field[COMMIT]);
    s->staged = s->modified = s->untracked = s->conflicts = -1;
    in->cdup = field[CDUP];
    in->objects = field[OBJECTS];
    in->files = !strcmp(field[FORMAT], "files");
    in->reftable = !strcmp(field[FORMAT], "reftable");
    in->directory = field[LOCAL];
    in->common = field[COMMON];
    in->shallow = !strcmp(field[SHALLOW], "true");
    in->upstream = tracking && !strncmp(field[UPSTREAM], "refs/remotes/", 13) ?
                   field[UPSTREAM] : NULL;
    in->stable = (size_t)(field[COMMIT] - in->text);
    return in->known = true;
}

int inspect_revision(struct session *s, struct output *o, int dirfd, const char *root,
                     struct inspection *in)
{
    memset(s, 0, sizeof *s);
    in->known = false;
    /* Without an upstream, Git refuses the last name. Ask again without it. */
    for (int tracking = dirfd >= 0; tracking >= 0; tracking--) {
        int rc = SCAN_GIT(o, dirfd, ".", "rev-parse", "--is-inside-work-tree",
                          "--show-toplevel", "--absolute-git-dir", "--show-cdup",
                          "--git-path", "objects", "--show-ref-format", "--git-dir",
                          "--git-common-dir", "--is-shallow-repository", "HEAD^{commit}",
                          "--symbolic-full-name", "HEAD", tracking ? "@{upstream}" : NULL);
        /* Git can die on one question and still answer the others. */
        if (rc < 0)
            return git_last_failure() == GIT_TIMEOUT ? -1 : 0;
        if (!rc)
            return parse_inspection(s, o, dirfd, root, tracking, in);
    }
    return 0;
}

/* Finish a snapshot whose root, branch and commit are known. */
static int read_changes(struct session *s, struct output *o, const char *path, int dirfd,
                        struct inspection *in)
{
    if (scan_worktree(s, o, path, dirfd, s->root, in))
        index_conflicts(s, o, dirfd, path);
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

static int observe(struct session *s, struct output *o, int dirfd, const char *root,
                   struct inspection *in)
{
    int known = inspect_revision(s, o, dirfd, root, in);
    if (known < 0)
        return -1;
    /* The separate queries also tell an unreadable commit from other failures. */
    int rc = known ? 0 :
             dirfd >= 0 ? revision_at_fd(s, o, dirfd, root) :
             worktree_root(o, ".", s->root, sizeof s->root) ? -1 :
             read_revision(s, o, ".", -1);
    return rc ? rc : read_changes(s, o, ".", dirfd, in);
}

bool repository_possible(void)
{
    return getenv("GIT_DIR") || search_upwards(".", NULL);
}

/* HEAD, objects and refs, as Git looks for them. Only HEAD is read. */
static bool git_layout(const char *dir)
{
    char path[4096 + sizeof "/.git" + sizeof "/objects"], head[41];
    struct stat st;
    snprintf(path, sizeof path, "%s/objects", dir);
    if (stat(path, &st) || !S_ISDIR(st.st_mode))
        return false;
    snprintf(path, sizeof path, "%s/refs", dir);
    if (stat(path, &st) || !S_ISDIR(st.st_mode))
        return false;
    snprintf(path, sizeof path, "%s/HEAD", dir);
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0)
        return false;
    ssize_t n = !fstat(fd, &st) && S_ISREG(st.st_mode) ? read(fd, head, sizeof head - 1) : -1;
    close(fd);
    if (n < 0)
        return false;
    head[n] = 0;
    return !strncmp(head, "ref: refs/", 10) || strspn(head, "0123456789abcdef") >= 40;
}

bool bare_layout_here(void)
{
    static const char own[] = "/.git";
    char marker[4096 + sizeof own];
    struct stat start, here;
    if (getenv("GIT_DIR"))
        return false;
    char *dir = realpath(".", NULL);
    size_t n = dir ? strlen(dir) : 4096;
    if (n < 4096)
        memcpy(marker, dir, n + 1);
    free(dir);
    if (n >= 4096 || stat(marker, &start))
        return false;
    size_t ceiling = discovery_ceiling(marker);
    bool across = getenv("GIT_DISCOVERY_ACROSS_FILESYSTEM");
    if (n == 1)
        n = 0;
    for (;;) {
        marker[n ? n : 1] = 0;
        if (stat(marker, &here) || (!across && here.st_dev != start.st_dev))
            return false;
        memcpy(marker + n, own, sizeof own);
        if (marker_present(marker))
            return false;
        marker[n ? n : 1] = 0;
        if (git_layout(marker))
            /* Git opens these without being told, so another cause stopped it. */
            return !(n >= 5 && !strcmp(marker + n - 5, own)) &&
                   !strstr(marker, "/.git/modules/") && !strstr(marker, "/.git/worktrees/");
        if (!n)
            return false;
        while (marker[--n] != '/') {}
        if (n < ceiling)
            return false;
    }
}

bool folder_gone(void)
{
    char path[4096];
    return !getcwd(path, sizeof path) && errno == ENOENT;
}

static bool answer(const char **cursor, bool *value)
{
    *value = !strncmp(*cursor, "true\n", 5);
    if (!*value && strncmp(*cursor, "false\n", 6))
        return false;
    *cursor += *value ? 5 : 6;
    return true;
}

enum no_worktree classify_no_worktree(struct output *o)
{
    /* A hook or the user chose the repository or the worktree. */
    if (getenv("GIT_DIR") || getenv("GIT_WORK_TREE"))
        return NO_WORKTREE_EXPECTED;
    bool bare = false, in_git_dir = false;
    const char *cursor = o->data;
    char cwd[4096], *dir = NULL;
    size_t n = 0;
    if (!GIT(o, "rev-parse", "--is-bare-repository", "--is-inside-git-dir",
             "--absolute-git-dir") &&
        o->len && o->len < CAP - sizeof "/index" && o->data[o->len - 1] == '\n' &&
        !memchr(o->data, '\0', o->len)) {
        o->data[o->len - 1] = '\0';
        if (answer(&cursor, &bare) && answer(&cursor, &in_git_dir) && *cursor == '/') {
            dir = o->data + (cursor - o->data);
            n = strlen(dir);
        }
    }
    if (!dir || !getcwd(cwd, sizeof cwd))
        return NO_WORKTREE_UNKNOWN;
    /* With core.worktree set, Git can deny being inside its own directory. */
    if (in_git_dir || (!strncmp(cwd, dir, n) && (!cwd[n] || cwd[n] == '/')))
        return NO_WORKTREE_EXPECTED;
    if (!bare)
        return HIDDEN_BY_WORKTREE;
    /* A bare repository has no index. A clone converted to the .bare layout
     * can keep its old one. */
    if (n >= sizeof "/.bare" - 1 && !strcmp(dir + n - (sizeof "/.bare" - 1), "/.bare"))
        return NO_WORKTREE_EXPECTED;
    memcpy(dir + n, "/index", sizeof "/index");
    if (!access(dir, F_OK))
        return HIDDEN_BY_BARE;
    return errno == ENOENT ? NO_WORKTREE_EXPECTED : BARE_INDEX_UNKNOWN;
}

bool worktree_absent(struct output *o)
{
    /* Bare repositories and Git directories are readable without a worktree,
     * unless a setting hides a checkout there, as doctor tells. A bare one can
     * also be what Git selected above a damaged .git. */
    if (!repository_possible())
        return true;
    if (GIT(o, "rev-parse", "--is-inside-work-tree", "--is-bare-repository",
            "--is-inside-git-dir") ||
        strncmp(o->data, "false\n", 6))
        return false;
    bool no_files = strstr(o->data + 6, "true\n");
    /* A worktree chosen by a variable that leaves this folder out stays unreadable. */
    if (!no_files && (getenv("GIT_DIR") || getenv("GIT_WORK_TREE")))
        return false;
    return !unusable_marker(o, ".") && classify_no_worktree(o) == NO_WORKTREE_EXPECTED;
}

enum git_start probe_git(struct output *o)
{
    if (git_last_failure() == GIT_TIMEOUT)
        return GIT_STARTS;
    int rc = GIT(o, "version");
    /* Negative when the probe did not finish. */
    return rc == 127 || rc == 129 ? GIT_UNSUPPORTED : rc > 0 ? GIT_BROKEN : GIT_STARTS;
}

const char *git_start_problem(struct output *o)
{
    switch (probe_git(o)) {
    case GIT_UNSUPPORTED: return GIT_REQUIRED_SENTENCE;
    case GIT_BROKEN: return "Git cannot start. Run j doctor.";
    case GIT_STARTS: break;
    }
    return NULL;
}

const char *git_unfinished(struct output *o)
{
    switch (git_last_failure()) {
    case GIT_TIMEOUT: return "Git timed out, see JALONNE_GIT_TIMEOUT";
    case GIT_KILLED: return "Git was killed before it finished";
    case GIT_NOT_STARTED:
        return probe_git(o) == GIT_UNSUPPORTED ? NULL :
               "Git could not start, retry or run j doctor";
    default: return NULL;
    }
}

const char *git_problem(const char *otherwise)
{
    switch (git_last_failure()) {
    case GIT_TIMEOUT: return "Git check timed out, see JALONNE_GIT_TIMEOUT";
    case GIT_OUTPUT_LIMIT: return "Git output limit exceeded";
    case GIT_NOT_STARTED: return "Git could not start";
    case GIT_KILLED: return "Git process was killed";
    case GIT_FAILED: return "Git process unavailable";
    case GIT_REFUSED:
    case GIT_COMPLETED: break;
    }
    return otherwise;
}

const char *git_probe_failure(int rc)
{
    return rc == 127 || rc == 129 ? "Git 2.45 or newer required" :
                                    GIT_CANNOT_START;
}

bool repository_refused(struct output *o, int dirfd)
{
    struct stat marker;
    /* Asking a stalled Git again could cost a second time limit. */
    if (git_last_failure() == GIT_TIMEOUT)
        return false;
    if (dirfd < 0)
        return repository_possible() && GIT(o, "rev-parse", "--git-dir") == 128;
    return !fstatat(dirfd, ".git", &marker, 0) &&
           GIT_AT(o, dirfd, "rev-parse", "--git-dir") == 128;
}

/* One listed path is enough, so stop Git there. */
static int first_path(void *context, const char *data, size_t len)
{
    (void)data;
    *(bool *)context = len > 0;
    return len > 0;
}

/* Files that a compiler or archiver wrote, by the end of their name. */
static bool compiled(const char *end)
{
    return !strcmp(end + 2, ".o") || !strcmp(end + 2, ".a") || !strcmp(end + 2, ".d") ||
           !strcmp(end + 1, ".so") || !strcmp(end, ".obj");
}

/* The last four bytes of the current path in an ls-files -z stream. */
struct hidden_scan {
    char end[5];
    bool open; /* The current path has no NUL yet. */
    bool found;
};

/* Stop Git at the first path that is no compiled file. */
static int scan_hidden(void *context, const char *data, size_t len)
{
    struct hidden_scan *scan = context;
    for (size_t i = 0; i < len; i++) {
        scan->open = data[i];
        if (data[i]) {
            memmove(scan->end, scan->end + 1, 3);
            scan->end[3] = data[i];
            continue;
        }
        if (!compiled(scan->end)) {
            scan->found = true;
            return 1;
        }
        memset(scan->end, ' ', 4);
    }
    return 0;
}

enum ignore_match { NOT_MATCHED, IGNORED, REINCLUDED, UNREADABLE_MATCH };

/* Read one check-ignore -v -n line, "SOURCE:LINE:PATTERN", a tab and the queried
 * name. Without a match the first three are empty. Git quotes a tab or newline in
 * SOURCE, and PATTERN is a single line. */
static enum ignore_match ignore_match(char **cursor, const char *name)
{
    char *line = *cursor, *end = strchr(line, '\n');
    if (!end)
        return UNREADABLE_MATCH;
    *end = 0;
    *cursor = end + 1;
    char *tab = strrchr(line, '\t');
    if (!tab || strcmp(tab + 1, name))
        return UNREADABLE_MATCH;
    *tab = 0;
    if (!strcmp(line, "::"))
        return NOT_MATCHED;
    for (const char *p = line; (p = strchr(p, ':')); p++) {
        size_t digits = strspn(p + 1, "0123456789");
        if (digits && p[digits + 1] == ':')
            return p[digits + 2] == '!' ? REINCLUDED : IGNORED;
    }
    return UNREADABLE_MATCH;
}

int directory_ignored(struct output *o, const char *root)
{
    /* Only a rule for everything ignores two unrelated new names. The second one leaves
     * out rules that spare names with a dot, as some projects have for their programs. */
    static char plain[] = "any-name", dotted[] = "new.file";
    /* Match case as the worktree scan does, or both could overlook a file. */
    char *fold = case_setting(-1, root);
    /* check-ignore rejects literal pathspecs. These names have no magic. Reading
     * the index would expand a sparse one and can write tree objects. */
    int rc = GIT(o, "--no-literal-pathspecs", "-c", fold, "check-ignore", "--no-index",
                 "--verbose", "--non-matching", ".", plain, dotted);
    if ((rc && rc != 1) || o->warned || memchr(o->data, 0, o->len))
        return -1;
    char *cursor = o->data;
    enum ignore_match here = ignore_match(&cursor, ".");
    enum ignore_match first = here == UNREADABLE_MATCH ? here : ignore_match(&cursor, plain);
    enum ignore_match second = first == UNREADABLE_MATCH ? first :
                               ignore_match(&cursor, dotted);
    if (second == UNREADABLE_MATCH || *cursor)
        return -1;
    /* The dot then matches the negated pattern that reopens the directory. Git takes
     * the dot at the root for a file, which no pattern for directories matches. */
    bool reopened = here == REINCLUDED && first == IGNORED && second == IGNORED;
    if (here != IGNORED && !reopened)
        return 0;
    /* A wildcard for everything inside a directory also matches the directory
     * itself, even when it holds tracked files or a later negated pattern keeps
     * some files visible. */
    bool visible = false;
    if (git_stream(o, -1, (char *const[]){"-c", fold, KEEP_SPARSE_INDEX, "ls-files",
                   "--sparse", "--cached", "--others", "--exclude-standard", "-z", NULL},
                   first_path, &visible) && !visible)
        return -1;
    if (visible)
        return 0;
    if (o->warned)
        return -1;
    if (!reopened)
        return DIRECTORY_IGNORED;
    /* Git reopens empty directories too, and those that only a build filled. */
    struct hidden_scan hidden = {.end = "    "};
    if (git_stream(o, -1, (char *const[]){"-c", fold, KEEP_SPARSE_INDEX, "ls-files",
                   "--sparse", "--others", "--ignored", "--exclude-standard", "-z", NULL},
                   scan_hidden, &hidden) && !hidden.found)
        return -1;
    return hidden.found ? DIRECTORY_REOPENED : hidden.open || o->warned ? -1 : 0;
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

/* Use the pinned directory when dirfd is valid, or path otherwise. */
#define UPSTREAM_GIT(out, dirfd, path, ...) \
    ((dirfd) >= 0 ? GIT_AT((out), (dirfd), __VA_ARGS__) : \
                    GIT((out), "-C", (char *)(path), __VA_ARGS__))

/* Exactly two complete lines holding the same full object ID. */
static bool same_commits(struct output *o)
{
    size_t n = o->len / 2;
    if (!n || o->len != 2 * n || o->data[n - 1] != '\n' ||
        memcmp(o->data, o->data + n, n))
        return false;
    o->data[n - 1] = 0;
    return strlen(o->data) == n - 1 && valid_oid(o->data);
}

static int upstream_counts(struct output *o, int dirfd, const char *path,
                           unsigned *ahead, unsigned *behind)
{
    if (UPSTREAM_GIT(o, dirfd, path, "rev-parse", "--is-shallow-repository",
                     "--symbolic-full-name", "@{upstream}"))
        return -1;
    if (!strncmp(o->data, "true\nrefs/remotes/", 18)) {
        /* Cut history cannot support counts, but equal tips need no history. */
        if (UPSTREAM_GIT(o, dirfd, path, "rev-parse", "HEAD^{commit}",
                         "@{upstream}^{commit}") || !same_commits(o))
            return UPSTREAM_NOT_COMPARED;
        *ahead = *behind = 0;
        return 0;
    }
    if (strncmp(o->data, "false\nrefs/remotes/", 19))
        return -1;
    return UPSTREAM_GIT(o, dirfd, path, "rev-list", "--left-right", "--count",
                        "HEAD...@{upstream}", "--") ||
           !parse_counts(o, ahead, behind) ? UPSTREAM_NOT_COMPARED : 0;
}

int inspected_counts(const struct inspection *in, struct output *o, int dirfd,
                     unsigned *ahead, unsigned *behind)
{
    char target[sizeof "HEAD..." + 4096];
    if (!in->known || !in->upstream)
        return cached_counts_at_fd(o, dirfd, ahead, behind);
    /* Name the ref that was checked, as the configured upstream could change. The
     * rules are those of upstream_counts. */
    int n = snprintf(target, sizeof target, in->shallow ? "%s^{commit}" : "HEAD...%s",
                     in->upstream);
    if (n < 0 || (size_t)n >= sizeof target)
        return -1;
    if (in->shallow) {
        *ahead = *behind = 0;
        return GIT_AT(o, dirfd, "rev-parse", "HEAD^{commit}", target) || !same_commits(o) ?
               -1 : 0;
    }
    return GIT_AT(o, dirfd, "rev-list", "--left-right", "--count", target, "--") ||
           !parse_counts(o, ahead, behind) ? -1 : 0;
}

int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind)
{
    return upstream_counts(o, -1, path, ahead, behind);
}

int cached_counts_at_fd(struct output *o, int dirfd, unsigned *ahead, unsigned *behind)
{
    return dirfd < 0 ? -1 : upstream_counts(o, dirfd, NULL, ahead, behind);
}

/* The address in one line of git remote -v, or 0. A path can contain the markers
 * itself, and a partial clone filter can follow the fetch marker. */
static size_t listed_url(const char *line, size_t n, bool *push)
{
    static const char fetch[] = " (fetch)", pushed[] = " (push)";
    *push = n >= sizeof pushed &&
            !memcmp(line + n - (sizeof pushed - 1), pushed, sizeof pushed - 1);
    if (*push)
        return n - (sizeof pushed - 1);
    for (size_t i = n; i >= sizeof fetch; i--)
        if (!memcmp(line + i - (sizeof fetch - 1), fetch, sizeof fetch - 1))
            return i - (sizeof fetch - 1);
    return 0;
}

void remotes_unfinished(struct remotes *b)
{
    if (!b->cause)
        b->cause = git_problem(NULL);
}

/* A path for any Git that can have written the cached refs. Git for Windows may have
 * done so in a clone that is opened from WSL. */
static bool folder_url(const char *url)
{
    return local_url(url) || drive_path(url);
}

/* The answer of remote_place. served is that of served_remote. */
static int remote_is_local(struct remotes *b, int dirfd, const char *root,
                           const char *remote, bool *served)
{
    *served = false;
    char url[4096], tried[4096] = "";
    int result = -1;
    size_t length = strlen(remote);
    const char *next;
    for (const char *p = b->list->data; length && *p; p = next) {
        size_t n = strcspn(p, "\n");
        next = p + n + (p[n] == '\n');
        if (n <= length || strncmp(p, remote, length) || p[length] != '\t')
            continue;
        p += length + 1;
        bool push;
        n = listed_url(p, n - length - 1, &push);
        if (!n)
            continue;
        bool whole = n < sizeof url;
        snprintf(url, sizeof url, "%.*s", (int)(whole ? n : sizeof url - 1), p);
        bool local = local_url(url), folder = folder_url(url);
        if (!push && result == -1) {
            result = folder;
            *served = !local;
        } else if (push && !result && folder)
            result = 1; /* A push there moves the cached refs too. */
        /* Most push addresses repeat the fetch address. */
        if (!local || !whole || !strcmp(url, tried))
            continue;
        strcpy(tried, url);
        int same = inspected_remote(b->scratch, dirfd, root, url);
        if (same > 0)
            return 2;
        if (same < 0) {
            remotes_unfinished(b);
            result = -2;
        }
    }
    return result;
}

int several_push_addresses(const struct remotes *b, const char *remote)
{
    if (!b->listed || b->unlisted)
        return -1;
    const char *first = NULL, *next;
    size_t length = strlen(remote), size = 0;
    for (const char *p = b->list->data; length && *p; p = next) {
        size_t n = strcspn(p, "\n");
        next = p + n + (p[n] == '\n');
        if (n <= length || strncmp(p, remote, length) || p[length] != '\t')
            continue;
        p += length + 1;
        bool push;
        n = listed_url(p, n - length - 1, &push);
        if (!push)
            continue;
        if (first && (n != size || memcmp(first, p, n)))
            return 1;
        first = p;
        size = n;
    }
    return 0;
}

int combined_place(int a, int b)
{
    if (a > 1 || b > 1)
        return 2;
    return ((a < 0 || b < 0) == (a < b)) ? a : b;
}

/* Whether git remote -v lists a path or file:// URL for any remote but this one. A
 * missing or unreadable address may be one, wherever it is listed. */
static bool other_path_remote(const struct output *list, const char *remote)
{
    char url[4096];
    size_t length = strlen(remote);
    const char *next;
    for (const char *p = list->data; *p; p = next) {
        size_t n = strcspn(p, "\n");
        next = p + n + (p[n] == '\n');
        const char *tab = memchr(p, '\t', n);
        if (!tab || ((size_t)(tab - p) == length && !memcmp(p, remote, length)))
            continue;
        bool push;
        size_t size = listed_url(tab + 1, n - (size_t)(tab - p) - 1, &push);
        /* Only this address counts, never the lines after it. */
        snprintf(url, sizeof url, "%.*s", (int)(size < sizeof url ? size : sizeof url - 1),
                 tab + 1);
        if (!size || folder_url(url))
            return true;
    }
    return false;
}

/* This resolves url.*.insteadOf. The addresses are never printed. Unlike remote
 * get-url, it accepts remotes from any configuration file and does not repeat the
 * name of a remote without a URL. */
static bool read_remotes(struct remotes *b, int dirfd, const char *path)
{
    if (!b->listed) {
        b->listed = true;
        b->list = malloc(sizeof *b->list);
        b->scratch = malloc(sizeof *b->scratch);
        b->unlisted = !b->list || !b->scratch ||
                      UPSTREAM_GIT(b->list, dirfd, path, "remote", "-v") ||
                      !ends_with(b->list, '\n') ||
                      memchr(b->list->data, 0, b->list->len);
        if (b->unlisted)
            remotes_unfinished(b);
    }
    return !b->unlisted;
}

int remote_place(struct remotes *b, int dirfd, const char *path, const char *root,
                 const char *remote)
{
    /* The remote named "." is the inspected repository itself. */
    if (!strcmp(remote, "."))
        return 2;
    if (!read_remotes(b, dirfd, path))
        return -2;
    for (size_t i = 0; i < b->count; i++)
        if (!strcmp(b->items[i].name, remote))
            return b->items[i].place;
    struct remote_item *items = realloc(b->items, (b->count + 1) * sizeof *items);
    if (items)
        b->items = items;
    char *name = items ? strdup(remote) : NULL;
    if (!name)
        return -2;
    bool served;
    int place = remote_is_local(b, dirfd, root, remote, &served);
    items[b->count++] = (struct remote_item){name, place, served};
    return place;
}

bool served_remote(const struct remotes *b, const char *remote)
{
    for (size_t i = 0; i < b->count; i++)
        if (!strcmp(b->items[i].name, remote))
            return b->items[i].place == 1 && b->items[i].served;
    return false;
}

bool remote_refspecs(struct remotes *b, int dirfd, const char *path)
{
    if (b->specs_read)
        return b->specs_known;
    b->specs_read = true;
    b->config = malloc(sizeof *b->config);
    int rc = !b->config ? -1 : UPSTREAM_GIT(b->config, dirfd, path, "config", "-z",
                                            "--get-regexp", "^remote\\..*\\.mirror$|"
                                                            "^remote\\..*\\.fetch$");
    if (rc) {
        remotes_unfinished(b);
        return b->specs_known = rc == 1; /* Git exits 1 when there is none. */
    }
    /* Git exits 1 when nothing matches, so an empty reply is no answer either. */
    if (!b->config->len || !ends_with(b->config, 0))
        return false;
    size_t entries = 1;
    for (size_t i = 0; i < b->config->len; i++)
        entries += !b->config->data[i];
    b->specs = malloc(entries * sizeof *b->specs);
    b->rules = malloc(entries * sizeof *b->rules);
    if (!b->specs || !b->rules)
        return false;
    for (size_t at = 0; at < b->config->len;) {
        char *entry = b->config->data + at;
        at += strlen(entry) + 1;
        if (strncmp(entry, "remote.", 7))
            return false;
        char *value = strchr(entry, '\n'), *name = entry + 7;
        if (value)
            *value++ = 0;
        char *key = strrchr(name, '.'), *colon = value ? strchr(value, ':') : NULL;
        if (!key)
            return false;
        *key++ = 0;
        if (!strcmp(key, "mirror"))
            b->rules[b->rule_count++] = (struct remote_rule){name, value, RULE_MIRROR};
        else if (value && *value == '^')
            b->rules[b->rule_count++] = (struct remote_rule){name, value + 1, RULE_EXCLUDE};
        else if (colon)
            b->specs[b->spec_count++] = (struct refspec){name, value, colon + 1};
        else if (value)
            b->rules[b->rule_count++] =
                (struct remote_rule){name, value + (*value == '+'), RULE_UNSTORED};
    }
    return b->specs_known = true;
}

bool push_mirrors(const struct remotes *b, const char *remote)
{
    static const char *const off[] = {"false", "no", "off"};
    const struct remote_rule *last = NULL;
    for (size_t i = 0; i < b->rule_count; i++)
        if (b->rules[i].kind == RULE_MIRROR && !strcmp(b->rules[i].name, remote))
            last = &b->rules[i];
    /* As in Git, a key alone means true, and an empty value or zero means false. */
    if (!last || (last->value && last->value[strspn(last->value, "0")] == 0))
        return false;
    for (size_t i = 0; last->value && i < sizeof off / sizeof *off; i++)
        if (!strcasecmp(last->value, off[i]))
            return false;
    return true;
}

int fetch_writes_branches(struct remotes *b, int dirfd, const char *path)
{
    static const char heads[] = "refs/heads/";
    if (!remote_refspecs(b, dirfd, path))
        return -1;
    for (size_t i = 0; i < b->spec_count; i++) {
        const char *ref = b->specs[i].ref;
        size_t n = strcspn(ref, "*");
        /* Git puts other short names, such as main, below refs/heads. */
        if (!strncmp(ref, "refs/", 5) ?
                !strncmp(ref, heads, n < sizeof heads - 1 ? n : sizeof heads - 1) :
                *ref && strncmp(ref, "tags/", 5) && strncmp(ref, "remotes/", 8))
            return 1;
    }
    return 0;
}

/* Whether a refspec source of this size, possibly a pattern, covers a full ref name. */
static bool source_covers(const char *source, size_t size, const char *ref)
{
    const char *star = memchr(source, '*', size);
    size_t n = strlen(ref), before = star ? (size_t)(star - source) : size;
    size_t after = star ? size - before - 1 : 0;
    return star ? n >= before + after && !memcmp(ref, source, before) &&
                  !memcmp(ref + n - after, star + 1, after) :
                  n == size && !memcmp(ref, source, size);
}

/* Git completes a short name such as main or heads/main. */
static bool short_source(const char *source, size_t size, const char *ref)
{
    return !strncmp(ref, "refs/heads/", 11) && (source_covers(source, size, ref + 5) ||
                                                source_covers(source, size, ref + 11));
}

/* Whether a refspec that covers this ref gives it a cached copy below refs/remotes. */
static bool stores_copy(const struct refspec *spec, const char *source, const char *ref)
{
    static const char below[] = "refs/remotes/";
    const char *from = strchr(source, '*'), *to = strchr(spec->ref, '*');
    if (!to || !from || from >= spec->ref)
        return !strncmp(spec->ref, below, 13) || !strncmp(spec->ref, below + 5, 8);
    char target[sizeof below];
    int matched = (int)(strlen(ref) - (size_t)(spec->ref - 1 - source) + 1);
    int n = snprintf(target, sizeof target, "%.*s%.*s%s", (int)(to - spec->ref), spec->ref,
                     matched, ref + (from - source), to + 1);
    return n >= 13 && !strncmp(target, below, 13);
}

enum fetch_gap fetch_gap(const struct remotes *b, const char *remote, const char *ref)
{
    enum fetch_gap gap = GAP_REMOTE;
    bool excluded = false, unstored = false, short_match = false, copy = false;
    bool negative = false;
    for (size_t i = 0; i < b->rule_count; i++) {
        const struct remote_rule *rule = &b->rules[i];
        if (rule->kind == RULE_MIRROR || strcmp(rule->name, remote))
            continue;
        size_t size = strlen(rule->value);
        bool covers = source_covers(rule->value, size, ref);
        /* Git does not complete a short exclusion, so that excludes nothing. */
        if (rule->kind == RULE_EXCLUDE) {
            excluded |= covers;
            negative = true;
            continue;
        }
        unstored |= covers || short_source(rule->value, size, ref);
        gap = GAP_BRANCH;
    }
    for (size_t i = 0; i < b->spec_count; i++) {
        const struct refspec *spec = &b->specs[i];
        if (strcmp(spec->name, remote))
            continue;
        gap = GAP_BRANCH;
        const char *source = spec->source + (*spec->source == '+');
        size_t size = (size_t)(spec->ref - 1 - source);
        /* The first full name that matches decides, as for the upstream in Git. */
        bool full = source_covers(source, size, ref);
        if (full || (!short_match && short_source(source, size, ref))) {
            short_match = true;
            copy = stores_copy(spec, source, ref);
        }
        if (full)
            break;
    }
    /* The advice for these two replaces every value, such as an exclusion alone. */
    if (short_match ? !copy : unstored || (negative && gap == GAP_REMOTE))
        return push_mirrors(b, remote) ? GAP_MIRROR : GAP_OUTSIDE;
    return excluded ? GAP_EXCLUDED : copy ? GAP_NONE : gap;
}

static bool any_exclusion(const struct remotes *b)
{
    size_t i = 0;
    while (i < b->rule_count && b->rules[i].kind != RULE_EXCLUDE)
        i++;
    return i < b->rule_count;
}

/* Whether every listed remote fetches all branches to refs/remotes. */
static bool all_fetched(const struct remotes *b)
{
    if (!b->listed || b->unlisted || any_exclusion(b))
        return false;
    const char *next;
    for (const char *p = b->list->data; *p; p = next) {
        size_t n = strcspn(p, "\n"), length = strcspn(p, "\t\n"), i = 0;
        next = p + n + (p[n] == '\n');
        for (; i < b->spec_count; i++) {
            const struct refspec *spec = &b->specs[i];
            const char *source = spec->source + (*spec->source == '+');
            if (strlen(spec->name) != length || memcmp(spec->name, p, length))
                continue;
            if (strncmp(source, "refs/heads/*:refs/remotes/", 26))
                return false; /* Only the first one is judged here. */
            break;
        }
        if (i == b->spec_count)
            return false;
    }
    return true;
}

/* One value of branch.NAME.remote, branch.NAME.merge or remote.NAME.url. The name
 * keeps its section, and names point into one reply, which keeps the file order. */
struct branch_setting {
    const char *name, *value;
    bool merge;
};

static int setting_order(const void *left, const void *right)
{
    const struct branch_setting *a = left, *b = right;
    int order = strcmp(a->name, b->name);
    return order ? order : (a->name > b->name) - (a->name < b->name);
}

static bool read_tracked(struct remotes *b, int dirfd, const char *path)
{
    if (b->tracked_read)
        return b->tracked_known;
    b->tracked_read = true;
    b->settings = malloc(sizeof *b->settings);
    int rc = !b->settings ? -1 :
             UPSTREAM_GIT(b->settings, dirfd, path, "config", "-z", "--get-regexp",
                          "^(branch\\..*\\.(remote|merge)|remote\\..*\\.url)$");
    if (rc) {
        remotes_unfinished(b);
        return b->tracked_known = rc == 1; /* Git exits 1 when there is none. */
    }
    if (!b->settings->len || !ends_with(b->settings, 0))
        return false;
    size_t entries = 1;
    for (size_t i = 0; i < b->settings->len; i++)
        entries += !b->settings->data[i];
    b->tracked = malloc(entries * sizeof *b->tracked);
    if (!b->tracked)
        return false;
    for (size_t at = 0; at < b->settings->len;) {
        char *name = b->settings->data + at, *value = strchr(name, '\n');
        at += strlen(name) + 1;
        if (!value)
            continue;
        *value++ = 0;
        char *key = strrchr(name, '.');
        *key++ = 0;
        b->tracked[b->tracked_count++] =
            (struct branch_setting){name, value, !strcmp(key, "merge")};
    }
    qsort(b->tracked, b->tracked_count, sizeof *b->tracked, setting_order);
    return b->tracked_known = true;
}

/* The first setting of a branch or remote, or the end of the list. */
static size_t find_setting(const struct remotes *b, const char *section, const char *name)
{
    size_t low = 0, high = b->tracked_count, length = strlen(section);
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        const char *found = b->tracked[middle].name;
        int order = strncmp(found, section, length);
        if (!order)
            order = strcmp(found + length, name);
        if (order < 0)
            low = middle + 1;
        else
            high = middle;
    }
    return low < b->tracked_count && !strncmp(b->tracked[low].name, section, length) &&
           !strcmp(b->tracked[low].name + length, name) ? low : b->tracked_count;
}

/* The remote of a branch without a configured one: the only remote, else origin. */
static const char *default_remote(const struct remotes *b)
{
    static const char section[] = "remote.";
    const char *only = NULL;
    for (size_t i = 0; i < b->tracked_count; i++) {
        const char *name = b->tracked[i].name;
        if (strncmp(name, section, sizeof section - 1))
            continue;
        if (only && strcmp(only, name))
            return "origin";
        only = name;
    }
    return only ? only + sizeof section - 1 : "origin";
}

enum fetch_gap upstream_gap(struct remotes *b, int dirfd, const char *path,
                            const char *branch)
{
    if (!remote_refspecs(b, dirfd, path))
        return GAP_UNREAD;
    if (all_fetched(b))
        return GAP_NONE;
    if (!read_tracked(b, dirfd, path))
        return GAP_UNREAD;
    const char *remote = NULL, *merge = NULL;
    bool several = false;
    size_t first = find_setting(b, "branch.", branch);
    for (size_t i = first; i < b->tracked_count &&
                           !strcmp(b->tracked[i].name, b->tracked[first].name); i++) {
        if (!b->tracked[i].merge)
            remote = b->tracked[i].value; /* The last one counts. */
        else if (merge)
            several = true;
        else
            merge = b->tracked[i].value; /* Git compares with the first one. */
    }
    bool configured = remote && merge;
    char ref[sizeof ((struct session *)0)->branch + 11];
    int n = snprintf(ref, sizeof ref, "refs/heads/%s", branch);
    if (n < 0 || (size_t)n >= sizeof ref)
        return GAP_NONE;
    if (!remote)
        remote = default_remote(b);
    if (!merge)
        merge = ref;
    /* An upstream can also be an address, which has no fetch settings. */
    if (strncmp(merge, "refs/heads/", 11) ||
        find_setting(b, "remote.", remote) == b->tracked_count)
        return GAP_NONE;
    enum fetch_gap gap = fetch_gap(b, remote, merge);
    return (several && gap != GAP_EXCLUDED) || (!configured && gap < GAP_OUTSIDE) ?
               GAP_NONE : gap;
}

/* A ref name or a pattern, cut at its star. */
struct pattern {
    const char *head, *tail;
    size_t before, after;
    bool star;
};

enum { PATTERN_LIMIT = 1024 };

/* False for what Git refuses in a refspec, or if --exclude would read it otherwise. */
static bool read_pattern(struct pattern *p, const char *text, size_t size)
{
    const char *star = memchr(text, '*', size);
    p->head = text;
    p->star = star;
    p->before = star ? (size_t)(star - text) : size;
    p->tail = text + p->before + p->star;
    p->after = size - p->before - p->star;
    return size && size <= PATTERN_LIMIT && !memchr(p->tail, '*', p->after) &&
           strcspn(text, "?[\\") >= size;
}

struct frozen {
    bool (*add)(void *context, const char *ref);
    void *context;
    bool any;
};

/* Give the ref that this target makes of the text that the star stands for. */
static bool freeze(struct frozen *f, const struct pattern *to, const char *text, size_t size)
{
    static const char below[] = "refs/remotes/";
    char ref[2 * PATTERN_LIMIT + sizeof "refs/"];
    /* Git completes the short form, but only without a pattern. */
    bool complete = to->star || (to->before > 5 && !strncmp(to->head, "refs/", 5));
    snprintf(ref, sizeof ref, "%s%.*s%.*s%.*s", complete ? "" : "refs/", (int)to->before,
             to->head, (int)size, text, (int)to->after, to->tail);
    size_t fixed = strcspn(ref, "*");
    if (strncmp(ref, below, fixed < sizeof below - 1 ? fixed : sizeof below - 1))
        return true;
    f->any = true;
    return f->add(f->context, ref);
}

/* Whether the exclusion can cover the ref that a source without a star names. Git
 * completes a short one, other than HEAD, from what the server has, so any completion
 * counts. */
static bool names_excluded(const char *rule, const struct pattern *from)
{
    static const char *const forms[][2] = {
        {"", ""}, {"refs/", ""}, {"refs/tags/", ""}, {"refs/heads/", ""},
        {"refs/remotes/", ""}, {"refs/remotes/", "/HEAD"},
    };
    char ref[PATTERN_LIMIT + sizeof "refs/remotes//HEAD"];
    bool full = (from->before > 5 && !strncmp(from->head, "refs/", 5)) ||
                (from->before == 4 && !strncmp(from->head, "HEAD", 4));
    size_t count = full ? 1 : sizeof forms / sizeof *forms;
    for (size_t i = 0; i < count; i++) {
        snprintf(ref, sizeof ref, "%s%.*s%s", forms[i][0], (int)from->before, from->head,
                 forms[i][1]);
        if (source_covers(rule, strlen(rule), ref))
            return true;
    }
    return false;
}

/* Give the refs that this refspec writes from the sources that rule excludes. */
static bool freeze_targets(struct frozen *f, const char *rule, const struct refspec *spec)
{
    const char *source = spec->source + (*spec->source == '+');
    size_t size = (size_t)(spec->ref - 1 - source);
    if (!size || (size == 1 && *source == '@')) { /* Both mean HEAD. */
        source = "HEAD";
        size = 4;
    }
    if (!strcmp(rule, "@"))
        rule = "HEAD";
    struct pattern out, from, to;
    if (!read_pattern(&out, rule, strlen(rule)) || !read_pattern(&from, source, size) ||
        !read_pattern(&to, spec->ref, strlen(spec->ref)) || from.star != to.star)
        return false;
    if (!from.star)
        return !names_excluded(rule, &from) || freeze(f, &to, "", 0);
    if (!out.star)
        return !source_covers(source, size, rule) ||
               freeze(f, &to, rule + from.before, out.before - from.before - from.after);
    /* Both are patterns. The shorter start and the shorter end must fit the other. */
    size_t start = out.before < from.before ? out.before : from.before;
    size_t end = out.after < from.after ? out.after : from.after;
    if (memcmp(out.head, from.head, start) ||
        memcmp(out.tail + out.after - end, from.tail + from.after - end, end))
        return true;
    /* What the exclusion still asks of the text that the star of the source stands for. */
    const char *first = out.head + start, *last = out.tail;
    size_t head = out.before - start, tail = out.after - end;
    char text[PATTERN_LIMIT + 2], ref[2 * PATTERN_LIMIT + 1];
    int n = snprintf(text, sizeof text, "%.*s*%.*s", (int)head, first, (int)tail, last);
    if (!freeze(f, &to, text, (size_t)n))
        return false;
    /* A shorter text can fit too, as the fixed parts of the source complete it: with
     * refs/heads/ before the star, wip fits the exclusion of refs/, a star and /wip. */
    for (size_t length = 0; length < head + tail; length++) {
        for (size_t i = 0; i < length; i++)
            text[i] = i < head ? first[i] : last[tail - (length - i)];
        snprintf(ref, sizeof ref, "%.*s%.*s%.*s", (int)from.before, from.head, (int)length,
                 text, (int)from.after, from.tail);
        if (source_covers(rule, strlen(rule), ref) && !freeze(f, &to, text, length))
            return false;
    }
    return true;
}

bool frozen_refs(const struct remotes *b, bool (*add)(void *context, const char *ref),
                 void *context)
{
    struct frozen f = {add, context, false};
    for (size_t i = 0; i < b->rule_count; i++)
        for (size_t k = 0; b->rules[i].kind == RULE_EXCLUDE && k < b->spec_count; k++) {
            const struct refspec *spec = &b->specs[k];
            /* A mirror that copies each ref onto itself writes no cached ref. */
            if (!strcmp(spec->name, b->rules[i].name) &&
                (refspec_caches(spec->source, spec->ref) ||
                 !strncmp(spec->ref, "refs/remotes/", 13)) &&
                !freeze_targets(&f, b->rules[i].value, spec))
                return false;
        }
    return !f.any || add(context, "refs/remotes/*/HEAD");
}

/* Stop at the pattern that covers the ref. */
static bool leaves_out(void *context, const char *ref)
{
    return !source_covers(ref, strlen(ref), context);
}

bool cached_ref_frozen(const struct remotes *b, const char *ref)
{
    return !frozen_refs(b, leaves_out, (void *)ref);
}

enum fetch_gap upstream_exclusion(struct remotes *b, int dirfd, const char *path,
                                  const char *branch, const char *cached)
{
    if (!remote_refspecs(b, dirfd, path))
        return GAP_UNREAD;
    if (!any_exclusion(b))
        return GAP_NONE;
    enum fetch_gap gap = upstream_gap(b, dirfd, path, branch);
    return gap == GAP_EXCLUDED || gap == GAP_UNREAD ? gap :
           !strncmp(cached, "refs/remotes/", 13) && cached_ref_frozen(b, cached) ?
               GAP_EXCLUDED : GAP_NONE;
}

enum fetch_gap current_exclusion(struct output *o)
{
    char ref[sizeof ((struct session *)0)->branch + 11], upstream[8192];
    int rc = GIT(o, "symbolic-ref", "--quiet", "HEAD");
    if (rc)
        return rc == 1 ? GAP_NONE : GAP_UNREAD;
    if (read_line(o, ref, sizeof ref) || strncmp(ref, "refs/heads/", 11) ||
        GIT(o, "for-each-ref", "--format=%(upstream)", ref) || o->warned)
        return GAP_UNREAD;
    /* An empty line means no upstream. Without a line, the branch has no commit yet,
     * and its settings alone tell whether a refspec excludes it. */
    if (!o->len || (o->len == 1 && *o->data == '\n'))
        *upstream = 0;
    else if (read_line(o, upstream, sizeof upstream))
        return GAP_UNREAD;
    struct remotes remotes = {0};
    enum fetch_gap gap = upstream_exclusion(&remotes, -1, ".", ref + 11, upstream);
    remotes_free(&remotes);
    return gap;
}

#define FETCH_ALL "git config --replace-all remote.REMOTE.fetch " \
                  "'+refs/heads/*:refs/remotes/REMOTE/*', then git fetch REMOTE"

const char *fetch_gap_hint(enum fetch_gap gap)
{
    return gap == GAP_BRANCH ?
               "Once the branch is pushed, run git remote set-branches --add REMOTE BRANCH, "
               "then git fetch REMOTE. BRANCH is the name on the server" :
           gap == GAP_REMOTE ?
               "Once the branch is pushed, run git config remote.REMOTE.fetch "
               "'+refs/heads/*:refs/remotes/REMOTE/*', then git fetch REMOTE" :
           gap == GAP_EXCLUDED ?
               "A fetch setting that starts with ^ excludes the branch. Find its VALUE with "
               "git config --get-all remote.REMOTE.fetch, run git config --unset-all "
               "--fixed-value remote.REMOTE.fetch 'VALUE', then git fetch --prune REMOTE" :
           gap == GAP_OUTSIDE ? "Run " FETCH_ALL :
           gap == GAP_MIRROR ?
               "Run git config remote.REMOTE.mirror false, then " FETCH_ALL :
           gap == GAP_IMPORTED ?
               "Run j receipt to compare with the server. A remote helper can also use "
               "fast-import" :
           gap == GAP_REWRITTEN ?
               "Run j receipt to see what the server has. Do not pull or merge the old commits: "
               "that can bring removed files back. Agree with your team, then push on purpose. "
               "Once receipt says synchronized, run git update-ref -d "
               "refs/remotes/REMOTE/BRANCH, then git fetch REMOTE" : NULL;
}

void remotes_free(struct remotes *b)
{
    free(b->tracked);
    free(b->settings);
    for (size_t i = 0; i < b->count; i++)
        free(b->items[i].name);
    free(b->items);
    free(b->specs);
    free(b->rules);
    free(b->list);
    free(b->scratch);
    free(b->config);
}

bool refspec_caches(const char *spec, const char *ref)
{
    const char *star = strchr(ref, '*');
    spec += *spec == '+';
    size_t n = (size_t)(ref - spec) - 1;
    if (strlen(ref) == n && !memcmp(spec, ref, n))
        return false;
    /* Git completes the short form, but only without a pattern. */
    return !strncmp(ref, "refs/remotes/", 13) ||
           (star ? !strncmp(ref, "refs/remotes/", (size_t)(star - ref)) :
                   !strncmp(ref, "remotes/", 8));
}

/* Whether a refspec target, possibly a pattern, covers this full ref name. */
static bool refspec_covers(const char *target, const char *ref)
{
    if (strncmp(target, "refs/", 5))
        ref += 5;
    const char *star = strchr(target, '*');
    if (!star)
        return !strcmp(target, ref);
    size_t n = strlen(ref), before = (size_t)(star - target), after = strlen(star + 1);
    return n >= before + after && !strncmp(ref, target, before) &&
           !strcmp(ref + n - after, star + 1);
}

/* Git also keeps the symbolic HEAD of a remote below its name. */
bool writes_ref(const struct refspec *spec, const char *ref)
{
    size_t n = strlen(spec->name);
    return refspec_caches(spec->source, spec->ref) &&
           (refspec_covers(spec->ref, ref) ||
            (!strncmp(ref, "refs/remotes/", 13) && !strncmp(ref + 13, spec->name, n) &&
             !strcmp(ref + 13 + n, "/HEAD")));
}

int cached_ref_place(struct remotes *b, int dirfd, const char *path, const char *root,
                     const char *remote, const char *ref)
{
    int place = remote_place(b, dirfd, path, root, remote);
    /* Look only when another remote is a path, so most projects need no more Git. */
    if (place > 1 || b->unlisted || !other_path_remote(b->list, remote))
        return place;
    if (!remote_refspecs(b, dirfd, path))
        return combined_place(place, -2);
    /* Read past a remote that cannot be judged: a later one can be this repository. */
    for (size_t i = 0; place < 2 && i < b->spec_count; i++)
        if (strcmp(b->specs[i].name, remote) && writes_ref(&b->specs[i], ref))
            place = combined_place(place, remote_place(b, dirfd, path, root,
                                                       b->specs[i].name));
    return place;
}

bool served_ref(const struct remotes *b, const char *remote, const char *ref)
{
    bool served = true;
    for (size_t i = 0; served && i < b->count; i++) {
        const struct remote_item *item = &b->items[i];
        if (item->place != 1 || item->served)
            continue;
        served = strcmp(item->name, remote);
        for (size_t k = 0; served && k < b->spec_count; k++)
            served = strcmp(b->specs[k].name, item->name) || !writes_ref(&b->specs[k], ref);
    }
    return served;
}

int upstream_is_local(struct output *o, int dirfd, const char *path, const char *root,
                      const char *branch, const struct inspection *in, int *several,
                      enum fetch_gap *gap)
{
    *several = -1;
    *gap = GAP_NONE; /* A missing address already makes the upstream unknown. */
    char ref[sizeof ((struct session *)0)->branch + 11], remote[8192];
    int n = snprintf(ref, sizeof ref, "refs/heads/%s", branch);
    if (n < 0 || (size_t)n >= sizeof ref ||
        UPSTREAM_GIT(o, dirfd, path, "for-each-ref",
                     "--format=%(upstream:remotename)%09%(upstream)" REWRITES_MARK, ref, REWRITES_BELOW))
        return -1;
    bool original = rewrites_cut(o);
    if (read_line(o, remote, sizeof remote))
        return -1;
    char *upstream = strrchr(remote, '\t');
    if (!upstream)
        return -1;
    *upstream++ = 0;
    struct remotes remotes = {0};
    int local = strncmp(upstream, "refs/remotes/", 13) ?
                remote_place(&remotes, dirfd, path, root, remote) :
                cached_ref_place(&remotes, dirfd, path, root, remote, upstream);
    *several = several_push_addresses(&remotes, remote);
    if (local > -2) /* Do not ask a stalled Git again. */
        *gap = upstream_exclusion(&remotes, dirfd, path, branch, upstream);
    if (local > -2 && *gap == GAP_NONE)
        *gap = cached_ref_rewritten(in, original, dirfd, path, upstream);
    remotes_free(&remotes);
    return local;
}

/* IDs recorded for some paths. Repeated ones are dropped when there is no room left and
 * at the end. More than DISTINCT_LIMIT different ones are too many. */
enum { RECORDED_LIMIT = 8192, DISTINCT_LIMIT = 6144 };
struct recorded_ids {
    char *const *paths;
    size_t count, used;
    bool full; /* There were more. */
    struct recorded_id {
        size_t path;
        char id[65];
    } items[RECORDED_LIMIT];
};

/* Paths of index links, plus the record being read. Other entries need no
 * memory, so only the number of links limits the size of the index. */
struct link_scan {
    bool collapsed, unmerged; /* A sparse directory, a conflicted .gitmodules. */
    bool raw, header, wanted; /* Raw diff records instead of an index listing. */
    bool counting;            /* Only count the changed links of a raw diff. */
    int changed;
    struct recorded_ids *ids; /* Collect the new links of raw commit diffs here. */
    size_t commits;           /* How many of those diffs Git announced. */
    char id[65];
    char modules[65];         /* Object ID of the recorded .gitmodules. */
    size_t width, length, used;
    struct path_list *names;  /* Collect every path of an index listing here, or NULL. */
    char record[sizeof ((struct session *)0)->root + 80];
    char links[CAP];
};

static void reset_links(struct link_scan *links)
{
    memset(links, 0, offsetof(struct link_scan, record));
}

/* Call it after reset_links. */
static void keep_names(struct link_scan *links, struct path_list *names)
{
    links->names = names;
}

/* False inside a record, or if a collapsed directory can hold more links. */
static bool links_complete(const struct link_scan *links)
{
    return !links->length && !links->collapsed;
}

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
    /* The listing also serves other checks, so go on without the names. */
    if (scan->names && !scan->names->full &&
        add_paths(scan->names, path, strlen(path) + 1))
        scan->names->full = true;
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

static int recorded_order(const void *left, const void *right)
{
    const struct recorded_id *a = left, *b = right;
    int order = (a->path > b->path) - (a->path < b->path);
    return order ? order : strcmp(a->id, b->id);
}

static void distinct_ids(struct recorded_ids *ids)
{
    size_t kept = 0;
    qsort(ids->items, ids->used, sizeof *ids->items, recorded_order);
    for (size_t i = 0; i < ids->used; i++)
        if (!kept || recorded_order(&ids->items[kept - 1], &ids->items[i]))
            ids->items[kept++] = ids->items[i];
    ids->used = kept;
    ids->full |= kept > DISTINCT_LIMIT;
}

static int add_recorded(struct recorded_ids *ids, const char *path, const char *id)
{
    size_t k = 0;
    bool below = false; /* A pathspec also selects a link in a folder of that name. */
    for (; k < ids->count && strcmp(ids->paths[k], path); k++) {
        size_t n = strlen(ids->paths[k]);
        below |= !strncmp(ids->paths[k], path, n) && path[n] == '/';
    }
    if (k == ids->count)
        return below ? 0 : -1;
    if (ids->used == RECORDED_LIMIT && !ids->full)
        distinct_ids(ids);
    if (ids->full)
        return 0;
    ids->items[ids->used].path = k;
    strcpy(ids->items[ids->used++].id, id);
    return 0;
}

/* The ID of each compared commit, then its raw entries. */
static int scan_commit_entry(struct link_scan *scan)
{
    if (scan->header) {
        scan->header = false;
        return scan->wanted ? add_recorded(scan->ids, scan->record, scan->id) : 0;
    }
    if (*scan->record != ':') {
        scan->commits++;
        return valid_oid(scan->record) ? 0 : -1;
    }
    size_t width = scan->length < 15 ? 0 : strspn(scan->record + 15, "0123456789abcdef");
    if ((width != 40 && width != 64) || scan->length < 15 + 2 * width + 3 ||
        scan->record[7] != ' ' || scan->record[15 + width] != ' ')
        return -1;
    scan->header = true;
    scan->wanted = !strncmp(scan->record + 8, "160000 ", 7);
    memcpy(scan->id, scan->record + 15 + width + 1, width);
    scan->id[width] = 0;
    return valid_oid(scan->id) ? 0 : -1;
}

/* ":OLDMODE NEWMODE OLDID NEWID STATUS", then the path as its own record. */
static int scan_raw_entry(struct link_scan *scan)
{
    if (scan->ids)
        return scan_commit_entry(scan);
    scan->header = !scan->header;
    if (!scan->header && scan->counting) {
        scan->changed += scan->wanted;
        return scan->length && scan->changed < INT_MAX ? 0 : -1;
    }
    if (!scan->header)
        return !scan->length || (scan->wanted && add_link(scan, scan->record)) ? -1 : 0;
    if (scan->length < 15 || scan->record[0] != ':' || scan->record[7] != ' ')
        return -1;
    scan->wanted = !strncmp(scan->record + (scan->counting ? 1 : 8), "160000 ", 7);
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
static int read_index(struct link_scan *scan, struct output *o, int dirfd, const char *path,
                      struct path_list *names)
{
    char *dir = dirfd >= 0 ? "." : (char *)path;
    reset_links(scan);
    keep_names(scan, names);
    if (git_stream(o, dirfd, (char *const[]){
            "-C", dir, "--no-literal-pathspecs", KEEP_SPARSE_INDEX, "ls-files", "-z",
            "--sparse", "--full-name",
            "--format=%(objectmode) %(objectname) %(stage) %(path)", "--", ":/", NULL},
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

static int read_links(struct link_scan *scan, struct output *o, int dirfd, const char *path)
{
    return read_index(scan, o, dirfd, path, NULL);
}

/* Whether the filters configured now are those of the scan. idle receives them. */
static bool scanned_filters(struct idle_filters *idle, const struct scan_settings *scanned,
                            struct output *o, int dirfd, const char *path)
{
    bool ignored;
    int rc = configured_filters(o, dirfd, path, &ignored);
    return (rc == 1 || (!rc && read_filters(idle, o))) && idle->count == scanned->count &&
           !memcmp(idle->name, scanned->name, sizeof idle->name);
}

/* The options are those of status, so that both compare the same entries. Git can read
 * a file even for raw records, when its times do not show whether it changed. An
 * unmerged path has no mode of the index. */
int modified_submodules(struct output *o, int dirfd, const char *path,
                        const struct session *s)
{
    struct idle_filters idle = {0};
    if (!s->settings.fold || !scanned_filters(&idle, &s->settings, o, dirfd, path))
        return -1;
    static char *const diff[] = {
        "diff-files", "--raw", "-z", "--no-renames", "--no-relative", "-O/dev/null",
        "--ignore-submodules=dirty", "--", NULL
    };
    char *args[8 + FILTER_LIMIT * 6 + sizeof diff / sizeof *diff] = {
        "-C", dirfd >= 0 ? "." : (char *)path, CHECK_PRESENT_FILES, "-c", s->settings.fold
    };
    memcpy(args + disable_filters(&idle, args, 8), diff, sizeof diff);
    struct link_scan *scan = malloc(sizeof *scan);
    if (!scan)
        return -1;
    reset_links(scan);
    scan->raw = scan->counting = true;
    int failed = git_stream(o, dirfd, args, scan_links, scan);
    int count = failed || o->warned || scan->length || scan->header ? -1 : scan->changed;
    free(scan);
    return count;
}

/* The declaration of a path that counts, or NULL if a clone could not use it. */
static const struct declaration *declared(const struct declaration *found, size_t count,
                                          const char *path)
{
    size_t low = 0, high = count;
    while (low < high) {
        size_t middle = low + (high - low) / 2;
        if (strcmp(found[middle].path, path) < 0)
            low = middle + 1;
        else
            high = middle;
    }
    return low < count && !strcmp(found[low].path, path) && found[low].url ? &found[low] : NULL;
}

bool only_unfetched(struct output *o, int dirfd, const char *dir, const char *commit,
                    const char *path)
{
    char tree[80];
    snprintf(tree, sizeof tree, "%s^{tree}", commit);
    /* Git knows the objects that a promisor remote sent or referred to. */
    return !SCAN_GIT(o, dirfd, dir, "--no-literal-pathspecs", "rev-list", "--objects",
                     "--quiet", "--missing=allow-promisor", tree, "--", (char *)path) &&
           !o->warned;
}

bool modules_not_fetched(struct output *o, int dirfd, const char *dir, const char *commit,
                         const char *id)
{
    char name[80];
    size_t length = strlen(id);
    if (git_last_failure() != GIT_COMPLETED) /* Keep that cause. */
        return false;
    snprintf(name, sizeof name, "%s:.gitmodules", commit);
    /* Git prints an error for an object that is here but damaged. */
    return SCAN_GIT(o, dirfd, dir, "cat-file", "-t", (char *)id) == 128 && !o->warned &&
           !SCAN_GIT(o, dirfd, dir, "rev-parse", "--verify", "--quiet", name) &&
           o->len == length + 1 && !strncmp(o->data, id, length) &&
           only_unfetched(o, dirfd, dir, commit, ":(top).gitmodules");
}

/* 1 if a link has no usable declaration, 0 if all do, negative if unavailable. Collect
 * the sources of the declared ones. */
static int undeclared(const struct link_scan *scan, struct output *o, int dirfd,
                      const char *directory, unsigned *sources)
{
    char blob[80];
    if (scan->unmerged)
        return -1;
    if (!*scan->modules)
        return 1;
    /* Read the recorded file, as an ignored or edited copy does not travel. Name
     * its object, because ":.gitmodules" would expand a sparse index. */
    snprintf(blob, sizeof blob, "--blob=%s", scan->modules);
    if (SCAN_GIT(o, dirfd, directory, "config", blob, "--no-includes", "-z", "--list") ||
        o->warned)
        return modules_not_fetched(o, dirfd, directory, "HEAD", scan->modules) ?
               MODULES_NOT_FETCHED : -1;
    size_t count;
    struct declaration *found = submodule_declarations(o, &count);
    if (!found)
        return -1;
    int result = 0;
    for (size_t i = 0; i < scan->used; i += strlen(scan->links + i) + 1) {
        const struct declaration *item = declared(found, count, scan->links + i);
        if (item)
            *sources |= submodule_source(item->url);
        else
            result = 1;
    }
    free(found);
    return result;
}

/* The result of embedded_repositories for a complete listing. */
static int recorded_links(const struct link_scan *scan, struct output *o, int dirfd,
                          const char *path, int *local)
{
    unsigned sources = 0;
    int result = scan->used ? undeclared(scan, o, dirfd, path, &sources) : 0;
    /* Only a ../ url depends on the remotes, which need no network here. */
    *local = result < 0 ? -1 : sources & SOURCE_LOCAL ? 1 :
             !sources ? 0 : SCAN_GIT(o, dirfd, path, "remote", "-v") ? -1 :
             local_sources_listed(sources, o);
    return result;
}

int embedded_repositories(struct output *o, int dirfd, const char *path, int *local)
{
    struct link_scan *scan = malloc(sizeof *scan);
    int result = -1;
    *local = -1;
    if (scan && !read_links(scan, o, dirfd, path))
        result = recorded_links(scan, o, dirfd, path, local);
    free(scan);
    return result;
}

/* Folders of index links. Git needs no repository there: it compares the commit
 * of one it can open and ignores the files of any other. */
/* A batch costs one Git process, and its arguments must fit in argv of git_run_from. */
enum { MARKER_BATCH = 64, MARKER_LIMIT = 4096 };
enum { MAX_FOLDER_DEPTH = 64, MAX_FOLDER_ENTRIES = 100000 };
enum { FOLDER_UNKNOWN = -1, FOLDER_CLEAR, FOLDER_LOOSE, FOLDER_MARKED, FOLDER_UNBORN,
       FOLDER_ENOUGH };

/* What visit_submodules was asked. */
struct link_visit {
    int dirfd; /* Where Git finds the outer repository, negative as everywhere. */
    const char *root, *commit, *others; /* See visit_other_records. */
    submodule_visitor visit;
    void *context;
};

struct folder_scan {
    struct link_scan *links;
    const struct link_visit *visit; /* Visit the marked paths, or NULL. */
    char *marked; /* Paths whose commit is wanted, or NULL. links must not change. */
    int root, visited; /* visited counts entries of every folder. */
    struct stat top;
    size_t pending, asked; /* Markers for the next Git call, and given to any. */
    char markers[MARKER_BATCH][sizeof ((struct link_scan *)0)->record + sizeof "/.git"];
};

/* Finder writes this file in a folder that it shows. A directory or link of that
 * name is something else. */
static bool finder_file(const char *name, const struct stat *st)
{
    return S_ISREG(st->st_mode) && !strcmp(name, ".DS_Store");
}

/* Whether a folder holds a file at any depth, apart from its own .git and those of
 * Finder. Empty directories hold no work. 1, 0 or -1 if part of it cannot be read. */
static int holds_files(int parent, const char *path, int depth, int *visited)
{
    int fd = depth > MAX_FOLDER_DEPTH ? -1 :
             openat(parent, path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    DIR *dir = fd < 0 ? NULL : fdopendir(fd);
    if (!dir) {
        if (fd >= 0)
            close(fd);
        return -1;
    }
    int found = 0;
    while (!found) {
        errno = 0;
        struct dirent *entry = readdir(dir);
        const char *name = entry ? entry->d_name : NULL;
        struct stat st;
        if (!entry) {
            found = errno ? -1 : 0;
            break;
        }
        if (!strcmp(name, ".") || !strcmp(name, "..") || (!depth && !strcmp(name, ".git")))
            continue;
        if (++*visited > MAX_FOLDER_ENTRIES || fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW))
            found = -1;
        else if (!finder_file(name, &st))
            found = S_ISDIR(st.st_mode) ? holds_files(fd, name, depth + 1, visited) : 1;
    }
    closedir(dir);
    return found;
}

/* A submodule that was never fetched is an empty or absent directory. Git passes
 * over an empty .git. Any other .git becomes the pending marker. */
static int examine_folder(struct folder_scan *f, char *path, struct stat *folder)
{
    /* Git reports the link itself as deleted or changed when a part of its path
     * is missing, a symbolic link or a file. */
    char *end = path;
    do {
        end = strchr(end, '/');
        if (end)
            *end = 0;
        int error = fstatat(f->root, path, folder, AT_SYMLINK_NOFOLLOW) ? errno : 0;
        if (end)
            *end++ = '/';
        if (error) {
            memset(folder, 0, sizeof *folder);
            return error == ENOENT || error == ENOTDIR ? FOLDER_CLEAR : FOLDER_UNKNOWN;
        }
        if (!S_ISDIR(folder->st_mode))
            return FOLDER_CLEAR;
    } while (end);
    struct stat st;
    char *marker = f->markers[f->pending];
    size_t length = strlen(path);
    if (length > sizeof *f->markers - sizeof "/.git")
        return FOLDER_UNKNOWN;
    memcpy(marker, path, length);
    memcpy(marker + length, "/.git", sizeof "/.git");
    if (!fstatat(f->root, marker, &st, AT_SYMLINK_NOFOLLOW)) {
        if (!S_ISDIR(st.st_mode) || holds_files(f->root, marker, 1, &f->visited))
            return FOLDER_MARKED;
    } else if (errno != ENOENT)
        return FOLDER_UNKNOWN;
    return holds_files(f->root, path, 0, &f->visited);
}

/* Ask Git whether each .git leads to a repository. It checks them from the outer
 * worktree, reads no configuration there and stops at the first unusable one. */
static int check_markers(struct folder_scan *f, struct output *o, size_t first, size_t count)
{
    char *args[2 * MARKER_BATCH + 2] = {"rev-parse"};
    for (size_t i = 0; i < count; i++) {
        args[2 * i + 1] = "--resolve-git-dir";
        args[2 * i + 2] = f->markers[first + i];
    }
    f->asked += count;
    int rc = f->asked > MARKER_LIMIT ? -1 : git_run_at(o, f->root, args);
    return !rc ? FOLDER_CLEAR : rc == 128 ? FOLDER_LOOSE : FOLDER_UNKNOWN;
}

/* Whether the HEAD of each repository leads to a commit that Git can read. A
 * repository needs a process of its own. Naming its .git prevents a search that
 * could end in the outer one, and replaces its core.worktree. */
static int check_commits(struct folder_scan *f, struct output *o, size_t length)
{
    char option[sizeof "--git-dir=" + sizeof *f->markers], id[65];
    for (size_t i = 0; i < length; i += strlen(f->marked + i) + 1) {
        snprintf(option, sizeof option, "--git-dir=%s/.git", f->marked + i);
        int rc = GIT_AT(o, f->root, option, "--work-tree=.", "rev-parse", "--verify",
                        "--quiet", "HEAD^{commit}");
        if (rc)
            return rc == 1 || rc == 128 ? FOLDER_UNBORN : FOLDER_UNKNOWN;
        if (read_line(o, id, sizeof id) || !valid_oid(id))
            return FOLDER_UNKNOWN;
    }
    return FOLDER_CLEAR;
}

/* These would replace the repository, refs or objects of every submodule. Git itself
 * clears them before it starts a process for one. */
static const char *const own_names[] = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_INDEX_FILE",
    "GIT_SHALLOW_FILE"
};
enum { OWN_NAMES = sizeof own_names / sizeof *own_names };

/* Call restore_environment afterwards, even on failure. */
static bool clear_environment(char *saved[OWN_NAMES])
{
    bool ready = true;
    for (size_t i = 0; i < OWN_NAMES; i++) {
        const char *value = getenv(own_names[i]);
        saved[i] = value ? strdup(value) : NULL;
        if (value)
            ready = saved[i] && !unsetenv(own_names[i]) && ready;
    }
    return ready;
}

static bool restore_environment(char *saved[OWN_NAMES])
{
    bool ready = true;
    for (size_t i = 0; i < OWN_NAMES; i++) {
        if (saved[i] && setenv(own_names[i], saved[i], 1))
            ready = false;
        free(saved[i]);
    }
    return ready;
}

static int check_own_commits(struct folder_scan *f, struct output *o, size_t length)
{
    char *saved[OWN_NAMES];
    int result = clear_environment(saved) ? check_commits(f, o, length) : FOLDER_UNKNOWN;
    return restore_environment(saved) ? result : FOLDER_UNKNOWN;
}

/* Keep the paths that have a usable declaration in the recorded .gitmodules. Without
 * one, a link is reported as an embedded repository. */
static int keep_declared(struct folder_scan *f, struct output *o, size_t *length)
{
    char blob[80];
    size_t count, kept = 0;
    if (f->links->unmerged)
        return FOLDER_UNKNOWN;
    snprintf(blob, sizeof blob, "--blob=%s", f->links->modules);
    if (*f->links->modules && (SCAN_GIT(o, f->visit->dirfd, ".", "config", blob,
                                        "--no-includes", "-z", "--list") || o->warned))
        return FOLDER_UNKNOWN;
    struct declaration *found = *f->links->modules ? submodule_declarations(o, &count) : NULL;
    if (*f->links->modules && !found)
        return FOLDER_UNKNOWN;
    for (size_t i = 0, size; found && i < *length; i += size) {
        size = strlen(f->marked + i) + 1;
        if (!declared(found, count, f->marked + i))
            continue;
        memmove(f->marked + kept, f->marked + i, size);
        kept += size;
    }
    free(found);
    *length = kept;
    return FOLDER_CLEAR;
}

/* Most Git calls for one submodule, and for all of them. A healthy one takes three. */
enum { VISIT_CALLS = 32, ALL_VISIT_CALLS = 4096 };

/* Visit one folder. Its .git is named like Git itself does for a submodule: then no
 * search can end in the outer repository, and core.worktree does not matter. */
static int visit_folder(struct folder_scan *f, struct output *o, const char *path, char *id,
                        int *calls)
{
    char root[2 * sizeof ((struct session *)0)->root + 80];
    int n = snprintf(root, sizeof root, "%s/%s", f->visit->root, path);
    int fd = n < 0 || (size_t)n >= sizeof root || *calls <= 0 ? -1 :
             openat(f->root, path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0)
        return FOLDER_UNKNOWN;
    int most = *calls < VISIT_CALLS ? *calls : VISIT_CALLS, result = FOLDER_UNKNOWN;
    if (!setenv("GIT_DIR", ".git", 1) && !setenv("GIT_WORK_TREE", ".", 1)) {
        git_set_allowance(most);
        result = f->visit->visit(f->visit->context, o, fd, root, id) ? FOLDER_CLEAR :
                                                                      FOLDER_ENOUGH;
        *calls -= most - git_set_allowance(-1);
    }
    if (unsetenv("GIT_DIR") || unsetenv("GIT_WORK_TREE"))
        result = FOLDER_UNKNOWN;
    close(fd);
    return result;
}

/* Ask for the recorded IDs in batches, so that the size of the tree does not matter. */
static int visit_folders(struct folder_scan *f, struct output *o, size_t length)
{
    const char *commit = f->visit->commit;
    int calls = ALL_VISIT_CALLS, result = keep_declared(f, o, &length);
    for (size_t i = 0; !result && i < length;) {
        char *args[MARKER_BATCH + 6] = {"ls-tree", "-z", "--full-tree", (char *)commit, "--"};
        char *saved[OWN_NAMES];
        char ids[MARKER_BATCH][65] = {{0}};
        size_t count = 0;
        for (; count < MARKER_BATCH && i < length; i += strlen(f->marked + i) + 1)
            args[5 + count++] = f->marked + i;
        int dirfd = f->visit->dirfd;
        if ((dirfd < 0 ? git_run(o, args) : git_run_at(o, dirfd, args)) || o->warned)
            return FOLDER_UNKNOWN;
        for (size_t at = 0, size; at < o->len; at += size + 1) {
            const char *path;
            size_t width = strlen(commit);
            if (!(size = tree_record(o, at, width, &path)))
                return FOLDER_UNKNOWN;
            for (size_t k = 0; k < count && !strncmp(o->data + at, "160000 ", 7); k++)
                if (!strcmp(args[5 + k], path))
                    memcpy(ids[k], path - 1 - width, width);
        }
        if (!clear_environment(saved))
            result = FOLDER_UNKNOWN;
        for (size_t k = 0; !result && k < count; k++)
            if (*ids[k]) /* Otherwise the commit has no such link yet. */
                result = visit_folder(f, o, args[5 + k], ids[k], &calls);
        if (!restore_environment(saved))
            result = FOLDER_UNKNOWN;
    }
    return result == FOLDER_ENOUGH ? FOLDER_CLEAR : result;
}

/* Compare every other commit in one process, or a few if they do not fit in its input.
 * Without --always, Git would pass over a commit that it cannot read. */
static bool read_others(struct folder_scan *f, struct output *o, struct recorded_ids *ids)
{
    static const char top[] = ":(top,literal)";
    enum { SPEC = sizeof top + sizeof ((struct link_scan *)0)->record };
    struct link_scan *scan = malloc(sizeof *scan);
    char (*specs)[SPEC] = malloc(MARKER_BATCH * sizeof *specs);
    char *args[MARKER_BATCH + 16] = {
        "--no-literal-pathspecs", "diff-tree", "--stdin", "--always", "-r", "-z", "--raw",
        "--no-abbrev", "--no-renames", "--no-relative", "-O/dev/null",
        "--ignore-submodules=none", "--"
    };
    size_t n = 13, lines = 0;
    const char *left = f->visit->others;
    bool ok = scan && specs;
    for (size_t k = 0; ok && k < ids->count; k++) {
        snprintf(specs[k], SPEC, "%s%s", top, ids->paths[k]);
        args[n++] = specs[k];
    }
    if (ok) {
        reset_links(scan);
        scan->raw = true;
        scan->ids = ids;
    }
    for (const char *p = left; (p = strchr(p, '\n')); p++)
        lines++;
    for (size_t sent; ok && *left; left += sent)
        ok = !git_feed(o, f->visit->dirfd, args, left, strlen(left), &sent, scan_links, scan) &&
             !o->warned && !scan->length && !scan->header;
    ok = ok && scan->commits == lines;
    free(specs);
    free(scan);
    return ok;
}

/* As visit_folders, for the commits that only other commits record. */
static int visit_others(struct folder_scan *f, struct output *o, size_t length)
{
    int calls = ALL_VISIT_CALLS, result = keep_declared(f, o, &length);
    struct recorded_ids *ids = malloc(sizeof *ids);
    char *list = malloc(RECORDED_LIMIT * sizeof ids->items->id + 1);
    bool full = false;
    if (!ids || !list)
        result = FOLDER_UNKNOWN;
    for (size_t i = 0; !result && i < length;) {
        char *paths[MARKER_BATCH], *saved[OWN_NAMES];
        ids->paths = paths;
        ids->count = ids->used = 0;
        ids->full = false;
        for (; ids->count < MARKER_BATCH && i < length; i += strlen(f->marked + i) + 1)
            paths[ids->count++] = f->marked + i;
        if (!read_others(f, o, ids)) {
            result = FOLDER_UNKNOWN;
            break;
        }
        distinct_ids(ids);
        full |= ids->full;
        if (!clear_environment(saved))
            result = FOLDER_UNKNOWN;
        for (size_t k = 0; !result && k < ids->count; k++) {
            size_t used = 0;
            for (size_t m = 0; m < ids->used; m++)
                if (ids->items[m].path == k)
                    used += (size_t)sprintf(list + used, "%s\n", ids->items[m].id);
            if (used)
                result = visit_folder(f, o, paths[k], list, &calls);
        }
        if (!restore_environment(saved))
            result = FOLDER_UNKNOWN;
    }
    free(list);
    free(ids);
    return result == FOLDER_ENOUGH ? FOLDER_CLEAR : full ? FOLDER_UNKNOWN : result;
}

/* Whether the current directory is folder or lies below it. Stop at the top of
 * the worktree. True if this cannot be determined. */
static bool started_inside(const struct stat *top, const struct stat *folder)
{
    char path[4096] = ".";
    struct stat st, last = {0};
    for (size_t n = 1; n + sizeof "/.." <= sizeof path && !stat(path, &st); n += 3) {
        if (same_file(&st, folder))
            return true;
        if (same_file(&st, top) || same_file(&st, &last))
            return false;
        last = st;
        memcpy(path + n, "/..", sizeof "/..");
    }
    return true;
}

enum folder_question { HERE_ONLY, FOLDERS, FOLDERS_AND_COMMITS };

/* nested: the current directory lies below the top, so a folder can contain it.
 * HERE_ONLY skips every other folder. */
static enum submodule_folders examine_folders(struct folder_scan *f, struct output *o,
                                              bool nested, enum folder_question question)
{
    int result = FOLDER_CLEAR;
    size_t kept = 0; /* Length of the paths with a .git, copied to marked. */
    for (size_t i = 0; i < f->links->used && (!result || nested);) {
        char *path = f->links->links + i; /* Changed and restored. */
        size_t size = strlen(path) + 1;
        i += size;
        struct stat folder;
        int state = examine_folder(f, path, &folder);
        /* This includes a folder that cannot be read. */
        bool inside = nested && state && started_inside(&f->top, &folder);
        if (question == HERE_ONLY && !inside)
            continue;
        if (state == FOLDER_MARKED && inside)
            state = check_markers(f, o, f->pending, 1);
        else if (state == FOLDER_MARKED) {
            state = FOLDER_CLEAR;
            if (f->marked)
                memcpy(f->marked + kept, path, size);
            kept += size;
            if (!result && ++f->pending == MARKER_BATCH) {
                state = check_markers(f, o, 0, f->pending);
                f->pending = 0;
            }
        }
        if (inside && state)
            return SUBMODULE_HERE;
        if (!result)
            result = state;
    }
    if (!result && f->pending)
        result = check_markers(f, o, 0, f->pending);
    if (!result && kept && f->marked)
        result = !f->visit ? check_own_commits(f, o, kept) :
                 f->visit->others ? visit_others(f, o, kept) : visit_folders(f, o, kept);
    return result == FOLDER_LOOSE ? SUBMODULE_UNUSABLE :
           result == FOLDER_UNBORN ? SUBMODULE_NO_COMMIT :
           result ? SUBMODULES_UNKNOWN : SUBMODULES_USABLE;
}

/* The result of unusable_submodules for a complete listing. */
static enum submodule_folders link_folders(struct link_scan *links, struct output *o,
                                           int dirfd, const char *root,
                                           enum folder_question question)
{
    if (!links->used)
        return SUBMODULES_USABLE;
    struct folder_scan *f = malloc(sizeof *f);
    enum submodule_folders result = SUBMODULES_UNKNOWN;
    if (!f)
        return result;
    struct stat here;
    f->links = links;
    f->visit = NULL;
    f->marked = NULL;
    if (question == FOLDERS_AND_COMMITS && !(f->marked = malloc(links->used))) {
        free(f);
        return result;
    }
    f->pending = f->asked = 0;
    f->visited = 0;
    f->root = dirfd >= 0 ? dirfd : open(root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    /* GIT_DIR names the outer repository explicitly, wherever the command starts. */
    if (f->root >= 0 && !fstat(f->root, &f->top))
        result = examine_folders(f, o, dirfd < 0 && !getenv("GIT_DIR") &&
                                       (stat(".", &here) || !same_file(&here, &f->top)),
                                 question);
    if (dirfd < 0 && f->root >= 0)
        close(f->root);
    free(f->marked);
    free(f);
    return result;
}

static enum submodule_folders find_unusable(struct output *o, int dirfd, const char *root,
                                            enum folder_question question)
{
    struct link_scan *links = malloc(sizeof *links);
    enum submodule_folders result = SUBMODULES_UNKNOWN;
    if (links && !read_links(links, o, dirfd, "."))
        result = link_folders(links, o, dirfd, root, question);
    free(links);
    return result;
}

enum submodule_folders unusable_submodules(struct output *o, int dirfd, const char *root,
                                           bool commits)
{
    return find_unusable(o, dirfd, root, commits ? FOLDERS_AND_COMMITS : FOLDERS);
}

static int visit_links(const struct inspection *in, struct output *o,
                       const struct link_visit *wanted)
{
    int dirfd = wanted->dirfd;
    struct link_scan *own = in && in->listed ? NULL : malloc(sizeof *own);
    struct link_scan *links = in && in->listed ? in->links : own;
    struct folder_scan *f = NULL;
    int result = !links || (own && read_links(own, o, dirfd, ".")) ? -1 : 0;
    if (!result && links->used) {
        result = -1;
        f = malloc(sizeof *f);
        char *marked = f ? malloc(links->used) : NULL;
        int fd = !marked ? -1 : dirfd >= 0 ? dirfd :
                 open(wanted->root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (fd >= 0) {
            f->links = links;
            f->visit = wanted;
            f->marked = marked;
            f->pending = f->asked = 0;
            f->visited = 0;
            f->root = fd;
            result = examine_folders(f, o, false, FOLDERS) ? -1 : 0;
        }
        if (fd >= 0 && fd != dirfd)
            close(fd);
        free(marked);
    }
    free(f);
    free(own);
    return result;
}

int visit_submodules(const struct inspection *in, struct output *o, int dirfd,
                     const char *root, const char *commit, submodule_visitor visit,
                     void *context)
{
    return visit_links(in, o, &(struct link_visit){dirfd, root, commit, NULL, visit, context});
}

int visit_other_records(const struct inspection *in, struct output *o, int dirfd,
                        const char *root, const char *others, submodule_visitor visit,
                        void *context)
{
    return visit_links(in, o, &(struct link_visit){dirfd, root, NULL, others, visit, context});
}

int inside_unusable_submodule(struct output *o, const char *root)
{
    struct stat top, here;
    bool started_at_top = !stat(root, &top) && !stat(".", &here) && same_file(&here, &top);
    if (started_at_top || getenv("GIT_DIR"))
        return 0;
    enum submodule_folders found = find_unusable(o, -1, root, HERE_ONLY);
    return found == SUBMODULE_HERE ? 1 : found ? -1 : 0;
}

int started_in_unusable_submodule(struct output *o)
{
    char up[4096];
    /* The second line holds "../" for each level below the top. Unlike the path of
     * the top, it cannot contain a newline. */
    if (GIT(o, "rev-parse", "--is-inside-work-tree", "--show-cdup"))
        return -1;
    if (o->len >= 6 && !memcmp(o->data, "false\n", 6))
        return 0;
    if (o->len < 6 || memcmp(o->data, "true\n", 5))
        return -1;
    o->len -= 5;
    memmove(o->data, o->data + 5, o->len + 1);
    if (o->len == 1 && *o->data == '\n')
        return 0;
    return read_line(o, up, sizeof up) || strncmp(up, "../", 3) ? -1 :
           inside_unusable_submodule(o, up);
}

int inspect_at_fd(struct session *s, struct output *o, int dirfd, const char *root,
                  struct inspection *in)
{
    in->listed = false;
    in->letters = true;
    in->links = malloc(sizeof *in->links); /* Without memory, list them separately. */
    return observe(s, o, dirfd, root, in);
}

bool inspection_list(struct inspection *in, struct output *o, int dirfd, const char *root)
{
    if (!in->links)
        in->links = malloc(sizeof *in->links);
    if (ignores_case(dirfd, root))
        want_names(in);
    in->listed = in->links && !read_index(in->links, o, dirfd, ".", in->names);
    in->named = in->listed && in->names && !in->names->full;
    return in->listed;
}

int inspected_letters(const struct inspection *in, int dirfd, const char *root)
{
    if (!in->folds)
        return LETTERS_SAME;
    int fd = !in->named ? -1 : dirfd >= 0 ? dirfd :
             open(root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    int result = fd < 0 ? LETTERS_UNKNOWN : tracked_letters(in->names->data, in->names->len, fd);
    if (fd >= 0 && fd != dirfd)
        close(fd);
    return result;
}

bool inspection_no_links(const struct inspection *in)
{
    return in->listed && !in->links->used;
}

void inspection_close(struct inspection *in)
{
    free(in->links);
    in->links = NULL;
    if (in->names)
        free(in->names->data);
    free(in->names);
    in->names = NULL;
    in->folds = in->named = false;
}

/* Whether anything already read or .gitmodules says that there are submodules. */
static bool submodules_likely(const struct link_scan *links, int dirfd, const char *root)
{
    if (links && (links->used || *links->modules))
        return true;
    struct stat st;
    int fd = dirfd >= 0 ? dirfd : open(root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    bool found = fd >= 0 && !fstatat(fd, ".gitmodules", &st, AT_SYMLINK_NOFOLLOW);
    if (fd >= 0 && fd != dirfd)
        close(fd);
    return found;
}

int snapshot_folders(struct session *s, struct output *o, int dirfd, const char *root)
{
    struct inspection in = {.links = malloc(sizeof *in.links)};
    if (in.links)
        reset_links(in.links);
    int rc = observe(s, o, dirfd, root, &in);
    s->submodules = !rc && (in.listed || submodules_likely(in.links, dirfd, s->root)) ?
        inspected_submodules(&in, o, dirfd, s->root, true) : SUBMODULES_UNCHECKED;
    int common = !rc && in.known ? openat(dirfd >= 0 ? dirfd : AT_FDCWD, in.common,
                                          O_RDONLY | O_DIRECTORY | O_CLOEXEC) : -1;
    s->rewrites = rewrites_possible(common, in.known && in.reftable);
    if (common >= 0)
        close(common);
    inspection_close(&in);
    return rc;
}

const char *submodule_warning(const struct session *s, int room)
{
    const char *text = NO_SUBMODULE_COMMIT, *brief = "submodule without commit";
    switch (s->submodules) {
    case SUBMODULES_USABLE:
    case SUBMODULES_UNCHECKED:
        return NULL;
    case SUBMODULES_UNKNOWN:
        text = "submodule folders unavailable";
        brief = "submodule folders unknown";
        break;
    case SUBMODULE_NO_COMMIT:
        break;
    default:
        text = LOOSE_SUBMODULE_FILES;
        brief = "submodule folder unusable";
    }
    return (int)strlen(text) > room ? brief : text;
}

bool inspection_same(const struct inspection *a, const struct inspection *b)
{
    return a->known && b->known && a->stable == b->stable &&
           !memcmp(a->text, b->text, a->stable);
}

bool inspection_same_upstream(const struct inspection *a, const struct inspection *b)
{
    return a->upstream && b->upstream ? !strcmp(a->upstream, b->upstream) :
           a->upstream == b->upstream;
}

bool inspection_same_links(const struct inspection *a, const struct inspection *b)
{
    return !a->listed ||
           (b->listed && a->links->used == b->links->used &&
            a->links->unmerged == b->links->unmerged &&
            !strcmp(a->links->modules, b->links->modules) &&
            !memcmp(a->links->links, b->links->links, a->links->used));
}

int inspected_operation(const struct inspection *in, struct operation *op,
                        struct output *o, int dirfd)
{
    return in->known ? operation_in(op, o, dirfd, in->files, in->directory) :
                       pending_operation(op, o, dirfd);
}

int inspected_embedded(const struct inspection *in, struct output *o, int dirfd,
                       const char *root, int *local)
{
    return in->listed ? recorded_links(in->links, o, dirfd, root, local) :
                        embedded_repositories(o, dirfd, root, local);
}

enum submodule_folders inspected_submodules(const struct inspection *in, struct output *o,
                                            int dirfd, const char *root, bool commits)
{
    enum folder_question question = commits ? FOLDERS_AND_COMMITS : FOLDERS;
    return in->listed ? link_folders(in->links, o, dirfd, root, question) :
                        find_unusable(o, dirfd, root, question);
}
