/* Stand-in for a volume that ignores letter case, for tests/ignore_case.py on Linux.
 * This LD_PRELOAD library lets each path component below $CASEFOLD_ROOT open an existing
 * entry that differs only in ASCII letter case, or in the case or the stored form of an
 * e with an acute accent. It models lookups only, not APFS or HFS+.
 * cc -shared -fPIC -o casefold.so tests/casefold.c */
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#define REAL(name) __typeof__(&name) real = (__typeof__(&name))dlsym(RTLD_NEXT, #name)

/* Copy a name with small letters. Every e with an acute accent becomes byte 1. */
static void key(const char *name, char *out)
{
    for (; *name; name++) {
        if (!strncmp(name, "\xc3\xa9", 2) || !strncmp(name, "\xc3\x89", 2)) {
            *out++ = 1;
            name++;
        } else if ((*name == 'e' || *name == 'E') && !strncmp(name + 1, "\xcc\x81", 2)) {
            *out++ = 1;
            name += 2;
        } else
            *out++ = *name >= 'A' && *name <= 'Z' ? (char)(*name + 32) : *name;
    }
    *out = 0;
}

static int same_entry(const char *a, const char *b)
{
    char x[NAME_MAX + 1], y[NAME_MAX + 1];
    if (strlen(a) > NAME_MAX || strlen(b) > NAME_MAX)
        return 0;
    key(a, x);
    key(b, y);
    return !strcmp(x, y);
}

/* Absolute form of path with every existing component in its stored case. With keep, the
 * last component stays as typed. Returns path itself when it is outside the root. */
static const char *fold(int at, const char *path, char *out, int keep)
{
    int (*exists)(int, const char *, int, int) =
        (int (*)(int, const char *, int, int))dlsym(RTLD_NEXT, "faccessat");
    DIR *(*list)(const char *) = (DIR *(*)(const char *))dlsym(RTLD_NEXT, "opendir");
    REAL(readlink);
    const char *root = getenv("CASEFOLD_ROOT");
    char base[PATH_MAX], work[2 * PATH_MAX];
    if (!root || !path || !*path)
        return path;
    int saved = errno;
    if (*path != '/') {
        char link[64] = "/proc/self/cwd";
        if (at != AT_FDCWD)
            snprintf(link, sizeof link, "/proc/self/fd/%d", at);
        ssize_t n = real(link, base, sizeof base - 1);
        if (n < 0) {
            errno = saved;
            return path;
        }
        base[n] = 0;
        snprintf(work, sizeof work, "%s/%s", base, path);
    } else
        snprintf(work, sizeof work, "%s", path);
    size_t r = strlen(root);
    if (strncmp(work, root, r) || (work[r] && work[r] != '/')) {
        errno = saved;
        return path;
    }
    strcpy(out, root);
    int changed = 0;
    char *save, *part = strtok_r(work + r, "/", &save);
    for (char *next; part; part = next) {
        next = strtok_r(NULL, "/", &save);
        size_t n = strlen(out);
        if (n + strlen(part) + 2 > PATH_MAX)
            break;
        out[n] = '/';
        strcpy(out + n + 1, part);
        if ((!next && keep) || !strcmp(part, ".") || !strcmp(part, "..") ||
            !exists(AT_FDCWD, out, F_OK, AT_SYMLINK_NOFOLLOW))
            continue;
        out[n] = 0;
        DIR *dir = list(out);
        out[n] = '/';
        for (struct dirent *entry; dir && (entry = readdir(dir));)
            if (same_entry(entry->d_name, part)) {
                strcpy(out + n + 1, entry->d_name);
                changed = 1;
                break;
            }
        if (dir)
            closedir(dir);
    }
    errno = saved;
    return changed ? out : path;
}
#define AT(fd, p) (*(p) == '/' ? AT_FDCWD : (fd))

/* Calls with one path. */
#define ONE(type, name, parameters, p, ...) \
    type name parameters \
    { \
        REAL(name); \
        char stored[PATH_MAX + 1]; \
        p = fold(AT_FDCWD, p, stored, 0); \
        return real(__VA_ARGS__); \
    }
ONE(int, lstat, (const char *restrict p, struct stat *restrict s), p, p, s)
ONE(int, stat, (const char *restrict p, struct stat *restrict s), p, p, s)
ONE(int, lstat64, (const char *restrict p, struct stat64 *restrict s), p, p, s)
ONE(int, stat64, (const char *restrict p, struct stat64 *restrict s), p, p, s)
ONE(int, access, (const char *p, int mode), p, p, mode)
ONE(int, chdir, (const char *p), p, p)
ONE(int, unlink, (const char *p), p, p)
ONE(int, rmdir, (const char *p), p, p)
ONE(int, mkdir, (const char *p, mode_t mode), p, p, mode)
ONE(ssize_t, readlink, (const char *restrict p, char *restrict to, size_t size), p, p, to, size)
ONE(DIR *, opendir, (const char *p), p, p)
ONE(FILE *, fopen, (const char *restrict p, const char *restrict mode), p, p, mode)
ONE(FILE *, fopen64, (const char *restrict p, const char *restrict mode), p, p, mode)

/* Calls relative to a directory. */
#define STATUS(name, type) \
    int name(int fd, const char *restrict p, type *restrict s, int flags) \
    { \
        REAL(name); \
        char stored[PATH_MAX + 1]; \
        p = fold(fd, p, stored, 0); \
        return real(AT(fd, p), p, s, flags); \
    }
STATUS(fstatat, struct stat)
STATUS(fstatat64, struct stat64)

static mode_t open_mode(int flags, va_list rest)
{
    return flags & (O_CREAT | O_TMPFILE) ? va_arg(rest, mode_t) : 0;
}

#define OPEN(name) \
    int name(const char *p, int flags, ...) \
    { \
        REAL(name); \
        char stored[PATH_MAX + 1]; \
        va_list rest; \
        va_start(rest, flags); \
        mode_t mode = open_mode(flags, rest); \
        va_end(rest); \
        return real(fold(AT_FDCWD, p, stored, 0), flags, mode); \
    }
OPEN(open)
OPEN(open64)

#define OPENAT(name) \
    int name(int fd, const char *p, int flags, ...) \
    { \
        REAL(name); \
        char stored[PATH_MAX + 1]; \
        va_list rest; \
        va_start(rest, flags); \
        mode_t mode = open_mode(flags, rest); \
        va_end(rest); \
        p = fold(fd, p, stored, 0); \
        return real(AT(fd, p), p, flags, mode); \
    }
OPENAT(openat)
OPENAT(openat64)

/* A new spelling of the same entry replaces the stored one. */
int rename(const char *from, const char *to)
{
    REAL(rename);
    char a[PATH_MAX + 1], b[PATH_MAX + 1], c[PATH_MAX + 1];
    struct stat x, y;
    from = fold(AT_FDCWD, from, a, 0);
    const char *there = fold(AT_FDCWD, to, b, 0);
    int same = !lstat(from, &x) && !lstat(there, &y) && x.st_ino == y.st_ino &&
               x.st_dev == y.st_dev;
    return real(from, same ? fold(AT_FDCWD, to, c, 1) : there);
}

/* The result has the stored spelling, as on macOS. */
char *realpath(const char *restrict p, char *restrict to)
{
    REAL(realpath);
    char stored[PATH_MAX + 1];
    return real(fold(AT_FDCWD, p, stored, 0), to);
}

/* The names that _FORTIFY_SOURCE uses. */
int __open_2(const char *p, int flags) { return open(p, flags); }
int __open64_2(const char *p, int flags) { return open64(p, flags); }
int __openat_2(int fd, const char *p, int flags) { return openat(fd, p, flags); }
int __openat64_2(int fd, const char *p, int flags) { return openat64(fd, p, flags); }
char *__realpath_chk(const char *p, char *to, size_t size)
{
    (void)size;
    return realpath(p, to);
}
ssize_t __readlink_chk(const char *p, char *to, size_t length, size_t size)
{
    return length > size ? -1 : readlink(p, to, length);
}
