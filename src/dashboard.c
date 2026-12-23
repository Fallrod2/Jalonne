#define _XOPEN_SOURCE 700
#include "dashboard.h"
#include "departure.h"
#include "overview.h"
#include "snapshot.h"
#include "terminal.h"
#include "workspace.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

struct board {
    struct history history;
    struct session here;
    bool repo, history_error, tracking;
    unsigned ahead, behind;
};

static int refresh(struct board *b)
{
    struct output *o = malloc(sizeof *o);
    if (!o)
        return -1;
    b->history_error = history_load(&b->history) != 0;
    b->repo = !snapshot(&b->here, o);
    b->tracking = b->repo && *b->here.head && *b->here.branch &&
        !cached_counts(o, ".", &b->ahead, &b->behind);
    free(o);
    return 0;
}

static void json_board(const struct board *b)
{
    fputs("{\"schema\":1,\"current\":", stdout);
    if (b->repo)
        current_json(&b->here);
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

static void current(const struct board *b, const struct screen *v)
{
    const struct session *s = &b->here;
    label(v, "NOW");
    if (!b->repo && *s->root) {
        puts("Git worktree unavailable");
        puts(v->width >= 52 ? "            Cannot read the current branch or commit." :
                              "            Cannot read its commit.");
        return;
    }
    if (!b->repo) {
        puts("No active Git worktree");
        puts(v->width >= 52 ? "            Open a clone to inspect local changes." :
                              "            Open a trusted clone.");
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
    char conflicts[32], changes[128];
    conflict_label(s, v->width >= 72 ? "   " : "  ", conflicts);
    if (s->staged < 0) {
        paint(v, REVIEW);
        if (*conflicts) {
            snprintf(changes, sizeof changes, "%sscan unavailable", conflicts);
            field(changes, v->width - 25, false);
        } else
            fputs(v->width >= 42 ? "scan unavailable" : "unknown", stdout);
    } else if (s->staged || s->modified || s->untracked) {
        paint(v, REVIEW);
        /* A conflict count needs room taken from the long labels. */
        snprintf(changes, sizeof changes, v->width >= (*conflicts ? 72 : 60) ?
                 "%s%d staged   %d modified   %d new" : "%sS%d  M%d  ?%d",
                 conflicts, s->staged, s->modified, s->untracked);
        field(changes, v->width - 25, false);
    } else {
        paint(v, GOOD);
        fputs(v->width >= 39 ? "clean worktree" : "clean", stdout);
    }
    paint(v, NORMAL);
    putchar('\n');
    label(v, "CACHED");
    if (b->tracking) {
        char counts[64];
        snprintf(counts, sizeof counts, "%u ahead   %u behind", b->ahead, b->behind);
        field(counts, v->width - 13, false);
        putchar('\n');
    } else
        puts("No upstream evidence");
}

static void projects(const struct board *b, const struct screen *v)
{
    size_t count = b->history.count;
    label(v, "RECENT");
    if (b->history_error) {
        puts(v->width >= 54 ? "History unavailable. Check permissions." : "History unavailable");
        return;
    }
    if (!count) {
        puts("No saved projects yet");
        puts(v->width >= 42 ? "            j pause \"Finish edge cases\"" : "            j pause \"Next step\"");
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
    printf("%zu-%zu of %zu   %s\n", from + 1, to, count, v->width >= 43 ? "saved locally" : "saved");
    paint(v, NORMAL);
    for (size_t i = from; i < to; i++) {
        const struct session *s = &b->history.items[i];
        bool active = v->interactive && v->selected == i;
        char date[32];
        local_date(s->saved, date);
        paint(v, active ? ACCENT : MUTED);
        printf("  %s %2zu   ", active ? ">" : " ", i + 1);
        paint(v, active ? ACCENT : TITLE);
        int room = v->width - (v->width >= 62 ? 36 : 21);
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
    fputs("  JALONNE", stdout);
    paint(v, MUTED);
    fputs("   /   OFFLINE", stdout);
    if (v->width > 44)
        printf("%*s", v->width - 25, date);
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
    if (!b->repo && *b->here.root)
        puts("git fsck");
    else if (!b->repo)
        puts(b->history.count ? "j resume 1" : "cd to your project");
    else if (b->here.conflicts > 0)
        puts("git status");
    else if (b->here.staged < 0)
        puts(v->width >= 43 ? "Review Git filters and status" : "j doctor");
    else if (b->here.staged || b->here.modified || b->here.untracked)
        puts("git status --short");
    else if (b->tracking && (b->ahead || b->behind))
        puts(v->width >= 45 ? "j receipt   /   check live ref" : "j receipt (live)");
    else {
        size_t i = 0;
        while (i < b->history.count && strcmp(b->history.items[i].root, b->here.root))
            i++;
        if (i == b->history.count)
            puts("j pause \"Next step\"");
        else {
            const struct session *saved = &b->history.items[i];
            bool changed = strcmp(saved->head, b->here.head) || strcmp(saved->branch, b->here.branch);
            if (v->width >= 48)
                printf("j resume %zu   /   %s\n", i + 1, changed ? "revision changed" : "read note");
            else
                printf("j resume %zu  /  %s\n", i + 1, changed ? "changed" : "note");
        }
    }
    rule(v);
    if (v->interactive) {
        if (v->width >= 71)
            puts("  j/k move  Enter open  c changes  s sweep  d depart  r reload  q quit");
        else
            puts("  j/k move  Enter  c paths  s sweep\n"
                 "  d depart  r reload  q quit");
    }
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
            if (view == DETAIL && !saved_git_allowed())
                puts("  RESUME   Git path overrides set");
            else if (view == DETAIL)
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
        bool changes = key == 'c' && b->history.count;
        if ((key == 's' || changes) && !small && !b->history_error && view == LIST) {
            int action = changes ? browse_changes(&b->history.items[v->selected], v)
                                 : overview(&b->history, v);
            if (action) {
                result = action == 2 ? 2 : 0;
                break;
            }
        } else if (key == 'r') {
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
        } else if (key == 'd' && !small && (b->repo || *b->here.root))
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
                 "Read local Git state and saved projects. Use j -i to browse.\n"
                 "Keys: j/k move, Enter open, c committed paths, s sweep (f filter alerts),\n"
                 "d departure check, r reload, q quit.");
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
