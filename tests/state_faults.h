/* Force-included into the j-state-faults test build. Each wrapper calls the real
 * function, then applies one fault or records one event chosen by the test. */
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE /* O_PATH, as in the production build of store.c */
#endif
#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static inline int fault_setting(const char *name, const char *file)
{
    const char *value = getenv(name);
    return value && !strcmp(value, file);
}

static inline void fault_event(const char *event, const char *detail)
{
    const char *path = getenv("FAULT_LOG");
    FILE *log = path ? fopen(path, "a") : NULL;
    if (log) {
        fprintf(log, "%s %s\n", event, detail);
        fclose(log);
    }
}

/* FAULT_READ names a file whose first read fails with EIO. */
static int fault_read_fd = -1;

/* Complete another writer's commit after the reader opens the old file and
 * before it can inspect it. FILE.next replaces FILE, or FILE disappears.
 * FAULT_REOPEN refuses to reopen a searched directory for reading. */
static inline int fault_openat(int dir, const char *name, int flags, ...)
{
    va_list args;
    va_start(args, flags);
    int mode = flags & O_CREAT ? va_arg(args, int) : 0;
    va_end(args);
    if (!strcmp(name, ".") && fault_setting("FAULT_REOPEN", "EMFILE")) {
        errno = EMFILE;
        return -1;
    }
    int fd = openat(dir, name, flags, mode);
    if (fd >= 0 && fault_setting("FAULT_READ", name))
        fault_read_fd = fd;
    if (fd >= 0 && fault_setting("FAULT_REPLACE", name)) {
        char next[64];
        snprintf(next, sizeof next, "%s.next", name);
        if (renameat(dir, next, dir, name))
            abort();
    } else if (fd >= 0 && fault_setting("FAULT_UNLINK", name) && unlinkat(dir, name, 0))
        abort();
    return fd;
}

static inline ssize_t fault_read(int fd, void *data, size_t size)
{
    if (fd == fault_read_fd) {
        fault_read_fd = -1;
        errno = EIO;
        return -1;
    }
    return read(fd, data, size);
}

/* FAULT_KILL stops the process just before the first call of that name. */
static inline void fault_kill(const char *call)
{
    if (fault_setting("FAULT_KILL", call))
        raise(SIGKILL);
}

/* FAULT_LOCK names the errno returned for every request to set a record lock. */
static inline int fault_fcntl(int fd, int command, ...)
{
    va_list args;
    va_start(args, command);
    int rc;
    if (command == F_SETLK || command == F_SETLKW || command == F_GETLK) {
        struct flock *lock = va_arg(args, struct flock *);
        int code = fault_setting("FAULT_LOCK", "ENOLCK") ? ENOLCK :
                   fault_setting("FAULT_LOCK", "ENOTSUP") ? ENOTSUP :
                   fault_setting("FAULT_LOCK", "EOPNOTSUPP") ? EOPNOTSUPP :
                   fault_setting("FAULT_LOCK", "EINVAL") ? EINVAL :
                   fault_setting("FAULT_LOCK", "EIO") ? EIO : 0;
        rc = code ? -1 : fcntl(fd, command, lock);
        if (code)
            errno = code;
    } else if (command == F_GETFD || command == F_GETFL)
        rc = fcntl(fd, command);
    else
        rc = fcntl(fd, command, va_arg(args, int));
    va_end(args);
    return rc;
}

/* FAULT_SYNC names the errno returned for directories. EINTR occurs once. */
static inline int fault_fsync(int fd)
{
    fault_kill("fsync");
    static int interrupted;
    struct stat st;
    if (fstat(fd, &st))
        return -1;
    char inode[32];
    snprintf(inode, sizeof inode, "%llu", (unsigned long long)st.st_ino);
    fault_event(S_ISDIR(st.st_mode) ? "sync-directory" : "sync-file", inode);
    if (S_ISDIR(st.st_mode)) {
        int code = fault_setting("FAULT_SYNC", "EIO") ? EIO :
                   fault_setting("FAULT_SYNC", "ENOSPC") ? ENOSPC :
                   fault_setting("FAULT_SYNC", "EINVAL") ? EINVAL :
                   fault_setting("FAULT_SYNC", "ENOTSUP") ? ENOTSUP :
                   fault_setting("FAULT_SYNC", "EINTR") && !interrupted++ ? EINTR : 0;
        if (code) {
            errno = code;
            return -1;
        }
    }
    return fsync(fd);
}

static inline int fault_renameat(int from, const char *old, int to, const char *name)
{
    fault_kill("rename");
    int rc = renameat(from, old, to, name);
    if (!rc)
        fault_event("rename", name);
    return rc;
}

/* FAULT_KEEP names one entry that cannot be removed. */
static inline int fault_unlinkat(int dir, const char *name, int flags)
{
    if (fault_setting("FAULT_KEEP", name)) {
        errno = EACCES;
        return -1;
    }
    int rc = unlinkat(dir, name, flags);
    if (!rc)
        fault_event("unlink", name);
    return rc;
}

/* FAULT_DTYPE logs the lookups of directory entries. With "unknown" it also
 * hides the entry types, as some file systems do. */
static inline struct dirent *fault_readdir(DIR *stream)
{
    struct dirent *entry = readdir(stream);
    if (!entry || !getenv("FAULT_DTYPE"))
        return entry;
#ifdef DT_UNKNOWN
    if (fault_setting("FAULT_DTYPE", "unknown"))
        entry->d_type = DT_UNKNOWN;
    if (entry->d_type != DT_UNKNOWN)
        return entry;
#endif
    fault_event("unknown", entry->d_name);
    return entry;
}

static inline int fault_fstatat(int dir, const char *name, struct stat *st, int flags)
{
    if (getenv("FAULT_DTYPE"))
        fault_event("lookup", name);
    return fstatat(dir, name, st, flags);
}

#define readdir fault_readdir
#define fstatat fault_fstatat
#define openat fault_openat
#define read(fd, data, size) fault_read(fd, data, size)
#define fcntl fault_fcntl
#define fsync fault_fsync
#define renameat fault_renameat
#define unlinkat fault_unlinkat
