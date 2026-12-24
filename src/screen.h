#ifndef JARVIS_SCREEN_H
#define JARVIS_SCREEN_H

#include "store.h"
#include <stdbool.h>
#include <stddef.h>

struct screen {
    bool color, interactive, utf8;
    int width, rows;
    size_t selected;
};

enum style {
    NORMAL, ACCENT, TITLE, MUTED, GOOD, REVIEW, UNKNOWN_STYLE, SELECTED,
    /* Only for the sweep bar, whose counts are written above it. */
    BAR_GOOD, BAR_REVIEW, BAR_UNKNOWN
};

void paint(const struct screen *v, enum style style);
void dimensions(struct screen *v);
void rule(const struct screen *v);
/* End an interactive frame with the hidden cursor on this cell, from 1. Braille
 * displays, speech tools and magnifiers can follow it. */
void place_cursor(int row, int column);
/* Return the bytes of one printable character and its marks, with their width.
 * An unsafe or unattached character is one byte sequence to show as '?'. */
size_t glyph(const char *p, int *cells, bool *unsafe);
/* Clip to width in a terminal. A file or a pipe gets the whole text. */
void field(const char *p, int width, bool pad);
void tail_field(const char *p, int width);
/* Name the project at root, saved or not, apart from saved projects in h. */
void project_field(const struct history *h, const char *root, int width, bool pad);
void label(const struct screen *v, const char *text);
/* First row of a view of room rows after a key: j and k turn a page, an arrow
 * moves one row. Many terminals send several arrows for one wheel notch. */
size_t scroll(size_t first, int key, size_t room, size_t total);

#endif
