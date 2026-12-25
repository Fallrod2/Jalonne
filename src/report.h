#ifndef JARVIS_REPORT_H
#define JARVIS_REPORT_H

#include <stdbool.h>
#include <stddef.h>

enum state { PASS, FAIL, WARNING, SKIPPED, UNKNOWN };
struct report {
    bool json;
    int code;
    int count;
    /* Receives checks instead of stdout when set. A null id marks follow-up
     * text for the previous check. Strings are unescaped and only valid during
     * the call. */
    void (*row)(struct report *r, enum state state, const char *id, const char *detail);
    bool show_paths;
    /* Writes optional members (JSON) or indented lines (text) for the next row. */
    void (*extra)(const void *data, bool json);
    const void *extra_data;
    const char *hint; /* Fixed text for the next row only, or NULL. */
    /* Leaves each JSON row open for add_hint until the next row or end. */
    bool follow;
    bool hinted; /* The open row has a hint. */
};
const char *state_name(enum state state);
void report_bytes(const char *s, bool json);
void begin(struct report *r);
void check(struct report *r, const char *id, enum state state, const char *detail);
void check_at(struct report *r, const char *id, enum state state, const char *detail, size_t line);
/* JSON only, with follow set: add a line to the hint of the last row. As in
 * hint, the text is fixed and needs no escape. */
void add_hint(struct report *r, const char *text);
int end(struct report *r);

#endif
