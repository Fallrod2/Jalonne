#define _XOPEN_SOURCE 700
#include "workspace.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <wchar.h>
#include <wctype.h>

/* Preserve printable UTF-8 while keeping terminal controls out of reports. */
void write_text(FILE *out, const char *text, bool json)
{
    if (json)
        fputc('"', out);
    mbstate_t state = {0};
    for (const char *p = text; *p;) {
        wchar_t wc;
        size_t n = mbrtowc(&wc, p, MB_CUR_MAX, &state);
        if (n == (size_t)-1 || n == (size_t)-2) {
            memset(&state, 0, sizeof state);
            fprintf(out, json ? "\\u%04x" : "\\x%02x", (unsigned)(unsigned char)*p++);
            continue;
        }
        if (!iswprint(wc) || (wc >= 0x202a && wc <= 0x202e) ||
            (wc >= 0x2066 && wc <= 0x2069)) {
            unsigned value = (unsigned)wc;
            if (json && value > 0xffff) {
                value -= 0x10000;
                fprintf(out, "\\u%04x\\u%04x", 0xd800 + (value >> 10),
                       0xdc00 + (value & 0x3ff));
            } else if (value > 0xffff)
                fprintf(out, "\\U%08x", value);
            else
                fprintf(out, "\\u%04x", value);
        } else {
            if (json && (*p == '"' || *p == '\\'))
                fputc('\\', out);
            fwrite(p, 1, n, out);
        }
        p += n;
    }
    if (json)
        fputc('"', out);
}

void write_string(const char *text, bool json)
{
    write_text(stdout, text, json);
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

enum saved_worktree_state session_now(const struct session *s, struct session *now,
                                     struct output *o)
{
    struct saved_worktree worktree;
    enum saved_worktree_state state = saved_worktree_open(&worktree, s->root);
    if (state == SAVED_WORKTREE_AVAILABLE) {
        int inspected = snapshot_at_fd(now, o, worktree.fd, s->root);
        enum saved_worktree_state after = saved_worktree_unchanged(&worktree, s->root);
        state = after != SAVED_WORKTREE_AVAILABLE ? after :
                inspected ? SAVED_WORKTREE_ERROR : SAVED_WORKTREE_AVAILABLE;
        saved_worktree_close(&worktree);
    }
    return state;
}

int show_session(const struct session *s, bool json, bool path_only)
{
    if (!saved_git_allowed())
        return error_result(json, 2, "Run j resume outside a Git hook without repository overrides.");
    struct session now;
    struct output *o = malloc(sizeof *o);
    if (!o)
        return error_result(json, 2, "Out of memory.");
    enum saved_worktree_state state = session_now(s, &now, o);
    free(o);
    bool available = state == SAVED_WORKTREE_AVAILABLE;
    int unavailable = state == SAVED_WORKTREE_UNAVAILABLE;
    bool changed = available && (strcmp(s->head, now.head) || strcmp(s->branch, now.branch));
    if (path_only) {
        if (!available)
            return error_result(false, unavailable ? 1 : 2, "Saved worktree unavailable.");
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
    return available ? 0 : unavailable ? 1 : 2;
}

/* One optional LF or CRLF and one extra byte to detect overflow. */
static int read_note(char *text, size_t capacity)
{
    size_t n = fread(text, 1, capacity, stdin);
    if (ferror(stdin))
        return 2;
    if (!feof(stdin) || n == capacity || memchr(text, 0, n))
        return 64;
    if (n && text[n - 1] == '\n') {
        n--;
        if (n && text[n - 1] == '\r')
            n--;
    }
    if (!n || n > NOTE_LIMIT)
        return 64;
    text[n] = 0;
    return 0;
}

/* Keep the general advice when the storage cause is unknown. */
static int storage_error(bool json, const char *action)
{
    const char *cause = state_failure();
    char message[256];
    snprintf(message, sizeof message, "%s %s", action,
             cause ? cause : "Check state permissions and format.");
    return error_result(json, 2, message);
}

static int pause_project(const char *note, bool json, bool keep_note)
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
    struct save_effect effect;
    if (history_save(&s, keep_note, &effect))
        return storage_error(json, "Cannot save private history.");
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
        if (effect.note_cleared)
            puts("Warning  Previous note cleared. Use --keep-note to retain a note.");
        if (effect.evicted)
            puts("Warning  Project limit reached. Dropped the oldest entry and any note it had.");
    }
    return 0;
}

int workspace(int argc, char **argv)
{
    bool pause = !strcmp(argv[0], "pause"), resume = !strcmp(argv[0], "resume");
    bool forget = !strcmp(argv[0], "forget"), json = false, path = false;
    bool from_stdin = false, keep_note = false, changes = false;
    const char *arg = NULL, *project = NULL;
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j pause [NOTE | --stdin | --keep-note] [--json]   Save context and up to 1024 note bytes\n"
             "  j pause -- \"-note\"   Save a note that starts with a dash\n"
             "j recent [--json]        List saved projects, newest first\n"
             "j resume [N | --project NAME | --project=NAME] [--path | [--changes] [--json]]\n"
             "  --changes   List committed path changes since pause, without the note\n"
             "j forget N | --project NAME | --project=NAME | --all   Remove saved context only");
        return 0;
    }
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--json") && !forget && !path && !json)
            json = true;
        else if (!strcmp(argv[i], "--path") && resume && !json && !path && !changes)
            path = true;
        else if (resume && !strcmp(argv[i], "--changes") && !path && !changes)
            changes = true;
        else if (pause && !strcmp(argv[i], "--stdin") && !from_stdin)
            from_stdin = true;
        else if (pause && !strcmp(argv[i], "--keep-note") && !keep_note)
            keep_note = true;
        else if ((resume || forget) && !project &&
                 !strncmp(argv[i], "--project=", sizeof "--project=" - 1) &&
                 argv[i][sizeof "--project=" - 1])
            project = argv[i] + sizeof "--project=" - 1;
        else if ((resume || forget) && !strcmp(argv[i], "--project") && !project &&
                 i + 1 < argc && *argv[i + 1] && argv[i + 1][0] != '-')
            project = argv[++i];
        else if (pause && !strcmp(argv[i], "--") && !arg && i + 2 == argc)
            arg = argv[++i];
        else if (!arg && (pause || resume || forget) &&
                 (argv[i][0] != '-' || (forget && !strcmp(argv[i], "--all"))))
            arg = argv[i];
        else
            goto usage;
    }
    if (pause) {
        if (arg && strlen(arg) > NOTE_LIMIT) {
            fprintf(stderr, "A note can contain at most %d bytes.\n", NOTE_LIMIT);
            return 64;
        }
        if ((arg && (keep_note || from_stdin)) ||
            (keep_note && from_stdin))
            goto usage;
        char input[NOTE_LIMIT + 3];
        if (from_stdin) {
            if (isatty(STDIN_FILENO)) {
                fputs("Pipe a note or redirect a file to j pause --stdin.\n", stderr);
                return 64;
            }
            int rc = read_note(input, sizeof input);
            if (rc == 2)
                return error_result(json, 2, "Cannot read note from standard input.");
            if (rc) {
                fputs("Expected 1 to 1024 note bytes without NUL.\n", stderr);
                return 64;
            }
            arg = input;
        }
        return pause_project(arg ? arg : "", json, keep_note);
    }
    if (project && arg)
        goto usage;
    size_t number = 1;
    if (forget && !arg && !project)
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
        int rc = project ? history_forget_project(project) : history_forget(number);
        if (rc == 1)
            return error_result(false, 1, project ?
                "No unique saved project. Check j recent or use a longer path." :
                "No such saved project. Try j recent or j pause.");
        if (rc)
            return error_result(false, 2, "Cannot remove entry. Check j recent and state permissions.");
        puts("Saved context removed. Worktrees are unchanged.");
        return 0;
    }
    struct history *h = malloc(sizeof *h);
    if (!h)
        return error_result(json, 2, "Out of memory.");
    if (history_load(h)) {
        int rc = storage_error(json, "Cannot read private history.");
        free(h);
        return rc;
    }
    int result = 0;
    if (project)
        number = history_project(h, project);
    if (!resume)
        recent(h, json);
    else if (!number)
        result = error_result(json, 1, "No unique saved project. Check j recent or use a longer path.");
    else if (number > h->count)
        result = error_result(json, 1, "No such saved project. Try j recent or j pause.");
    else if (changes) {
        const char *error = show_changes(&h->items[number - 1], json);
        if (error)
            result = error_result(json, 2, error);
    } else
        result = show_session(&h->items[number - 1], json, path);
    free(h);
    return result;
usage:
    fprintf(stderr, "Invalid arguments. See j %s --help.\n", argv[0]);
    if (pause && argc == 2 && argv[1][0] == '-')
        fputs("For a note starting with a dash, use j pause -- \"-note\".\n", stderr);
    return 64;
}
