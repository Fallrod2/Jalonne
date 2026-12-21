#define _XOPEN_SOURCE 700
#include "dashboard.h"
#include "departure.h"
#include "snapshot.h"
#include "terminal.h"
#include "workspace.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>
#include <wchar.h>
#include <wctype.h>

struct board {
    struct history history;
    struct session here;
    bool repo, history_error, tracking;
    unsigned ahead, behind;
};

struct screen {
    bool color, interactive, utf8;
    int width, rows;
    size_t selected;
};

enum style { NORMAL, ACCENT, TITLE, MUTED, GOOD, REVIEW };

static void paint(const struct screen *v, enum style style)
{
    static const char *const codes[] = {"0", "1;36", "1", "90", "32", "1;33"};
    if (v->color)
        printf("\033[%sm", codes[style]);
}

static void dimensions(struct screen *v)
{
    struct winsize size = {0};
    if (isatty(STDOUT_FILENO))
        ioctl(STDOUT_FILENO, TIOCGWINSZ, &size);
    v->width = size.ws_col ? size.ws_col : 80;
    v->rows = size.ws_row ? size.ws_row : 24;
    if (v->width > 92)
        v->width = 92;
}

static void rule(const struct screen *v)
{
    paint(v, MUTED);
    for (int i = 0; i < v->width - 1; i++)
        fputs(v->utf8 ? "─" : "-", stdout);
    paint(v, NORMAL);
    putchar('\n');
}

/* Clip user-controlled text by terminal cell width, never inside a character. */
static void field(const char *p, int width, bool pad)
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

static int refresh(struct board *b)
{
    struct output *o = malloc(sizeof *o);
    if (!o)
        return -1;
    b->history_error = history_load(&b->history) != 0;
    b->repo = !snapshot(&b->here, o);
    b->tracking = b->repo && *b->here.head && *b->here.branch &&
        !GIT(o, "rev-parse", "--is-shallow-repository") && !strcmp(o->data, "false\n") &&
        !GIT(o, "rev-parse", "--symbolic-full-name", "@{upstream}") &&
        !strncmp(o->data, "refs/remotes/", 13) &&
        !GIT(o, "rev-list", "--left-right", "--count", "HEAD...@{upstream}", "--") &&
        sscanf(o->data, "%u%u", &b->ahead, &b->behind) == 2;
    free(o);
    return 0;
}

static void json_board(const struct board *b)
{
    fputs("{\"schema\":1,\"current\":", stdout);
    if (b->repo)
        session_json(&b->here, false);
    else
        fputs("null", stdout);
    fputs(",\"cached_upstream\":", stdout);
    if (b->tracking)
        printf("{\"ahead\":%u,\"behind\":%u}", b->ahead, b->behind);
    else
        fputs("null", stdout);
    fputs(",\"sessions\":", stdout);
    if (b->history_error)
        fputs("null", stdout);
    else
        recent_json(&b->history);
    printf(",\"history_available\":%s}\n", b->history_error ? "false" : "true");
}

static const char *status(const struct session *s)
{
    return s->staged < 0 ? "unknown" :
           s->staged || s->modified || s->untracked ? "edits" : "clean";
}

static void label(const struct screen *v, const char *text)
{
    paint(v, ACCENT);
    printf("  %-10s", text);
    paint(v, NORMAL);
}

static void current(const struct board *b, const struct screen *v)
{
    const struct session *s = &b->here;
    label(v, "NOW");
    if (!b->repo) {
        puts("No active Git worktree");
        puts("            Open a clone to inspect local changes.");
        return;
    }
    int room = v->width - 13;
    paint(v, TITLE);
    field(project_name(s), room / 2 - 2, false);
    paint(v, MUTED);
    fputs("  /  ", stdout);
    paint(v, NORMAL);
    field(*s->branch ? s->branch : "detached", room / 2 - 4, false);
    printf("\n            %.9s   ", *s->head ? s->head : "unborn");
    if (s->staged < 0) {
        paint(v, REVIEW);
        fputs("scan unavailable", stdout);
    } else if (s->staged || s->modified || s->untracked) {
        paint(v, REVIEW);
        if (v->width >= 60)
            printf("%d staged   %d modified   %d new", s->staged, s->modified, s->untracked);
        else
            printf("S%d  M%d  ?%d", s->staged, s->modified, s->untracked);
    } else {
        paint(v, GOOD);
        fputs("clean worktree", stdout);
    }
    paint(v, NORMAL);
    putchar('\n');
    label(v, "CACHED");
    if (b->tracking)
        printf("%u ahead   %u behind\n", b->ahead, b->behind);
    else
        puts("No upstream evidence");
}

static void projects(const struct board *b, const struct screen *v)
{
    size_t count = b->history.count;
    label(v, "RECENT");
    if (b->history_error) {
        puts("History unavailable. Check permissions.");
        return;
    }
    if (!count) {
        puts("No saved projects yet");
        puts("            j pause \"Finish edge cases\"");
        return;
    }
    int capacity = v->interactive ? v->rows - 13 : 5;
    if (capacity < 1)
        capacity = 1;
    size_t from = v->selected / capacity * capacity;
    size_t to = from + (size_t)capacity;
    if (to > count)
        to = count;
    paint(v, MUTED);
    printf("%zu-%zu of %zu   saved locally\n", from + 1, to, count);
    paint(v, NORMAL);
    for (size_t i = from; i < to; i++) {
        const struct session *s = &b->history.items[i];
        bool active = v->interactive && v->selected == i;
        char date[32];
        local_date(s->saved, date);
        paint(v, active ? ACCENT : MUTED);
        printf("  %s %2zu   ", active ? ">" : " ", i + 1);
        paint(v, active ? ACCENT : TITLE);
        int room = v->width - (v->width >= 62 ? 36 : 20);
        field(project_name(s), room / 2, true);
        fputs("  ", stdout);
        paint(v, NORMAL);
        field(*s->branch ? s->branch : "detached", room / 2, true);
        paint(v, s->staged == 0 && !s->modified && !s->untracked ? GOOD : REVIEW);
        printf("  %-7s", status(s));
        paint(v, MUTED);
        if (v->width >= 62)
            printf("  %.11s", strlen(date) == 16 ? date + 5 : date);
        paint(v, NORMAL);
        putchar('\n');
    }
}

static void draw(const struct board *b, const struct screen *v)
{
    char date[32];
    local_date((long long)time(NULL), date);
    if (v->interactive)
        fputs("\033[H\033[2J", stdout);
    paint(v, ACCENT);
    fputs("  JARVIS", stdout);
    paint(v, MUTED);
    fputs("   /   OFFLINE", stdout);
    if (v->width > 44)
        printf("%*s", v->width - 24, date);
    paint(v, NORMAL);
    putchar('\n');
    if (v->interactive && (v->rows < 14 || v->width < 38)) {
        puts("  Resize to 38 x 14.  q quit");
        return;
    }
    rule(v);
    current(b, v);
    putchar('\n');
    projects(b, v);
    putchar('\n');
    label(v, "NEXT");
    if (!b->repo)
        puts(b->history.count ? "j resume 1" : "cd to your project");
    else if (b->here.staged < 0)
        puts("Review Git filters and status");
    else if (b->here.staged || b->here.modified || b->here.untracked)
        puts("git status --short");
    else if (b->tracking && (b->ahead || b->behind))
        puts("j receipt   /   check live ref");
    else {
        size_t i = 0;
        while (i < b->history.count && strcmp(b->history.items[i].root, b->here.root))
            i++;
        if (i == b->history.count)
            puts("j pause \"Next step\"");
        else {
            const struct session *saved = &b->history.items[i];
            bool changed = strcmp(saved->head, b->here.head) || strcmp(saved->branch, b->here.branch);
            printf("j resume %zu   /   %s\n", i + 1, changed ? "revision changed" : "read note");
        }
    }
    rule(v);
    if (v->interactive)
        puts(v->width >= 68 ? "  j/k move   Enter open   d departure   r refresh   q quit" :
                              "  j/k move  Enter open  r reload  q");
    else {
        puts(v->width >= 60 ? "  j -i   browse     j recent   list     j --help   commands" :
                              "  j -i   browse    j --help   help");
        paint(v, MUTED);
        puts(v->width >= 66 ? "  j departure   before leaving     j receipt --offline   local" :
                              "  j receipt --offline   local checks");
        paint(v, NORMAL);
    }
}

static int browse(struct board *b, struct screen *v)
{
    if (terminal_open())
        return 2;
    enum { LIST, DETAIL, DEPARTURE } view = LIST;
    int result = 0;
    for (;;) {
        dimensions(v);
        bool small = v->width < 38 || v->rows < 14;
        if (small || view == LIST)
            draw(b, v);
        else {
            fputs("\033[H\033[2J", stdout);
            if (view == DETAIL)
                show_session(&b->history.items[v->selected], false, false);
            else {
                char *args[] = {"departure", NULL};
                departure(1, args);
            }
            puts("\n  Enter back    q quit");
        }
        if (fflush(stdout) == EOF) {
            result = 2;
            break;
        }
        int key;
        do {
            key = terminal_key();
        } while (key >= 0 && view != LIST && key != 'q' && key != 27 &&
                 key != '\n' && key != 'w' && key != 'r');
        if (key == 'q' || key < 0 || (key == 27 && view == LIST))
            break;
        if (key == 'r') {
            if (refresh(b)) {
                result = 2;
                break;
            }
            view = LIST;
            v->selected = 0;
        } else if (key == 27 || key == '\n') {
            if (view != LIST)
                view = LIST;
            else if (b->history.count && !small)
                view = DETAIL;
        } else if (key == 'd' && !small && b->repo)
            view = DEPARTURE;
        else if (key == 'j' && v->selected + 1 < b->history.count)
            v->selected++;
        else if (key == 'k' && v->selected)
            v->selected--;
    }
    terminal_close();
    return result;
}

int dashboard(int argc, char **argv)
{
    bool json = false, plain = false, interactive = false;
    if (argc == 1) {
        json = !strcmp(argv[0], "--json");
        plain = !strcmp(argv[0], "--plain");
        interactive = !strcmp(argv[0], "-i") || !strcmp(argv[0], "--interactive");
        if (!strcmp(argv[0], "--help")) {
            puts("j dashboard [--plain | --json | --interactive]\n"
                 "Read local Git state and saved projects. Use j -i to browse.");
            return 0;
        }
    }
    const char *term = getenv("TERM");
    bool tty = isatty(STDOUT_FILENO) && term && strcmp(term, "dumb");
    if ((argc && !json && !plain && !interactive) ||
        (interactive && (!tty || !isatty(STDIN_FILENO)))) {
        fputs("Use j dashboard --help. Interactive mode needs a terminal.\n", stderr);
        return 64;
    }
    struct screen v = {.interactive = interactive, .color = tty && !plain && !getenv("NO_COLOR"),
                       .utf8 = tty && !plain && MB_CUR_MAX > 1};
    dimensions(&v);
    struct board *b = calloc(1, sizeof *b);
    if (!b || refresh(b)) {
        free(b);
        return 2;
    }
    int result = 0;
    if (json)
        json_board(b);
    else if (interactive)
        result = browse(b, &v);
    else
        draw(b, &v);
    if (b->history_error)
        result = 2;
    free(b);
    return result;
}
