#define _XOPEN_SOURCE 700
#include "workspace.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wchar.h>
#include <wctype.h>

/* Preserve printable UTF-8 while keeping terminal controls out of reports. */
void write_string(const char *text, bool json)
{
    if (json)
        putchar('"');
    mbstate_t state = {0};
    for (const char *p = text; *p;) {
        wchar_t wc;
        size_t n = mbrtowc(&wc, p, MB_CUR_MAX, &state);
        if (n == (size_t)-1 || n == (size_t)-2) {
            memset(&state, 0, sizeof state);
            printf(json ? "\\u%04x" : "\\x%02x", (unsigned)(unsigned char)*p++);
            continue;
        }
        if (!iswprint(wc) || (wc >= 0x202a && wc <= 0x202e) ||
            (wc >= 0x2066 && wc <= 0x2069))
            printf("\\u%04x", (unsigned)wc);
        else {
            if (json && (*p == '"' || *p == '\\'))
                putchar('\\');
            fwrite(p, 1, n, stdout);
        }
        p += n;
    }
    if (json)
        putchar('"');
}

const char *project_name(const struct session *s)
{
    const char *p = strrchr(s->root, '/');
    return p && p[1] ? p + 1 : s->root;
}

void local_date(long long saved, char date[32])
{
    time_t when = (time_t)saved;
    struct tm tm;
    if (!localtime_r(&when, &tm) || !strftime(date, 32, "%Y-%m-%d %H:%M", &tm))
        strcpy(date, "unknown");
}

void session_json(const struct session *s, bool note)
{
    fputs("{\"root\":", stdout);
    write_string(s->root, true);
    fputs(",\"branch\":", stdout);
    write_string(s->branch, true);
    fputs(",\"head\":", stdout);
    write_string(s->head, true);
    if (note) {
        fputs(",\"note\":", stdout);
        write_string(s->note, true);
    }
    printf(",\"saved\":%lld,\"staged\":%d,\"modified\":%d,\"untracked\":%d}",
           s->saved, s->staged, s->modified, s->untracked);
}

void recent_json(const struct history *h)
{
    putchar('[');
    for (size_t i = 0; i < h->count; i++) {
        if (i)
            putchar(',');
        session_json(&h->items[i], false);
    }
    putchar(']');
}

static void revision(const struct session *s)
{
    write_string(*s->branch ? s->branch : "detached", false);
    printf("  %.10s", *s->head ? s->head : "unborn");
}

static void counts(const struct session *s)
{
    if (s->staged < 0)
        fputs("changes unknown", stdout);
    else if (!s->staged && !s->modified && !s->untracked)
        fputs("clean", stdout);
    else
        printf("%d staged  %d modified  %d untracked", s->staged, s->modified, s->untracked);
}

static void recent(const struct history *h, bool json)
{
    if (json) {
        fputs("{\"schema\":1,\"sessions\":", stdout);
        recent_json(h);
        puts("}");
    } else if (!h->count)
        puts("No saved projects. Run j pause in a Git worktree.");
    else {
        puts("RECENT PROJECTS   /   saved locally");
        for (size_t i = 0; i < h->count; i++) {
            const struct session *s = &h->items[i];
            char date[32];
            local_date(s->saved, date);
            printf("%2zu   %s   ", i + 1, date);
            write_string(s->root, false);
            fputs("\n                      ", stdout);
            revision(s);
            fputs("   ", stdout);
            counts(s);
            putchar('\n');
        }
        puts("\nOpen a saved note with j resume NUMBER");
    }
}

static int error_result(bool json, int code, const char *message)
{
    if (json) {
        fputs("{\"schema\":1,\"error\":", stdout);
        write_string(message, true);
        puts("}");
    } else
        fprintf(stderr, "j: %s\n", message);
    return code;
}

int show_session(const struct session *s, bool json, bool path_only)
{
    struct session now;
    struct output *o = malloc(sizeof *o);
    if (!o)
        return error_result(json, 2, "Out of memory.");
    bool available = !snapshot_at(&now, o, s->root) && !strcmp(now.root, s->root);
    free(o);
    bool changed = available && (strcmp(s->head, now.head) || strcmp(s->branch, now.branch));
    if (path_only) {
        if (!available)
            return error_result(false, 1, "Saved worktree unavailable.");
        for (const unsigned char *p = (const unsigned char *)s->root; *p; p++)
            if (*p < 32 || *p == 127)
                return error_result(false, 2, "Unsafe terminal path.");
        puts(s->root);
    } else if (json) {
        fputs("{\"schema\":1,\"session\":", stdout);
        session_json(s, true);
        fputs(",\"current\":", stdout);
        if (available)
            session_json(&now, false);
        else
            fputs("null", stdout);
        printf(",\"changed\":%s}\n", !available ? "null" : changed ? "true" : "false");
    } else {
        char date[32];
        local_date(s->saved, date);
        fputs("RESUME   /   ", stdout);
        write_string(s->root, false);
        printf("\nSaved    %s   ", date);
        revision(s);
        fputs("\n         ", stdout);
        counts(s);
        if (available) {
            fputs("\nNow      ", stdout);
            revision(&now);
            fputs("   ", stdout);
            counts(&now);
            if (changed)
                fputs("\nWarning  Branch or commit changed since pause.", stdout);
        } else
            fputs("\nWarning  Saved worktree unavailable.", stdout);
        if (*s->note) {
            fputs("\nNote     ", stdout);
            write_string(s->note, false);
        }
        putchar('\n');
    }
    return available ? 0 : 1;
}

static int pause_project(const char *note, bool json)
{
    struct session s;
    struct output *o = malloc(sizeof *o);
    if (!o)
        return error_result(json, 2, "Out of memory.");
    int rc = snapshot(&s, o);
    free(o);
    if (rc)
        return error_result(json, 2, "Run j pause in a trusted Git worktree.");
    strcpy(s.note, note);
    if (history_save(&s))
        return error_result(json, 2, "Cannot save private history. Check state permissions and format.");
    if (json) {
        fputs("{\"schema\":1,\"session\":", stdout);
        session_json(&s, true);
        puts("}");
    } else {
        fputs("Paused   ", stdout);
        write_string(project_name(&s), false);
        fputs("   ", stdout);
        revision(&s);
        fputs("\n         ", stdout);
        counts(&s);
        puts("\nContext saved locally. Files stay here. Run j resume to return.");
    }
    return 0;
}

int workspace(int argc, char **argv)
{
    bool pause = !strcmp(argv[0], "pause"), resume = !strcmp(argv[0], "resume");
    bool forget = !strcmp(argv[0], "forget"), json = false, path = false;
    const char *arg = NULL;
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j pause [NOTE] [--json]   Save context, up to 1024 bytes of notes\n"
             "j recent [--json]        List saved projects, newest first\n"
             "j resume [N] [--json | --path]   Inspect a saved project\n"
             "j forget N | --all       Remove saved context only");
        return 0;
    }
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--json") && !forget && !path && !json)
            json = true;
        else if (!strcmp(argv[i], "--path") && resume && !json && !path)
            path = true;
        else if (pause && !strcmp(argv[i], "--") && !arg && i + 2 == argc)
            arg = argv[++i];
        else if (!arg && (pause || resume || forget) &&
                 (argv[i][0] != '-' || (forget && !strcmp(argv[i], "--all"))))
            arg = argv[i];
        else
            goto usage;
    }
    if (pause) {
        if (arg && strlen(arg) >= sizeof ((struct session *)0)->note)
            goto usage;
        return pause_project(arg ? arg : "", json);
    }
    size_t number = 1;
    if (forget && !arg)
        goto usage;
    if (arg) {
        if (forget && !strcmp(arg, "--all"))
            number = 0;
        else {
            if (!*arg || strspn(arg, "0123456789") != strlen(arg))
                goto usage;
            number = strtoul(arg, NULL, 10);
            if (!number || number > SESSION_LIMIT)
                goto usage;
        }
    }
    if (forget) {
        if (history_forget(number))
            return error_result(false, 2, "Cannot remove entry. Check j recent and state permissions.");
        puts("Saved context removed. Worktrees are unchanged.");
        return 0;
    }
    struct history *h = malloc(sizeof *h);
    if (!h || history_load(h)) {
        free(h);
        return error_result(json, 2, "Cannot read private history. Check state permissions and format.");
    }
    int result = 0;
    if (!resume)
        recent(h, json);
    else if (number > h->count)
        result = error_result(json, 1, "No such saved project. Try j recent or j pause.");
    else
        result = show_session(&h->items[number - 1], json, path);
    free(h);
    return result;
usage:
    fputs("Invalid arguments. See j resume --help.\n", stderr);
    return 64;
}
