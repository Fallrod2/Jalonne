#ifndef JARVIS_REPORT_H
#define JARVIS_REPORT_H

#include <stdbool.h>

enum state { PASS, FAIL, WARNING, SKIPPED, UNKNOWN };
struct report {
    bool json;
    int code;
    int count;
};
void begin(struct report *r);
void check(struct report *r, const char *id, enum state state, const char *detail);
int end(struct report *r);

#endif
