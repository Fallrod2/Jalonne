#include "names.h"
#include <string.h>

/* U+00C0 to U+017F split into a base letter and a mark, which is U+0300 plus
 * the character below it minus '0'. A space means that no such split exists. */
static const char bases[] =
    "AAAAAA CEEEEIIII NOOOOO  UUUUY  aaaaaa ceeeeiiii nooooo  uuuuy y"
    "AaAaAaCcCcCcCcDd  EeEeEeEeEeGgGgGgGgHh  IiIiIiIiI   JjKk LlLlLl "
    "   NnNnNn   OoOoOo  RrRrRrSsSsSsSsTtTt  UuUuUuUuUuUuWwYyYZzZzZz ";
static const char marks[] =
    "01238: W01280128 301238  01281  01238: W01280128 301238  01281 8"
    "4466XX112277<<<<  446677XX<<226677WW22  334466XX7   22WW 11WW<< "
    "   11WW<<   4466;;  11WW<<1122WW<<WW<<  334466::;;XX222281177<< ";

/* A two-byte UTF-8 character, or 0. The final NUL is not a second byte. */
static unsigned wide(const char *s)
{
    const unsigned char *u = (const unsigned char *)s;
    return *u >= 0xc2 && *u <= 0xdf && (u[1] & 0xc0) == 0x80 ?
               (*u & 0x1fu) << 6 | (u[1] & 0x3fu) : 0;
}

unsigned name_unit(const char **s, bool either)
{
    unsigned c = (unsigned char)**s;
    if (!c)
        return 0;
    ++*s;
    if (!either)
        return c;
    if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')) {
        unsigned mark = wide(*s);
        if (mark < 0x300 || mark > 0x36f)
            return c;
        *s += 2;
        return c << 16 | mark;
    }
    unsigned letter = wide(*s - 1);
    if (letter < 0xc0 || letter > 0x17f || bases[letter - 0xc0] == ' ')
        return c;
    ++*s;
    return (unsigned)bases[letter - 0xc0] << 16 | (0x300u + (unsigned)(marks[letter - 0xc0] - '0'));
}

bool same_name(const char *a, const char *b, bool either)
{
    unsigned x, y;
    do {
        x = name_unit(&a, either);
        y = name_unit(&b, either);
    } while (x && x == y);
    return x == y;
}

static int lower(char c)
{
    return c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c;
}

bool case_variant(const char *a, const char *b)
{
    bool differs = false;
    for (; *a && lower(*a) == lower(*b); a++, b++)
        differs |= *a != *b;
    return differs && !*a && !*b;
}

const char *name_suffix(const char *path, const char *query)
{
    if (*query == '/')
        return path;
    size_t slashes = 1;
    for (const char *q = query; *q; q++)
        slashes += *q == '/';
    for (const char *p = path + strlen(path); p > path;)
        if (*--p == '/' && !--slashes)
            return p + 1;
    return NULL;
}

const char *last_component(const char *path)
{
    const char *p = strrchr(path, '/');
    return p && p[1] ? p + 1 : path;
}

const char *distinct_suffix(const char *const paths[], size_t count, size_t self)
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
