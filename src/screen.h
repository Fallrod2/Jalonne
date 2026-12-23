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

enum style { NORMAL, ACCENT, TITLE, MUTED, GOOD, REVIEW, UNKNOWN_STYLE };

void paint(const struct screen *v, enum style style);
void dimensions(struct screen *v);
void rule(const struct screen *v);
void field(const char *p, int width, bool pad);
void tail_field(const char *p, int width);
void project_field(const struct history *h, size_t self, int width, bool pad);
void label(const struct screen *v, const char *text);

#endif
