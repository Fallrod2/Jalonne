/* Test-only build of project traversal with one injected filesystem failure.
 * FAULT_CALL, FAULT_NAME and FAULT_ERRNO select the call that fails. */
#define _XOPEN_SOURCE 700

#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int fault(const char *call, const char *name)
{
    const char *want = getenv("FAULT_CALL"), *entry = getenv("FAULT_NAME");
    const char *code = getenv("FAULT_ERRNO");
    if (!want || !entry || !code || strcmp(call, want) || strcmp(name, entry))
        return 0;
    errno = atoi(code);
    return 1;
}

static int fault_fstatat(int fd, const char *name, struct stat *st, int flags)
{
    return fault("fstatat", name) ? -1 : fstatat(fd, name, st, flags);
}

static int fault_openat(int fd, const char *name, int flags)
{
    return fault("openat", name) ? -1 : openat(fd, name, flags);
}

#define fstatat(fd, name, st, flags) fault_fstatat(fd, name, st, flags)
#define openat(fd, name, flags) fault_openat(fd, name, flags)
#include "../src/projects.c"
