/* Force-included into the j-link-owners test build. An unprivileged test cannot
 * create files owned by root or by a third account, so TEST_OWNERS, a list of
 * inode:uid pairs, changes the owner that fstat and fstatat report. */
#if defined(__linux__) && !defined(_GNU_SOURCE)
#define _GNU_SOURCE
#endif
#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L

#include <fcntl.h>
#include <stdlib.h>
#include <sys/stat.h>

static inline void test_owner(struct stat *st)
{
    const char *p = getenv("TEST_OWNERS");
    while (p && *p) {
        char *end;
        unsigned long long inode = strtoull(p, &end, 10);
        if (*end != ':')
            abort();
        unsigned long uid = strtoul(end + 1, &end, 10);
        if (inode == (unsigned long long)st->st_ino)
            st->st_uid = (uid_t)uid;
        p = *end ? end + 1 : end;
    }
}

static inline int test_fstat(int fd, struct stat *st)
{
    int rc = fstat(fd, st);
    if (!rc)
        test_owner(st);
    return rc;
}

static inline int test_fstatat(int dir, const char *name, struct stat *st, int flags)
{
    int rc = fstatat(dir, name, st, flags);
    if (!rc)
        test_owner(st);
    return rc;
}

#define fstat(fd, st) test_fstat(fd, st)
#define fstatat(dir, name, st, flags) test_fstatat(dir, name, st, flags)
