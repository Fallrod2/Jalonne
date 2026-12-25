#define _POSIX_C_SOURCE 200809L
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE /* O_PATH */
#endif
#include "store.h"
#include "codes.h"
#include "names.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define FILE_NAME "sessions.v1"
#define MAGIC "JARVIS1"
#define SESSION_TEMP ".sessions"
enum { TEMP_ATTEMPTS = 64, STATE_PATH_CAP = 4096, LINK_LIMIT = 8 };

static int error(int code)
{
    errno = code;
    return -1;
}

/* Causes that errno alone cannot tell apart. */
static enum { BY_ERRNO, IN_WORKTREE, NO_LOCATION, DAMAGED, UNCONFIRMED, NO_LOCKS } failure;

/* Name the Jalonne state directory without touching the filesystem. */
static int state_path(char full[STATE_PATH_CAP])
{
    const char *path = getenv("XDG_STATE_HOME");
    int fallback = !path || path[0] != '/';
    if (fallback)
        path = getenv("HOME");
    if (!path || path[0] != '/') {
        failure = NO_LOCATION;
        return error(EINVAL);
    }
    int n = snprintf(full, STATE_PATH_CAP, "%s%s/jarvis", path, fallback ? "/.local/state" : "");
    if (n < 0 || n >= STATE_PATH_CAP) {
        failure = NO_LOCATION;
        return error(ENAMETOOLONG);
    }
    return 0;
}

static int finish(int fd, int result)
{
    int saved = errno;
    if (close(fd) && result == 0)
        return -1;
    errno = saved;
    return result;
}

/* New private state gets its exact mode even under a restrictive umask, which
 * would otherwise make later runs refuse it. Existing objects keep theirs. */
static int make_directory(int parent, const char *name)
{
    mode_t mask = umask(077);
    int rc = mkdirat(parent, name, 0700);
    umask(mask);
    return rc;
}

/* Persist directory entries after a change. Some filesystems cannot sync a
 * directory and say so. Every other failure leaves durability unconfirmed. */
static int sync_directory(int fd)
{
    int rc;
    do {
        rc = fsync(fd);
    } while (rc && errno == EINTR);
    return rc && errno != EINVAL && errno != ENOTSUP ? -1 : 0;
}

/* Path lookup needs only search permission on an ancestor, not read access.
 * POSIX spells that O_SEARCH (macOS) and Linux O_PATH. A system or SDK with
 * neither keeps O_RDONLY and fails closed below unreadable ancestors. */
#if defined(O_SEARCH)
#define SEARCH_ACCESS O_SEARCH
#elif defined(O_PATH)
#define SEARCH_ACCESS O_PATH
#else
#define SEARCH_ACCESS O_RDONLY
#endif

int directory_search(int parent, const char *name)
{
    return openat(parent, name, SEARCH_ACCESS | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
}

/* A search handle cannot be synced. Reopen the same directory for reading. */
static int directory_read(int fd)
{
    return openat(fd, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
}

/* Persist a new entry in an ancestor. One that grants search but not read
 * permission cannot be opened for syncing, so its durability stays unknown. */
static int sync_ancestor(int fd)
{
    int readable = directory_read(fd);
    if (readable < 0)
        return errno == EACCES ? 0 : -1;
    return finish(readable, sync_directory(readable));
}

const char *state_failure_code(void)
{
    switch (failure) {
    case IN_WORKTREE:
    case NO_LOCATION:
        return CODE_STATE_LOCATION;
    case DAMAGED:
        return CODE_HISTORY_DAMAGED;
    case UNCONFIRMED:
        return CODE_SAVED_UNCONFIRMED;
    case NO_LOCKS:
        return CODE_NO_LOCKS;
    case BY_ERRNO:
        break;
    }
    switch (errno) {
    case ENOSPC:
    case EDQUOT:
    case EFBIG:
        return CODE_NO_SPACE;
    case ELOOP:
    case EACCES:
    case EPERM:
    case EROFS:
    case ENOTDIR:
    case EISDIR:
        return CODE_STATE_UNSAFE;
    default:
        return CODE_OTHER;
    }
}

const char *state_failure(void)
{
    if (failure == IN_WORKTREE)
        return "The state directory is inside the worktree or scan root being saved. "
               "Set XDG_STATE_HOME to a directory outside it.";
    if (failure == NO_LOCATION)
        return "No usable state location. Set HOME or XDG_STATE_HOME to a shorter "
               "absolute path without '..'.";
    if (failure == DAMAGED)
        return "Saved history is damaged or incompatible. Back up " FILE_NAME " in "
               STATE_PLACE ". Then use j forget --all to start over.";
    if (failure == UNCONFIRMED)
        return "The change is visible but may not survive a power loss. Check j recent "
               "before retrying.";
    if (failure == NO_LOCKS)
        return "The state filesystem does not support file locks. Set XDG_STATE_HOME to "
               "a directory on a local disk.";
    switch (errno) {
    case ENOSPC:
    case EDQUOT:
    case EFBIG:
        return "No space left, or a disk quota or file size limit was reached.";
    case ELOOP:
        return "A symbolic link is in the state path. Use a physical directory and "
               "regular files.";
    case EACCES:
    case EPERM:
    case EROFS:
    case ENOTDIR:
    case EISDIR:
        return "Unsafe or unwritable state. Check ownership, file types, directory "
               "mode 0700 and file mode 0600 of " FILE_NAME " and .lock in " STATE_PLACE ".";
    default:
        return NULL;
    }
}

/* A link above the state directory is followed only if root or this user owns
 * it and only root can change the directory holding it. Put its target before
 * the unresolved rest of path. Fail for anything else. */
static int splice_link(int parent, const char *name, const char *rest, char path[STATE_PATH_CAP])
{
    struct stat holder, link;
    if (fstat(parent, &holder) || fstatat(parent, name, &link, AT_SYMLINK_NOFOLLOW))
        return -1;
    if (!S_ISLNK(link.st_mode) || (link.st_uid != 0 && link.st_uid != geteuid()) ||
        holder.st_uid != 0 || (holder.st_mode & (S_IWGRP | S_IWOTH)))
        return -1;
    char joined[STATE_PATH_CAP];
    ssize_t n = readlinkat(parent, name, joined, sizeof joined);
    size_t tail = strlen(rest);
    if (n <= 0 || (size_t)n + 1 + tail >= sizeof joined)
        return -1;
    joined[n] = '/';
    memcpy(joined + n + 1, rest, tail + 1);
    memcpy(path, joined, (size_t)n + tail + 2);
    return 0;
}

/* Walk an absolute state path using directory handles. Follow only trusted
 * links above the Jalonne directory. Create a missing component only if asked,
 * and never inside a link target. */
static int open_state(const char *worktree, bool create)
{
    failure = BY_ERRNO;
    char full[STATE_PATH_CAP];
    if (state_path(full))
        return -1;
    /* Match opened ancestors by inode, including aliases on case-insensitive
     * filesystems. No state may be created in the worktree being saved. */
    struct stat protected;
    if (worktree && stat(worktree, &protected))
        return -1;

    int fd = directory_search(AT_FDCWD, "/");
    char *rest = full;
    /* Length of the configured path still unresolved at the last followed
     * link. While more than that remains, a part comes from a link target. */
    size_t configured = SIZE_MAX;
    unsigned links = 0;
    while (fd >= 0) {
        char *part = rest + strspn(rest, "/");
        if (!*part)
            break;
        rest = part + strcspn(part, "/");
        if (*rest)
            *rest++ = '\0';
        bool target = strlen(rest) >= configured;
        if (worktree) {
            struct stat ancestor;
            if (fstat(fd, &ancestor))
                return finish(fd, -1);
            if (ancestor.st_dev == protected.st_dev && ancestor.st_ino == protected.st_ino) {
                failure = IN_WORKTREE;
                return finish(fd, error(EACCES));
            }
        }
        if (!strcmp(part, "..")) {
            if (target)
                return finish(fd, error(ELOOP));
            failure = NO_LOCATION;
            return finish(fd, error(EINVAL));
        }
        int next = directory_search(fd, part);
        if (next < 0 && errno == ENOENT) {
            if (target) {
                /* A dangling link is not the same as no saved state. */
                errno = ELOOP;
            } else if (create) {
                if ((make_directory(fd, part) && errno != EEXIST) || sync_ancestor(fd))
                    return finish(fd, -1);
                next = directory_search(fd, part);
            }
        }
        if (next < 0 && errno != ENOENT) {
            int refused = errno;
            size_t unresolved = strlen(rest); /* before path is rewritten */
            /* Something remains, so this is not the Jalonne directory. */
            if (rest[strspn(rest, "/")] && links < LINK_LIMIT &&
                !splice_link(fd, part, rest, full)) {
                links++;
                if (!target)
                    configured = unresolved;
                rest = full;
                if (*full == '/') {
                    finish(fd, -1);
                    fd = directory_search(AT_FDCWD, "/");
                }
                continue;
            }
            /* A link opened as a directory can report ENOTDIR. */
            struct stat link;
            if (!fstatat(fd, part, &link, AT_SYMLINK_NOFOLLOW) && S_ISLNK(link.st_mode))
                refused = ELOOP;
            errno = refused;
        }
        finish(fd, -1);
        fd = next;
    }
    if (fd < 0)
        return -1;
    struct stat st;
    if (fstat(fd, &st))
        return finish(fd, -1);
    if (worktree && st.st_dev == protected.st_dev && st.st_ino == protected.st_ino) {
        failure = IN_WORKTREE;
        return finish(fd, error(EACCES));
    }
    if (st.st_uid != geteuid() || (st.st_mode & 0777) != 0700)
        return finish(fd, error(EACCES));
    int readable = directory_read(fd);
    finish(fd, -1);
    return readable;
}

int state_directory(const char *worktree)
{
    return open_state(worktree, worktree != NULL);
}

int state_inside(const char *worktree)
{
    struct stat st;
    if (stat(worktree, &st))
        return -1;
    int fd = open_state(worktree, false);
    if (fd >= 0)
        close(fd);
    return failure == IN_WORKTREE;
}

int state_writable(void)
{
    char full[STATE_PATH_CAP];
    if (state_path(full))
        return -1;
    /* A save refuses parent traversal, even beyond a missing component. */
    for (const char *p = full; (p = strstr(p, "/..")); p += 3)
        if (!p[3] || p[3] == '/')
            return error(EINVAL);
    struct stat st;
    while (lstat(full, &st)) {
        if (errno != ENOENT)
            return -1;
        char *slash = strrchr(full, '/');
        slash[slash == full] = 0; /* keep the root slash */
    }
    /* state_directory refuses an untrusted link before reporting that a later
     * component is missing, so a link found here is one that a save follows. */
    if (S_ISLNK(st.st_mode) && stat(full, &st))
        return -1;
    if (!S_ISDIR(st.st_mode))
        return error(ENOTDIR);
    return faccessat(AT_FDCWD, full, W_OK | X_OK, AT_EACCESS);
}

/* A reader can open the file just before another process replaces or removes
 * it. That complete old snapshot has no name left, so accept zero links when
 * only reading. Lock and temporary files must keep their single name. */
static bool private_status(const struct stat *st, bool unlinked)
{
    return S_ISREG(st->st_mode) && st->st_uid == geteuid() &&
           (st->st_nlink == 1 || (unlinked && st->st_nlink == 0)) &&
           (st->st_mode & 0777) == 0600;
}

/* How fcntl reports a filesystem or server without working record locks. POSIX
 * uses EINVAL for a file that does not support locking. */
static bool locks_unsupported(int code)
{
    return code == ENOLCK || code == ENOTSUP || code == EOPNOTSUPP || code == EINVAL;
}

static int private_file(int dir, const char *name, int flags)
{
    mode_t mask = umask(077);
    int fd = openat(dir, name, flags | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600);
    umask(mask);
    if (fd < 0)
        return -1;
    struct stat st;
    if (fstat(fd, &st))
        return finish(fd, -1);
    if (!private_status(&st, flags == O_RDONLY))
        return finish(fd, error(EACCES));
    return fd;
}

int state_lock_usable(int dir)
{
    struct stat st;
    if (fstatat(dir, ".lock", &st, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT ? 0 : -1;
    if (!private_status(&st, false))
        return error(EACCES);
    int fd = private_file(dir, ".lock", O_RDONLY);
    if (fd < 0)
        return errno == ENOENT ? 0 : -1;
    struct flock lock = {.l_type = F_RDLCK, .l_whence = SEEK_SET};
    int rc;
    do {
        rc = fcntl(fd, F_SETLK, &lock);
    } while (rc && errno == EINTR);
    if (rc && (errno == EACCES || errno == EAGAIN)) /* Held by a writer, so it works. */
        rc = 0;
    else if (rc && locks_unsupported(errno))
        errno = ENOLCK;
    return finish(fd, rc);
}

int state_temporary_file(int dir, const char *prefix, char name[STATE_TEMP_NAME])
{
    for (unsigned attempt = 0; attempt < TEMP_ATTEMPTS; attempt++) {
        int n = attempt ? snprintf(name, STATE_TEMP_NAME, "%s.%ld.%u", prefix,
                                   (long)getpid(), attempt) :
                          snprintf(name, STATE_TEMP_NAME, "%s.%ld", prefix,
                                   (long)getpid());
        if (n < 0 || n >= STATE_TEMP_NAME)
            return error(ENAMETOOLONG);
        int fd = private_file(dir, name, O_CREAT | O_EXCL | O_WRONLY);
        if (fd >= 0)
            return fd;
        if (errno != EEXIST)
            return -1;
    }
    return -1;
}

static int valid(const struct session *s)
{
    size_t n = strnlen(s->head, sizeof s->head);
    return s->root[0] == '/' && memchr(s->root, 0, sizeof s->root) &&
           memchr(s->branch, 0, sizeof s->branch) && memchr(s->note, 0, sizeof s->note) &&
           (n == 0 || n == 40 || n == 64) && strspn(s->head, "0123456789abcdef") == n &&
           s->saved >= 0 && s->staged >= -1 && s->modified >= -1 && s->untracked >= -1;
}

/* Version 1 stores NUL-delimited strings and unsigned big-endian integers.
 * Counts are offset by one to represent unknown. No ABI padding is persisted. */
static void put(char **p, uint64_t value, unsigned bytes)
{
    while (bytes)
        *(*p)++ = (char)(value >> (8 * --bytes));
}

static uint64_t get(const char **p, unsigned bytes)
{
    uint64_t value = 0;
    while (bytes--)
        value = (value << 8) | (unsigned char)*(*p)++;
    return value;
}

/* Detect accidental corruption, including edits to variable-length fields. */
static uint32_t checksum(const char *begin, const char *end)
{
    uint32_t hash = 2166136261u;
    while (begin != end)
        hash = (hash ^ (unsigned char)*begin++) * 16777619u;
    return hash;
}

static int field(const char **p, const char *end, char *dest, size_t cap)
{
    const char *nul = memchr(*p, 0, (size_t)(end - *p));
    if (!nul || (size_t)(nul - *p) >= cap)
        return -1;
    memcpy(dest, *p, (size_t)(nul - *p) + 1);
    *p = nul + 1;
    return 0;
}

static int decode(struct history *h, const char *p, size_t len)
{
    if (len < sizeof MAGIC + 5 || memcmp(p, MAGIC, sizeof MAGIC))
        return error(EINVAL);
    const char *end = p + len - 4, *tail = end;
    if (get(&tail, 4) != checksum(p, end))
        return error(EINVAL);
    p += sizeof MAGIC;
    size_t count = get(&p, 1);
    if (count > SESSION_LIMIT)
        return error(EINVAL);
    for (size_t i = 0; i < count; i++) {
        struct session *s = &h->items[i];
        if (field(&p, end, s->root, sizeof s->root) ||
            field(&p, end, s->branch, sizeof s->branch) ||
            field(&p, end, s->head, sizeof s->head) ||
            field(&p, end, s->note, sizeof s->note) || end - p < 20)
            return error(EINVAL);
        uint64_t stamp = get(&p, 8);
        if (stamp > LLONG_MAX)
            return error(EINVAL);
        s->saved = (long long)stamp;
        int *counts[] = {&s->staged, &s->modified, &s->untracked};
        for (size_t j = 0; j < 3; j++) {
            uint64_t v = get(&p, 4);
            if (v > (uint64_t)INT_MAX + 1)
                return error(EINVAL);
            *counts[j] = v ? (int)(v - 1) : -1;
        }
        s->conflicts = -1;
        if (!valid(s))
            return error(EINVAL);
        for (size_t j = 0; j < i; j++)
            if (!strcmp(h->items[j].root, s->root))
                return error(EINVAL);
    }
    if (p != end)
        return error(EINVAL);
    h->count = count;
    return 0;
}

static size_t encode(char *buf, const struct history *h)
{
    memcpy(buf, MAGIC, sizeof MAGIC);
    char *p = buf + sizeof MAGIC;
    put(&p, h->count, 1);
    for (size_t i = 0; i < h->count; i++) {
        const struct session *s = &h->items[i];
        const char *fields[] = {s->root, s->branch, s->head, s->note};
        for (size_t j = 0; j < 4; j++) {
            size_t n = strlen(fields[j]) + 1;
            memcpy(p, fields[j], n);
            p += n;
        }
        put(&p, s->saved, 8);
        put(&p, (unsigned)s->staged + 1u, 4);
        put(&p, (unsigned)s->modified + 1u, 4);
        put(&p, (unsigned)s->untracked + 1u, 4);
    }
    put(&p, checksum(buf, p), 4);
    return (size_t)(p - buf);
}

enum { BUFFER_SIZE = sizeof MAGIC + 5 + SESSION_LIMIT * (sizeof(struct session) + 20) };

static int load(int dir, struct history *h)
{
    h->count = 0;
    int fd = private_file(dir, FILE_NAME, O_RDONLY);
    if (fd < 0)
        return errno == ENOENT ? 0 : -1;
    char *buf = malloc(BUFFER_SIZE);
    if (!buf)
        return finish(fd, -1);
    size_t used = 0;
    int result = -1;
    for (;;) {
        ssize_t n = read(fd, buf + used, BUFFER_SIZE - used);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0)
            break;
        if (!n) {
            result = decode(h, buf, used);
            if (result)
                failure = DAMAGED;
            break;
        }
        used += (size_t)n;
        if (used == BUFFER_SIZE) {
            failure = DAMAGED;
            result = error(EINVAL);
            break;
        }
    }
    free(buf);
    return finish(fd, result);
}

int history_load(struct history *h)
{
    h->count = 0;
    int dir = state_directory(NULL);
    h->state_exists = dir >= 0;
    if (dir < 0)
        return errno == ENOENT ? 0 : -1;
    return finish(dir, load(dir, h));
}

/* Name a failed sync of a visible change, whatever errno says. */
static int confirm(int dir)
{
    int rc = sync_directory(dir);
    if (rc)
        failure = UNCONFIRMED;
    return rc;
}

/* A failed directory sync returns -1 although the change is already visible.
 * An absent file still needs the sync when a previous removal went unconfirmed. */
static int replace(int dir, const struct history *h)
{
    if (!h->count)
        return unlinkat(dir, FILE_NAME, 0) && errno != ENOENT ? -1 : confirm(dir);
    char *buf = malloc(BUFFER_SIZE);
    if (!buf)
        return -1;
    size_t len = encode(buf, h), written = 0;
    char tmp[STATE_TEMP_NAME];
    int fd = state_temporary_file(dir, SESSION_TEMP, tmp);
    if (fd < 0) {
        free(buf);
        return -1;
    }
    while (written < len) {
        ssize_t n = write(fd, buf + written, len - written);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            break;
        written += (size_t)n;
    }
    free(buf);
    int rc = finish(fd, written == len ? fsync(fd) : -1);
    if (!rc)
        rc = renameat(dir, tmp, dir, FILE_NAME);
    if (rc) {
        int saved = errno;
        unlinkat(dir, tmp, 0);
        return error(saved);
    }
    return confirm(dir);
}

/* Exactly the names state_temporary_file() gives session writers: .sessions.PID
 * or .sessions.PID.ATTEMPT. */
static bool session_temporary(const char *name)
{
    static const char prefix[] = SESSION_TEMP ".";
    if (strlen(name) >= STATE_TEMP_NAME || strncmp(name, prefix, sizeof prefix - 1))
        return false;
    const char *p = name + sizeof prefix - 1;
    if (*p < '1' || *p > '9')
        return false;
    p += strspn(p, "0123456789");
    if (!*p)
        return true;
    if (*p++ != '.' || *p < '1' || *p > '9')
        return false;
    size_t n = strspn(p, "0123456789");
    /* With _GNU_SOURCE, strtol() and atoi() would require glibc 2.38. */
    int attempt = n == 2 ? (p[0] - '0') * 10 + p[1] - '0' : p[0] - '0';
    return n <= 2 && !p[n] && attempt < TEMP_ATTEMPTS;
}

/* Call only under the writer lock. Session writers create temporaries while
 * holding it, so any found here was left behind and may contain notes. Return 0,
 * 1 if a matching entry is not our single-link regular file and stays, or -1.
 * erased counts the removed files. */
static int remove_temporaries(int dir, size_t *erased)
{
    int fd = openat(dir, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    DIR *entries = fdopendir(fd);
    if (!entries)
        return finish(fd, -1);
    bool removed = false, kept = false;
    int result = 0;
    while (!result) {
        errno = 0;
        const struct dirent *entry = readdir(entries);
        if (!entry) {
            if (errno)
                result = -1;
            if (result || !removed)
                break;
            /* Removal during a pass can hide other entries. Scan again. */
            removed = kept = false;
            rewinddir(entries);
            continue;
        }
        if (!session_temporary(entry->d_name))
            continue;
        struct stat st;
        if (fstatat(dir, entry->d_name, &st, AT_SYMLINK_NOFOLLOW))
            result = -1;
        else if (!S_ISREG(st.st_mode) || st.st_uid != geteuid() || st.st_nlink != 1)
            kept = true;
        else if (unlinkat(dir, entry->d_name, 0))
            result = -1;
        else {
            removed = true;
            ++*erased;
        }
    }
    int saved = errno;
    closedir(entries);
    errno = saved;
    return result ? result : kept;
}

static size_t find_project(const struct history *h, const char *query, bool either)
{
    size_t number = 0;
    for (size_t i = 0; i < h->count; i++) {
        const char *suffix = name_suffix(h->items[i].root, query);
        if (!suffix || !same_name(suffix, query, either))
            continue;
        if (number)
            return SESSION_LIMIT + 1;
        number = i + 1;
    }
    return number;
}

/* Match on component boundaries, never probing an unselected checkout. Accept
 * the other spelling of an accent only when no entry has the same bytes. */
size_t history_project(const struct history *h, const char *query)
{
    size_t number = find_project(h, query, false);
    if (!number)
        number = find_project(h, query, true);
    return number;
}

const char *session_name(const struct history *h, size_t i)
{
    const char *roots[SESSION_LIMIT];
    for (size_t j = 0; j < h->count; j++)
        roots[j] = h->items[j].root;
    return distinct_suffix(roots, h->count, i);
}

/* As session_name for the oldest entry of a full history. The new root counts too, or
 * the dropped project could have the same name as the one just paused. */
static const char *dropped_name(const struct history *h, const char *new_root)
{
    const char *roots[SESSION_LIMIT + 1];
    for (size_t i = 0; i < SESSION_LIMIT; i++)
        roots[i] = h->items[i].root;
    roots[SESSION_LIMIT] = new_root;
    return distinct_suffix(roots, SESSION_LIMIT + 1, SESSION_LIMIT - 1);
}

static int update(int dir, struct session *s, size_t number, bool keep_note, const char *project,
                  struct save_effect *effect, struct removal *removed)
{
    struct history *h = malloc(sizeof *h);
    if (!h)
        return -1;
    /* Removing everything decodes the file only to count entries, so it also
     * clears damaged history. The file must still pass the private checks. */
    bool all = !s && !project && !number;
    int kept = 0, result;
    h->count = 0;
    if (all) {
        int fd = private_file(dir, FILE_NAME, O_RDONLY);
        result = fd >= 0 ? finish(fd, 0) : errno == ENOENT ? 0 : -1;
        if (!result && load(dir, h)) {
            removed->unreadable = true;
            failure = BY_ERRNO; /* A later error has its own cause. */
        }
    } else {
        result = load(dir, h);
    }
    /* Resolve only after locking and loading. A failed lookup must never
     * reach the explicit zero that represents --all. */
    if (!result && project) {
        number = history_project(h, project);
        if (!number)
            result = 1;
        else if (number > SESSION_LIMIT)
            result = HISTORY_AMBIGUOUS;
    }
    if (result == 0) {
        if (s) {
            size_t i = 0;
            while (i < h->count && strcmp(h->items[i].root, s->root))
                i++;
            /* The matching entry may move or be evicted during insertion. */
            if (keep_note && i < h->count)
                strcpy(s->note, h->items[i].note);
            effect->nothing_kept = keep_note && i == h->count;
            effect->note_cleared = i < h->count && *h->items[i].note && !*s->note;
            effect->evicted = i == SESSION_LIMIT;
            if (effect->evicted) {
                strcpy(effect->dropped, dropped_name(h, s->root));
                i--;
            } else if (i == h->count)
                h->count++;
            memmove(h->items + 1, h->items, i * sizeof *s);
            h->items[0] = *s;
        } else if (number > h->count) {
            result = 1;
        } else {
            /* A leftover is a copy of the whole history, so it can hold the
             * note being removed. Erase copies first: a failure must leave the
             * entry listed instead of reporting it as gone. */
            kept = remove_temporaries(dir, &removed->leftovers);
            result = kept < 0 ? -1 : 0;
            if (number) {
                removed->count = 1;
                strcpy(removed->name, session_name(h, number - 1));
                memmove(h->items + number - 1, h->items + number,
                        (h->count - number) * sizeof *h->items);
                h->count--;
            } else {
                removed->count = h->count;
                h->count = 0;
            }
        }
        if (!result)
            result = replace(dir, h);
    }
    int saved = errno;
    free(h);
    errno = saved;
    return !result && kept ? HISTORY_LEFTOVERS : result;
}

/* Wait at most LOCK_WAIT_SECONDS for another writer, whose lock stays in place.
 * Polling avoids a signal timer around a blocking request. */
static int lock_writer(int fd)
{
    struct flock lock = {.l_type = F_WRLCK, .l_whence = SEEK_SET};
    const struct timespec interval = {.tv_nsec = 10 * 1000 * 1000};
    struct timespec start, now;
    if (clock_gettime(CLOCK_MONOTONIC, &start))
        return -1;
    while (fcntl(fd, F_SETLK, &lock)) {
        if (errno != EACCES && errno != EAGAIN && errno != EINTR) {
            if (locks_unsupported(errno))
                failure = NO_LOCKS;
            return -1;
        }
        if (clock_gettime(CLOCK_MONOTONIC, &now))
            return -1;
        time_t elapsed = now.tv_sec - start.tv_sec;
        if (elapsed > LOCK_WAIT_SECONDS ||
            (elapsed == LOCK_WAIT_SECONDS && now.tv_nsec >= start.tv_nsec))
            return HISTORY_BUSY;
        /* An early wake only shortens one interval. */
        nanosleep(&interval, NULL);
    }
    return 0;
}

/* Lock a stable inode across the entire read-modify-rename transaction. */
static int change(struct session *s, size_t number, bool keep_note, const char *project,
                  struct save_effect *effect, struct removal *removed)
{
    int dir = state_directory(s ? s->root : NULL);
    if (dir < 0) {
        if (s || errno != ENOENT)
            return -1;
        return number || project ? 1 : 0;
    }
    int fd = private_file(dir, ".lock", O_RDWR | O_CREAT);
    if (fd < 0)
        return finish(dir, -1);
    int result = lock_writer(fd);
    if (!result)
        result = update(dir, s, number, keep_note, project, effect, removed);
    return finish(dir, finish(fd, result));
}

int history_save(struct session *s, bool keep_note, struct save_effect *effect)
{
    *effect = (struct save_effect){0};
    if (!valid(s)) {
        failure = BY_ERRNO;
        return error(EINVAL);
    }
    return change(s, 0, keep_note, NULL, effect, NULL);
}

int history_forget(size_t number, struct removal *removed)
{
    *removed = (struct removal){0};
    return change(NULL, number, false, NULL, NULL, removed);
}

int history_forget_project(const char *project, struct removal *removed)
{
    *removed = (struct removal){0};
    if (!project || !*project)
        return error(EINVAL);
    return change(NULL, 0, false, project, NULL, removed);
}
