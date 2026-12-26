#include "overview.h"
#include "sweep.h"
#include "terminal.h"
#include "workspace.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct review {
    struct observation results[SESSION_LIMIT];
    int codes[SESSION_LIMIT];
    size_t index[SESSION_LIMIT], count, cursor;
    unsigned totals[3];
    bool alerts, note;
};

/* The terminal and Git adapter have one synchronous owner. Never retain a
 * partial scan when the user cancels or the terminal closes. */
static int stop_key;

static int stop_requested(void)
{
    if (!stop_key) {
        int key = terminal_poll();
        if (key == 27 || key == 'q' || key < 0)
            stop_key = key;
    }
    return stop_key != 0;
}

void cancel_begin(void)
{
    stop_key = 0;
    git_set_cancel(stop_requested);
}

int cancel_end(void)
{
    git_set_cancel(NULL);
    /* A signal stops Git before the next key check, so it leaves no key. */
    return !stop_key && terminal_stopped() ? -1 : stop_key;
}

/* The entry stored under exactly this path, or h->count. */
static size_t stored(const struct history *h, const char *root)
{
    size_t i = 0;
    while (i < h->count && strcmp(h->items[i].root, root))
        i++;
    return i;
}

const char *history_reread(struct history *h, const char *root, size_t *entry)
{
    if (history_load(h))
        return "Saved history cannot be read.";
    if (!root)
        return NULL;
    *entry = stored(h, root);
    return *entry < h->count ? NULL : "Saved entry was removed.";
}

static int scan(const struct history *h, struct screen *v, struct review *r)
{
    struct output *out = malloc(sizeof *out);
    if (!out)
        return 2;
    memset(r->totals, 0, sizeof r->totals);
    cancel_begin();
    int action = 0;
    for (size_t i = 0; i < h->count && !stop_requested(); i++) {
        dimensions(v);
        printf("\033[H\033[2J  JALONNE   /   SWEEP   %zu of %zu\n", i + 1, h->count);
        if (v->width >= 38 && v->rows >= 14) {
            rule(v);
            label(v, "CHECKING");
            project_field(h, h->items[i].root, v->width - 13, false);
            puts("\n\n  Offline    Esc cancel");
        }
        if (fflush(stdout) == EOF) {
            action = 2;
            break;
        }
        int code = sweep_inspect(&h->items[i], &r->results[i], out);
        r->codes[i] = code;
        r->totals[code]++;
    }
    int stop = cancel_end();
    free(out);
    if (stop)
        return stop == 27 ? -1 : 1;
    return action;
}

static void filter(const struct history *h, struct review *r, size_t preferred)
{
    r->count = r->cursor = 0;
    r->note = false;
    for (size_t i = 0; i < h->count; i++) {
        if (r->alerts && !r->codes[i])
            continue;
        if (i == preferred)
            r->cursor = r->count;
        r->index[r->count++] = i;
    }
}

static enum style tint(int code)
{
    return code == 2 ? UNKNOWN_STYLE : code ? REVIEW : GOOD;
}

static void summary(const struct review *r, const struct screen *v)
{
    const int order[] = {1, 2, 0};
    unsigned total = r->totals[0] + r->totals[1] + r->totals[2];
    for (int i = 0; i < 3; i++) {
        int code = order[i];
        paint(v, tint(code));
        printf("  %u %s", r->totals[code], sweep_status(code));
    }
    paint(v, MUTED);
    if (v->width >= 54)
        printf("     /   %s", r->alerts ? "ALERTS ONLY" : "ALL PROJECTS");
    paint(v, NORMAL);
    putchar('\n');
    if (v->rows < 17 || !total)
        return;
    unsigned used = 0, columns = (unsigned)v->width - 5;
    fputs("  ", stdout);
    for (int i = 0; i < 3; i++) {
        int code = order[i];
        paint(v, BAR_GOOD + code);
        unsigned from = columns * used / total;
        used += r->totals[code];
        for (unsigned j = from; j < columns * used / total; j++)
            fputs(v->color && v->utf8 ? "━" : code == 2 ? "?" : code ? "!" : "-", stdout);
    }
    paint(v, NORMAL);
    putchar('\n');
}

/* The alert to name when there is room for one. Folders that Git never compared come
 * last in the plain row, but they can hide an edit. */
static const struct sweep_alert *leading(const struct observation *o,
                                         const struct sweep_alert *alerts, size_t n)
{
    size_t i = 0;
    while (o->submodules && i + 1 < n && !alerts[i + 1].operation)
        i++;
    return &alerts[i];
}

static const char *reason(const struct observation *o)
{
    if (o->worktree) /* Set exactly when no snapshot is available. */
        return o->worktree->brief;
    if (o->upstream && sweep_store_unavailable(o))
        return o->upstream->brief;
    if (o->now.conflicts > 0)
        return "Merge conflicts";
    if (o->now.staged < 0)
        return scan_cause(&o->now)->brief;
    if (!o->tracked)
        return "No cached counts";
    if (o->local < 0)
        return "Address unknown";
    if (!o->operation.kind)
        return "Operation unknown";
    if (operation_pending(&o->operation))
        return "Operation pending";
    struct sweep_alert alerts[SWEEP_ALERTS];
    size_t n = sweep_alerts(o, alerts);
    if (n) /* Only submodules are left. */
        return leading(o, alerts, n)->brief;
    if (o->now.staged || o->now.modified || o->now.untracked)
        return "Local edits";
    if (o->ahead && o->behind)
        return "Diverged";
    if (o->ahead)
        return "Ahead of cache";
    if (o->behind)
        return "Behind cache";
    if (o->local > 1)
        return "Same repository";
    if (o->commit > SAVED_COMMIT_CONTAINED)
        return o->commit == SAVED_COMMIT_UNREFERENCED ? "Commit in no branch" :
               o->commit == SAVED_COMMIT_MISSING ? "Commit not here" : "Commit unknown";
    return o->changed ? "Revision changed" : "Matches cache";
}

/* Return the line of the selection marker in this section, or 0 without one. */
static int table(const struct history *h, const struct review *r, const struct screen *v)
{
    /* Reserve the final column to avoid triggering terminal auto-wrap. */
    int room = v->width - 19;
    int why = v->width >= 64 ? 21 : 0;
    int name = (room - why) / 2;
    int branch = room - why - name;
    size_t capacity = (size_t)(v->rows - (v->rows >= 17 ? 13 : 11));
    size_t start = r->cursor / capacity * capacity;
    paint(v, MUTED);
    printf("    #  %-*s  %-*s  %-7s", name, "PROJECT", branch, "BRANCH", "STATUS");
    if (why)
        fputs("  OBSERVATION", stdout);
    paint(v, NORMAL);
    putchar('\n');
    if (!r->count) {
        puts(h->count ? "  No alerts. Press f for all." : "  Use j pause in a trusted clone.");
        return 0;
    }
    for (size_t k = start; k < r->count && k < start + capacity; k++) {
        size_t i = r->index[k];
        const struct observation *o = &r->results[i];
        bool active = k == r->cursor;
        paint(v, active ? SELECTED : MUTED);
        printf("  %c%2zu  ", active ? '>' : ' ', i + 1);
        paint(v, active ? SELECTED : TITLE);
        project_field(h, h->items[i].root, name, true);
        paint(v, NORMAL);
        fputs("  ", stdout);
        field(!o->available ? "-" : *o->now.branch ? o->now.branch : "detached", branch, true);
        paint(v, tint(r->codes[i]));
        printf("  %-7s", sweep_status(r->codes[i]));
        if (why) {
            paint(v, NORMAL);
            const char *text = reason(o);
            printf("  %c%s", toupper((unsigned char)*text), text + 1);
        }
        paint(v, NORMAL);
        putchar('\n');
    }
    return 2 + (int)(r->cursor - start);
}

static void line(const struct screen *v, const char *name, const char *text)
{
    label(v, name);
    field(text, v->width - 13, false);
    putchar('\n');
}

/* The preview is one row. Mark each saved line break instead of hiding it. */
static void note_preview(const struct screen *v, const char *note)
{
    const char *mark = v->utf8 ? " \xe2\x86\xb5 " : " | ";
    size_t width = strlen(mark), used = 0;
    char text[NOTE_LIMIT * 5 + 1];
    for (const char *p = note; *p; p++) {
        if (*p == '\n') {
            memcpy(text + used, mark, width);
            used += width;
        } else
            text[used++] = *p;
    }
    text[used] = 0;
    line(v, "NOTE", text);
}

#define RESCAN "Press r to sweep again"

static void sentence(const struct screen *v, const char *name, char *text)
{
    *text = (char)toupper((unsigned char)*text);
    line(v, name, text);
}

/* Join the alerts after what precedes them. False if that needs more than room columns or
 * would show the same word for two of them. */
static bool join(char text[256], const char *first, const struct sweep_alert *alerts, size_t n,
                 int length, const char *gap, int room)
{
    int used = snprintf(text, 256, "%s", first);
    const char *last = "";
    for (size_t i = 0; i < n; i++) {
        const struct sweep_alert *a = &alerts[i];
        const char *word = length > 1 ? a->text : length ? a->brief : a->word;
        if (!strcmp(word, last))
            return false;
        used += snprintf(text + used, 256 - (size_t)used, "%s%s%s", used ? gap : "", word,
                         length > 1 ? a->kind : "");
        if (used > room)
            return false;
        last = word;
    }
    return used <= room;
}

/* Describe the changes and every alert in room columns. True if some are only counted. */
static bool worktree(const struct observation *o, int room, char text[256])
{
    const struct session *s = &o->now;
    struct sweep_alert alerts[SWEEP_ALERTS];
    size_t n = sweep_alerts(o, alerts);
    bool wide = room >= 43, edits = s->staged || s->modified || s->untracked;
    const char *gap = wide ? "   " : "  ";
    char first[128] = "", conflicts[32];
    if (n && !edits && alerts->operation) {
        operation_text(&o->operation, room, text);
        return false;
    }
    conflict_label(s, gap, conflicts);
    if (s->staged < 0) {
        char cause[48];
        scan_text(s, room - (int)strlen(conflicts) - (n ? 11 : 0), cause);
        snprintf(first, sizeof first, "%s%s", conflicts, cause);
    } else if (edits || !n)
        snprintf(first, sizeof first, wide ? "%s%d staged   %d modified   %d new" :
                 "%sS%d  M%d  ?%d", conflicts, s->staged, s->modified, s->untracked);
    for (int length = 2; length >= 0; length--)
        if (join(text, first, alerts, n, length, gap, room))
            return false;
    if (!n)
        return false;
    /* Conflicts are edits, so their number is enough when space is short. */
    conflict_label(s, "", conflicts);
    if (*conflicts && s->staged >= 0 && join(text, conflicts, alerts, n, 0, gap, room))
        return false;
    /* Name the leading alert if it fits and count the others. */
    const struct sweep_alert *a = leading(o, alerts, n);
    const char *const names[] = {a->brief, a->word};
    for (int i = 0; n > 1 && i < 2; i++)
        if (snprintf(text, 256, "%s%s%s%s+%zu more", first, *first ? gap : "", names[i], gap,
                     n - 1) <= room)
            return true;
    if (snprintf(text, 256, "%s%s+%zu more", first, gap, n) <= room)
        return true;
    /* A scan cause without room counts as one more. */
    snprintf(text, 256, "%s%s+%zu more", *conflicts ? conflicts : "edits", gap,
             n + (s->staged < 0));
    return true;
}

/* The cached counts, or why there are none, in the longest words that fit. */
static void cached(const struct observation *o, int room, char text[128])
{
    if (!o->tracked) {
        const struct sweep_cause *cause = o->upstream;
        if (!cause || !cause->brief)
            strcpy(text, "upstream unknown");
        else if (snprintf(text, 128, "upstream unknown (%s)", cause->why.text) > room &&
                 snprintf(text, 128, "unknown, %s", cause->brief) > room)
            snprintf(text, 128, "%s", cause->brief);
        return;
    }
    bool several = o->several > 0;
    const char *place = o->local < 0 ? "address unknown" : o->local > 1 ? "same repository" :
                        o->local ? "local path" : "";
    const char *brief = o->local < 0 ? place : o->local > 1 ? "same repo" :
                        o->local ? "local" : "";
    if (snprintf(text, 128, "%u ahead   %u behind%s%s%s", o->ahead, o->behind,
                 *place ? "   " : "", place, several ? "   several push addresses" : "") <= room ||
        snprintf(text, 128, "%u ahead   %u behind%s%s%s", o->ahead, o->behind,
                 *brief ? "  " : "", brief, several ? "  several pushes" : "") <= room ||
        snprintf(text, 128, "+%u -%u%s%s%s", o->ahead, o->behind,
                 *brief ? "  " : "", brief, several ? "  several pushes" : "") <= room)
        return;
    if (several && snprintf(text, 128, "+%u -%u %s 2+ pushes", o->ahead, o->behind,
                            o->local < 0 ? "address?" : brief) <= room)
        return;
    /* A local path alone never needs a review, the counts do. Otherwise the place does. */
    if (o->local == 0 || o->local == 1)
        snprintf(text, 128, "+%u -%u%s", o->ahead, o->behind, several ? "  2+ pushes" : "");
    else
        snprintf(text, 128, "%s%s", brief, several ? "  2+ pushes" : "");
}

/* A command for this checkout, or NULL to sweep again. */
static const char *step(const struct observation *o, bool narrow)
{
    const struct session *s = &o->now;
    const struct scan_cause *cause = scan_cause(s);
    struct sweep_alert alerts[SWEEP_ALERTS];
    return o->upstream && sweep_store_unavailable(o) ? o->upstream->next :
           s->conflicts > 0 ? "git status" :
           cause ? narrow ? cause->narrow : cause->next :
           sweep_alerts(o, alerts) ? "j departure" :
           s->hidden ? "git ls-files -v :/" :
           !o->tracked && o->upstream ? o->upstream->next :
           s->staged || s->modified || s->untracked ? "git status --short -uall" :
           o->local > 1 ? "git remote -v" :
           o->ahead || o->behind ? "j receipt (live)" :
           o->changed ? "Review branch and HEAD" : "j departure";
}

static void details(const struct history *h, const struct review *r, const struct screen *v)
{
    size_t i = r->index[r->cursor];
    const struct session *saved = &h->items[i];
    const struct observation *o = &r->results[i];
    const struct session *s = &o->now;
    int room = v->width - 13;
    char text[256];
    if (r->note) {
        char date[32];
        local_date(saved->saved, date);
        line(v, "PAUSED", date);
        label(v, "PROJECT");
        tail_field(saved->root, v->width - 13);
        putchar('\n');
        note_preview(v, *saved->note ? saved->note : "No saved note");
        snprintf(text, sizeof text, "j resume %zu", i + 1);
        line(v, "FULL", text);
        return;
    }
    if (o->worktree) {
        const char *next = o->worktree->next;
        snprintf(text, sizeof text, "%s", o->worktree->brief);
        sentence(v, "WORKTREE", text);
        line(v, "CACHED", "Unknown");
        line(v, "SAVED", *saved->branch ? saved->branch : "detached");
        if (next && !strcmp(next, SWEEP_RESUME)) {
            snprintf(text, sizeof text, "%s %zu", next, i + 1);
            line(v, "NEXT", text);
        } else
            line(v, next ? "IN REPO" : "NEXT", next ? next : RESCAN);
        return;
    }
    bool more = worktree(o, room, text);
    line(v, "WORKTREE", text);
    cached(o, room, text);
    sentence(v, "CACHED", text);
    if (o->changed && !strcmp(saved->head, s->head))
        strcpy(text, "Branch changed");
    else if (o->commit > SAVED_COMMIT_CONTAINED) /* 25 columns at most. */
        strcpy(text, o->commit == SAVED_COMMIT_UNREFERENCED ? "Saved in no branch or tag" :
                     o->commit == SAVED_COMMIT_MISSING ? "Saved commit not here" :
                                                         "Saved commit unknown");
    else if (o->changed)
        snprintf(text, sizeof text, "%.9s -> %.9s", *saved->head ? saved->head : "unborn",
                 *s->head ? s->head : "unborn");
    else
        snprintf(text, sizeof text, "%.9s  unchanged", *s->head ? s->head : "unborn");
    line(v, "REVISION", text);
    const char *next = step(o, v->width < 54);
    /* Only departure names the alerts that the panel could not. */
    if (more && next && strcmp(next, "j departure") &&
        snprintf(text, sizeof text, "%s, j departure", next) <= room)
        next = text;
    else if (more)
        next = "j departure";
    line(v, next ? "IN REPO" : "NEXT", next ? next : RESCAN);
}

static void draw(const struct history *h, const struct review *r, const struct screen *v)
{
    fputs("\033[H\033[2J", stdout);
    if (v->width < 38 || v->rows < 14) {
        puts("  Resize to 38 x 14.  q quit");
        place_cursor(1, 1);
        return;
    }
    paint(v, ACCENT);
    fputs("  JALONNE", stdout);
    paint(v, MUTED);
    /* Below 54 columns the counts leave no room for the filter, so the title names it. */
    bool compact = v->width < 54;
    printf(compact ? "  /  SWEEP  %zu of %zu" : "   /   SWEEP    %zu of %zu",
           r->count ? r->cursor + 1 : 0, r->count);
    if (v->width >= 64) {
        int extra = (r->cursor + 1 >= 10) + (r->count >= 10);
        printf("%*s", v->width - 32 - extra, "OFFLINE   /   CACHED REFS");
    } else if (compact && r->alerts)
        fputs("  ALERTS", stdout);
    paint(v, NORMAL);
    putchar('\n');
    rule(v);
    summary(r, v);
    int marker = table(h, r, v);
    rule(v);
    if (r->count)
        details(h, r, v);
    if (v->rows >= 17)
        rule(v);
    if (r->note)
        puts("  Enter hide    Esc back    q quit");
    else if (v->width >= 66)
        printf("  j/k move   f %-6s   Enter note   r rescan   Esc back   q quit\n",
               r->alerts ? "all" : "alerts");
    else
        printf("%s  f %-6s  Enter note  r scan  Esc%s\n", v->width >= 59 ? "  j/k move" : "",
               r->alerts ? "all" : "alerts", v->width >= 49 ? " back  q quit" : " q");
    /* The header, a rule and the counts come first, then the bar when it fits. */
    if (marker)
        place_cursor(3 + (v->rows >= 17) + marker, 3);
    else
        place_cursor(1, 1);
}

/* Show why the sweep cannot use the selected entry. Return 1 to quit. */
static int stale_sweep(const char *problem)
{
    int key;
    do {
        printf("\033[H\033[2J  SWEEP\n  %s\n  %s\n  Esc back   q quit\n", problem, STALE_NEXT);
        place_cursor(1, 1);
        key = terminal_key();
    } while (key >= 0 && key != 'q' && key != 27 && key != '\n');
    return key == 'q' || key < 0;
}

int overview(const struct history *list, struct screen *v)
{
    struct review *r = calloc(1, sizeof *r);
    struct history *h = malloc(sizeof *h); /* As of the last scan. */
    if (!r || !h) {
        free(r);
        free(h);
        return 2;
    }
    /* The highlighted project, by path: positions can move between reads. */
    char chosen[sizeof h->items->root] = "";
    if (v->selected < list->count)
        strcpy(chosen, list->items[v->selected].root);
    bool rescan = true;
    int result = 0;
    for (;;) {
        if (rescan) {
            if (!saved_git_allowed()) {
                puts("\033[H\033[2J  SWEEP   Git path overrides set\n  Esc back   q quit");
                place_cursor(1, 1);
                int key = terminal_key();
                result = key == 'q' || key < 0;
                break;
            }
            size_t preferred = 0;
            const char *problem = history_reread(h, *chosen ? chosen : NULL, &preferred);
            if (problem) {
                result = stale_sweep(problem);
                break;
            }
            int action = scan(h, v, r);
            if (action) {
                result = action < 0 ? 0 : action;
                break;
            }
            filter(h, r, preferred);
            rescan = false;
        }
        if (r->count)
            strcpy(chosen, h->items[r->index[r->cursor]].root);
        dimensions(v);
        draw(h, r, v);
        int key = terminal_key();
        if (key == 'q' || key < 0) {
            result = 1;
            break;
        }
        if (key == 27 && !r->note)
            break;
        if (key == 27 || key == '\n') {
            r->note = !r->note && r->count && v->width >= 38 && v->rows >= 14;
        } else if (key == 'r') {
            rescan = true;
        } else if (!r->note && key == 'f') {
            r->alerts = !r->alerts;
            filter(h, r, r->count ? r->index[r->cursor] : stored(h, chosen));
        } else if (!r->note && (key == 'j' || key == KEY_DOWN) && r->cursor + 1 < r->count)
            r->cursor++;
        else if (!r->note && (key == 'k' || key == KEY_UP) && r->cursor)
            r->cursor--;
    }
    /* A failed rescan may have replaced the history. Use the last drawn
     * project's path, since the old row number can now name another project. */
    if (stored(list, chosen) < list->count)
        v->selected = stored(list, chosen);
    free(h);
    free(r);
    return result;
}

static void draw_paths(const struct screen *v, const struct history *h, size_t entry,
                       const struct changed_paths *paths, const char **rows,
                       size_t first, size_t capacity, const char *error, bool stale)
{
    fputs("\033[H\033[2J", stdout);
    if (!capacity) {
        puts("  Resize to 38 x 14\n  Esc back  q quit");
        place_cursor(1, 1);
        return;
    }
    paint(v, ACCENT);
    fputs("  COMMITTED PATHS / ", stdout);
    paint(v, NORMAL);
    project_field(h, h->items[entry].root, v->width - 21, false);
    putchar('\n');
    if (error) {
        paint(v, UNKNOWN_STYLE);
        puts("  Comparison unavailable");
        paint(v, NORMAL);
        /* Diagnostics are fixed ASCII text, never Git output or user data. */
        int width = v->width - 3;
        while ((int)strlen(error) > width) {
            int n = width;
            while (n && error[n] != ' ')
                n--;
            if (!n)
                n = width;
            printf("  %.*s\n", n, error);
            error += n + (error[n] == ' ');
        }
        printf("  %s\n", error);
    } else {
        printf("  pause %.8s -> HEAD %.8s\n", paths->from, paths->to);
        paint(v, MUTED);
        puts("  Excludes staged and working edits");
        paint(v, NORMAL);
        rule(v);
        size_t end = first + capacity;
        if (end > paths->count)
            end = paths->count;
        if (!end)
            puts("  No committed path changes");
        else
            printf("  %zu-%zu of %zu\n", first + 1, end, paths->count);
        for (size_t i = first; i < end; i++) {
            paint(v, TITLE);
            printf("  %c  ", rows[i][0]);
            paint(v, NORMAL);
            tail_field(rows[i] + 2, v->width - 6);
            putchar('\n');
        }
    }
    rule(v);
    puts(stale ? "  Esc back   q quit" :
         error ? "  Esc then c to retry    q quit" : "  j/k page   Esc back   q quit");
    place_cursor(1, 1);
}

int browse_changes(const struct history *list, struct screen *v)
{
    puts("\033[H\033[2J  Comparing locally. Esc cancel");
    if (fflush(stdout) == EOF)
        return 2;
    struct history *now = malloc(sizeof *now);
    if (!now)
        return 2;
    struct changed_paths paths = {0};
    size_t entry = 0;
    const char *error = history_reread(now, list->items[v->selected].root, &entry);
    bool stale = error;
    const struct history *h = now;
    if (stale) {
        /* Name the project from the list. Its entry there is never compared. */
        h = list;
        entry = v->selected;
        static char message[96];
        snprintf(message, sizeof message, "%s %s", error, STALE_NEXT);
        error = message;
    } else {
        cancel_begin();
        error = load_changes(&now->items[entry], &paths);
        int stop = cancel_end();
        if (stop) {
            free(paths.data);
            free(now);
            return stop != 27;
        }
    }

    /* Index one bounded, validated reply. Paging never reopens the repo. */
    const char **rows = NULL;
    if (!error && paths.count) {
        rows = calloc(paths.count, sizeof *rows);
        if (!rows)
            error = "Out of memory.";
        else {
            const char *record = paths.data;
            for (size_t i = 0; i < paths.count; i++) {
                rows[i] = record;
                record += strlen(record + 2) + 3;
            }
        }
    }
    size_t first = 0, room = 0;
    int key;
    for (;;) {
        dimensions(v);
        size_t capacity = v->width >= 38 && v->rows >= 14 ? v->rows - 8 : 0;
        /* Start on a whole page after a resize. Arrows may stop between two. */
        if (capacity && capacity != room) {
            first -= first % capacity;
            room = capacity;
        }
        draw_paths(v, h, entry, &paths, rows, first, capacity, error, stale);
        key = terminal_key();
        if (key == 'q' || key < 0 || key == 27 || key == '\n')
            break;
        if (error || !capacity)
            continue;
        first = scroll(first, key, capacity, paths.count);
    }
    free(rows);
    free(paths.data);
    free(now);
    return key == 'q' || key < 0;
}
