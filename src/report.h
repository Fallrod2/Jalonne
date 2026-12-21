#ifndef JARVIS_REPORT_H
#define JARVIS_REPORT_H

#include <stdbool.h>
#include <stddef.h>

enum state { PASS, FAIL, WARNING, SKIPPED, UNKNOWN };
struct report {
    bool json;
    int code;
    int count;
};
void report_bytes(const char *s, bool json);
void begin(struct report *r);
void check(struct report *r, const char *id, enum state state, const char *detail);
void check_at(struct report *r, const char *id, enum state state, const char *detail, size_t line);
int end(struct report *r);

#endif
