#ifndef JARVIS_LETTERS_H
#define JARVIS_LETTERS_H

#include <stddef.h>

/* Whether a file or folder has the name on disk that Git tracks, on a volume where
 * another letter case opens the same entry. */
enum letter_case {
    LETTERS_UNKNOWN = -1, /* A folder or a name could not be compared. */
    LETTERS_SAME,
    LETTERS_CHANGED       /* At least one was renamed by letter case only. */
};

/* Compare two spellings of one directory entry. They count as the same if they differ
 * only in the stored form of accents. */
enum letter_case compare_letters(const char *tracked, const char *present);

/* paths holds the whole index in its order, relative to the directory root, each path
 * ended by NUL. Call it only on a volume that ignores letter case. Each folder with a
 * tracked path is read once, up to fixed limits, and links are never followed. Stops
 * at the first renamed entry. */
enum letter_case tracked_letters(const char *paths, size_t length, int root);

#endif
