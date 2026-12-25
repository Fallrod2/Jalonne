#include "report.h"
#include <stdio.h>

/* Preserve arbitrary path bytes. JSON maps each byte to U+0000..U+00FF. */
void report_bytes(const char *s, bool json)
{
    if (json)
        putchar('"');
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
        if (*p < 32 || *p >= 127)
            printf(json ? "\\u%04x" : "\\x%02x", (unsigned)*p);
        else {
            if (*p == '\\' || *p == '"')
                putchar('\\');
            putchar(*p);
        }
    }
    if (json)
        putchar('"');
}

const char *state_name(enum state state)
{
    static const char *const labels[] = {"PASS", "FAIL", "WARNING", "SKIPPED", "UNKNOWN"};
    return labels[state];
}

void begin(struct report *r)
{
    if (r->json)
        fputs("{\"schema\":1,\"checks\":[", stdout);
    else
        puts("Jalonne | Submission receipt");
}

void add_hint(struct report *r, const char *text)
{
    printf("%s%s", r->hinted ? "\\n" : ",\"hint\":\"", text);
    r->hinted = true;
}

static void close_row(struct report *r)
{
    fputs(r->hinted ? "\"}" : "}", stdout);
    r->hinted = false;
}

void check(struct report *r, const char *id, enum state state, const char *detail)
{
    check_at(r, id, state, detail, 0);
}

void check_at(struct report *r, const char *id, enum state state, const char *detail, size_t line)
{
    if (state == UNKNOWN)
        r->code = 2;
    else if ((state == FAIL || state == WARNING) && !r->code)
        r->code = 1;
    if (r->row) {
        r->row(r, state, id, detail);
    } else if (r->json) {
        if (r->follow && r->count)
            close_row(r);
        printf("%s{\"id\":\"%s\",\"status\":\"%s\",\"detail\":",
               r->count ? "," : "", id, state_name(state));
        report_bytes(detail, true);
        if (line)
            printf(",\"line\":%zu", line);
        if (r->extra)
            r->extra(r->extra_data, true);
        if (r->hint)
            add_hint(r, r->hint);
        if (!r->follow)
            close_row(r);
    } else {
        printf("%-8s %-16s ", state_name(state), id);
        if (line)
            printf("line %-4zu ", line);
        report_bytes(detail, false);
        putchar('\n');
        if (r->extra)
            r->extra(r->extra_data, false);
        if (r->hint)
            printf("  hint: %s\n", r->hint);
    }
    r->hint = NULL;
    r->count++;
}

int end(struct report *r)
{
    if (r->json && r->follow && r->count)
        close_row(r);
    if (r->json)
        printf("],\"exit_code\":%d,\"academic_acceptance\":null}\n", r->code);
    else
        puts("Git evidence only. Academic acceptance remains unverified.");
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r->code;
}
