#ifndef JARVIS_SHELF_H
#define JARVIS_SHELF_H

/* What .idea/shelf, where a JetBrains IDE usually shelves changes, holds. */
enum shelf {
    SHELF_NONE,      /* No folder, or no patch in it. */
    SHELF_PATCHES,
    SHELF_UNSEARCHED /* A folder is unreadable or a limit was reached before a patch. */
};
/* Look below the top of a worktree, given as dirfd or, if that is negative, as root.
 * Follows no link and reads no file. Runs no Git. */
enum shelf shelved_patches(int dirfd, const char *root);

#endif
