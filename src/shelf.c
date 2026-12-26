#define _POSIX_C_SOURCE 200809L
#include "shelf.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

/* The IDE keeps patches one or two levels down. */
enum { SHELF_DEPTH = 8, SHELF_ENTRIES = 2000 };

/* A missing entry, a file or a link holds nothing to search. Any other failure hides
 * what is there. */
static int open_folder(int parent, const char *name, bool *complete)
{
    int fd = openat(parent, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0 && errno != ENOENT && errno != ENOTDIR && errno != ELOOP)
        *complete = false;
    return fd;
}

/* Whether a regular file named *.patch is below fd, which this closes. */
static bool holds_patch(int fd, int depth, int *left, bool *complete)
{
    DIR *stream = fdopendir(fd);
    if (!stream) {
        close(fd);
        *complete = false;
        return false;
    }
    bool found = false;
    while (!found) {
        errno = 0;
        struct dirent *item = readdir(stream);
        if (!item) {
            if (errno)
                *complete = false;
            break;
        }
        const char *name = item->d_name;
        if (!strcmp(name, ".") || !strcmp(name, ".."))
            continue;
        if (!*left) {
            *complete = false;
            break;
        }
        --*left;
        struct stat st;
        if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW)) {
            if (errno != ENOENT)
                *complete = false;
        } else if (S_ISREG(st.st_mode)) {
            size_t n = strlen(name);
            found = n >= 6 && !strcmp(name + n - 6, ".patch");
        } else if (S_ISDIR(st.st_mode)) {
            if (depth == SHELF_DEPTH) {
                *complete = false;
                continue;
            }
            int below = open_folder(fd, name, complete);
            found = below >= 0 && holds_patch(below, depth + 1, left, complete);
        }
    }
    closedir(stream);
    return found;
}

enum shelf shelved_patches(int dirfd, const char *root)
{
    int top = dirfd >= 0 ? dirfd : open(root, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (top < 0)
        return SHELF_UNSEARCHED;
    bool complete = true, found = false;
    int idea = open_folder(top, ".idea", &complete);
    if (top != dirfd)
        close(top);
    if (idea >= 0) {
        int shelf = open_folder(idea, "shelf", &complete), left = SHELF_ENTRIES;
        close(idea);
        found = shelf >= 0 && holds_patch(shelf, 1, &left, &complete);
    }
    return found ? SHELF_PATCHES : complete ? SHELF_NONE : SHELF_UNSEARCHED;
}
