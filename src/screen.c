#define _XOPEN_SOURCE 700
#include "screen.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <wchar.h>
#include <wctype.h>

void paint(const struct screen *v, enum style style)
{
    static const char *const codes[] = {"0", "1;36", "1", "90", "32", "1;33", "1;35"};
    if (v->color)
        printf("\033[%sm", codes[style]);
}

void dimensions(struct screen *v)
{
    struct winsize size = {0};
    if (isatty(STDOUT_FILENO))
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

/* Clip user-controlled text by terminal cell width, never inside a character. */
void field(const char *p, int width, bool pad)
{
    mbstate_t state = {0};
    while (*p && width > 0) {
        wchar_t wc;
        size_t n = mbrtowc(&wc, p, MB_CUR_MAX, &state);
        bool invalid = n == (size_t)-1 || n == (size_t)-2;
        if (invalid) {
            n = 1;
            memset(&state, 0, sizeof state);
        }
        int cells = invalid ? -1 : wcwidth(wc);
        if (cells <= 0 || !iswprint(wc)) {
            cells = 1;
            invalid = true;
        }
        if (cells > width || (cells == width && p[n])) {
            putchar('~');
            width--;
            break;
        }
        if (invalid)
            putchar('?');
        else
            fwrite(p, 1, n, stdout);
        width -= cells;
        p += n;
    }
    if (pad && width > 0)
        printf("%*s", width, "");
}

void label(const struct screen *v, const char *text)
{
    paint(v, ACCENT);
    printf("  %-10s", text);
    paint(v, NORMAL);
}
