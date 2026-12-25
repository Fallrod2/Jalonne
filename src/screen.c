#define _XOPEN_SOURCE 700
#include "screen.h"
#include "terminal.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <wchar.h>
#include <wctype.h>

void paint(const struct screen *v, enum style style)
{
    /* Reset first. Otherwise the previous color or weight carries over. Text
     * that matters keeps the terminal's own colors, readable on any background:
     * alerts are bold and the selected row is in reverse video. */
    static const char *const codes[] = {
        "0", "0;1", "0;1", "0;90", "0", "0;1", "0;1", "0;1;7",
        "0;32", "0;1;33", "0;1;35"
    };
    if (v->color)
        printf("\033[%sm", codes[style]);
}

/* No screen limits a file or a pipe, and nobody can widen it later. */
static bool whole;

void dimensions(struct screen *v)
{
    struct winsize size = {0};
    whole = !isatty(STDOUT_FILENO);
    if (!whole)
        ioctl(STDOUT_FILENO, TIOCGWINSZ, &size);
    v->width = size.ws_col ? size.ws_col : 80;
    v->rows = size.ws_row ? size.ws_row : 24;
    if (v->width > 92)
        v->width = 92;
}

void rule(const struct screen *v)
{
    paint(v, MUTED);
    for (int i = 0; i < v->width - 1; i++)
        fputs(v->utf8 ? "─" : "-", stdout);
    paint(v, NORMAL);
    putchar('\n');
}

void place_cursor(int row, int column)
{
    printf("\033[%d;%dH", row, column);
}

/* Marks that may follow a base without taking a cell. An explicit list keeps
 * zero-width format characters, including bidi controls and joiners, visible as '?'. */
static bool combining(wchar_t wc)
{
    static const struct { unsigned long first, last; } marks[] = {
        {0x0300, 0x034e}, {0x0350, 0x036f}, {0x0483, 0x0489}, {0x0591, 0x05c7},
        {0x0610, 0x061a}, {0x064b, 0x065f}, {0x0670, 0x0670}, {0x06d6, 0x06dc},
        {0x06df, 0x06e4}, {0x06e7, 0x06e8}, {0x06ea, 0x06ed}, {0x0900, 0x0eff},
        {0x0f00, 0x0fff}, {0x1000, 0x109f}, {0x1161, 0x11ff}, {0x17b6, 0x17dd},
        {0x1ab0, 0x1aff}, {0x1dc0, 0x1dff}, {0x20d0, 0x20ff}, {0x302a, 0x302f},
        {0x3099, 0x309a}, {0xd7b0, 0xd7fb}, {0xfe00, 0xfe0f}, {0xfe20, 0xfe2f},
        {0xe0100, 0xe01ef}};
    for (size_t i = 0; i < sizeof marks / sizeof *marks; i++)
        if ((unsigned long)wc >= marks[i].first && (unsigned long)wc <= marks[i].last)
            return wcwidth(wc) == 0 && iswprint(wc);
    return false;
}

size_t glyph(const char *p, int *cells, bool *unsafe)
{
    mbstate_t state = {0};
    wchar_t wc;
    size_t n = mbrtowc(&wc, p, MB_CUR_MAX, &state);
    *unsafe = n == (size_t)-1 || n == (size_t)-2;
    if (*unsafe)
        n = 1;
    *cells = *unsafe ? -1 : wcwidth(wc);
    if (*cells <= 0 || !iswprint(wc)) {
        *cells = 1;
        *unsafe = true;
    }
    if (*unsafe || wc == L'/')
        return n;
    bool narrow = *cells == 1;
    for (;;) {
        memset(&state, 0, sizeof state);
        wchar_t mark;
        size_t m = mbrtowc(&mark, p + n, MB_CUR_MAX, &state);
        if (m == 0 || m == (size_t)-1 || m == (size_t)-2 || !combining(mark))
            return n;
        /* Emoji presentation may widen its base. Reserve the larger width. */
        if (mark == 0xfe0f && narrow)
            *cells = 2;
        n += m;
    }
}

/* Clip user-controlled text by terminal cell width, never inside a character. */
void field(const char *p, int width, bool pad)
{
    while (*p && (whole || width > 0)) {
        int cells;
        bool unsafe;
        size_t n = glyph(p, &cells, &unsafe);
        if (!whole && (cells > width || (cells == width && p[n]))) {
            putchar('~');
            width--;
            break;
        }
        if (unsafe)
            putchar('?');
        else
            fwrite(p, 1, n, stdout);
        width -= cells;
        p += n;
    }
    if (pad && width > 0)
        printf("%*s", width, "");
}

#define TEXT_LIMIT sizeof(((struct session *)0)->root)

/* Copy text as field() would show it. The output is never longer than the input. */
static void printable(char *out, const char *p)
{
    while (*p) {
        int cells;
        bool unsafe;
        size_t n = glyph(p, &cells, &unsafe);
        if (unsafe)
            *out++ = '?';
        else {
            memcpy(out, p, n);
            out += n;
        }
        p += n;
    }
    *out = 0;
}

static int text_width(const char *p)
{
    int total = 0;
    while (*p) {
        int cells;
        bool unsafe;
        p += glyph(p, &cells, &unsafe);
        total += cells;
    }
    return total;
}

/* Return the longest suffix that fits, always stopping at a glyph boundary. */
static const char *fitting_tail(const char *p, int width, int total)
{
    while (*p && total > width) {
        int cells;
        bool unsafe;
        p += glyph(p, &cells, &unsafe);
        total -= cells;
    }
    return p;
}

/* Keep head cells from the start, then '~' and as much of the end as fits. */
static void elide(char *out, const char *p, int head, int width)
{
    const char *tail = p;
    int cells, used = 0;
    bool unsafe;
    while (*tail) {
        size_t n = glyph(tail, &cells, &unsafe);
        if (used + cells > head)
            break;
        memcpy(out, tail, n);
        out += n;
        tail += n;
        used += cells;
    }
    *out++ = '~';
    strcpy(out, fitting_tail(tail, width - 1 - used, text_width(tail)));
}

/* Clip from the left, so that the end of a path stays readable. */
void tail_field(const char *p, int width)
{
    if (width <= 0)
        return;
    /* Committed paths can exceed the saved project name buffer. */
    int total = text_width(p);
    if (total > width) {
        putchar('~');
        width--;
        p = fitting_tail(p, width, total);
    }
    field(p, width, false);
}

static const char *last_component(const char *path)
{
    const char *p = strrchr(path, '/');
    return p && p[1] ? p + 1 : path;
}

/* Extend the last component until no other saved path ends the same way. */
static const char *distinct_suffix(char (*paths)[TEXT_LIMIT], size_t count, size_t self)
{
    const char *path = paths[self], *start = last_component(path);
    for (;;) {
        size_t length = strlen(start), i;
        for (i = 0; i < count; i++) {
            size_t other = strlen(paths[i]);
            if (i != self && other >= length && !strcmp(paths[i] + other - length, start) &&
                (other == length || paths[i][other - length - 1] == '/'))
                break;
        }
        if (i == count || start == path)
            return start;
        start--;
        while (start > path && start[-1] != '/')
            start--;
    }
}

/* Candidate n of a shortened suffix: split around '~', then later windows. */
static bool shorten(char *out, const char *suffix, int n, int width)
{
    if (n < width) {
        /* Prefer keeping the folder name and its separator whole. */
        const char *slash = strrchr(suffix, '/');
        int head = slash ? width - 1 - text_width(slash) : 0;
        if (head < 1)
            head = width / 2;
        elide(out, suffix, n ? (n <= head ? n - 1 : n) : head, width);
        return true;
    }
    for (int skip = n - width; skip >= 0 && *suffix; skip--) {
        int cells;
        bool unsafe;
        suffix += glyph(suffix, &cells, &unsafe);
    }
    if (!*suffix)
        return false;
    *out = '~';
    strcpy(out + 1, suffix);
    return true;
}

/* What field() shows of a candidate, used to compare two clipped labels. */
static void clip(char *out, const char *p, int width)
{
    while (*p && width > 0) {
        int cells;
        bool unsafe;
        size_t n = glyph(p, &cells, &unsafe);
        if (cells > width || (cells == width && p[n])) {
            *out++ = '~';
            break;
        }
        memcpy(out, p, n);
        out += n;
        p += n;
        width -= cells;
    }
    *out = 0;
}

/* A project's folder name, or enough of its path to tell equal names apart. */
void project_field(const struct history *h, const char *root, int width, bool pad)
{
    char (*paths)[TEXT_LIMIT] = width > 0 ? malloc((h->count + 1) * sizeof *paths) : NULL;
    if (!paths) {
        field(last_component(root), width, pad);
        return;
    }
    /* Only saved projects with the same folder name need comparing. */
    size_t count = 1;
    printable(paths[0], root);
    const char *name = last_component(paths[0]);
    for (size_t i = 0; i < h->count; i++) {
        printable(paths[count], h->items[i].root);
        if (strcmp(h->items[i].root, root) && !strcmp(last_component(paths[count]), name))
            count++;
    }
    const char *suffixes[SESSION_LIMIT + 1];
    for (size_t i = 0; i < count; i++)
        suffixes[i] = distinct_suffix(paths, count, i);
    const char *suffix = suffixes[0];
    if (whole || suffix == name || text_width(suffix) <= width) {
        field(suffix, width, pad);
        free(paths);
        return;
    }
    char best[TEXT_LIMIT + 2], candidate[TEXT_LIMIT + 2], mine[TEXT_LIMIT + 2];
    char theirs[TEXT_LIMIT + 2], other[TEXT_LIMIT + 2];
    shorten(best, suffix, 0, width);
    /* A folder name has at most 255 bytes, which bounds the useful windows. */
    for (int n = 0; n < width + 256 && shorten(candidate, suffix, n, width); n++) {
        clip(mine, candidate, width);
        size_t i;
        for (i = 1; i < count; i++) {
            if (!shorten(other, suffixes[i], n, width))
                continue;
            clip(theirs, other, width);
            if (!strcmp(mine, theirs))
                break;
        }
        if (i == count) {
            strcpy(best, candidate);
            break;
        }
    }
    field(best, width, pad);
    free(paths);
}

void label(const struct screen *v, const char *text)
{
    paint(v, ACCENT);
    printf("  %-10s", text);
    paint(v, NORMAL);
}

size_t scroll(size_t first, int key, size_t room, size_t total)
{
    bool more = total - first > room;
    switch (key) {
    case 'j':
        return more ? first + room : first;
    case 'k':
        return first > room ? first - room : 0;
    case KEY_DOWN:
        return first + more;
    case KEY_UP:
        return first - (first > 0);
    default:
        return first;
    }
}
