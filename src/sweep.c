#define _XOPEN_SOURCE 700
#include "sweep.h"
#include "alternates.h"
#include "snapshot.h"
#include "workspace.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

const char *sweep_status(int code)
{
    return code == 2 ? "UNKNOWN" : code ? "REVIEW" : "CLEAN";
}

/* Call only after cached counts failed. Claim a cause only on positive evidence. */
static const char *upstream_reason(const struct session *s, struct output *o, int dirfd)
{
    if (!*s->head)
        return "no local commit";
    if (!*s->branch)
        return "detached HEAD";
    if (!GIT_AT(o, dirfd, "rev-parse", "--is-shallow-repository") &&
        !strcmp(o->data, "true\n"))
        return "shallow history";
    char ref[sizeof s->branch + 11];
    snprintf(ref, sizeof ref, "refs/heads/%s", s->branch);
    if (!GIT_AT(o, dirfd, "for-each-ref", "--format=%(upstream)", ref) &&
        o->len && strncmp(o->data, "refs/remotes/", 13))
        return "no cached remote upstream";
    return NULL;
}

int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o)
{
    memset(obs, 0, sizeof *obs);
    struct saved_worktree worktree;
    if (saved_worktree_open(&worktree, saved->root) != SAVED_WORKTREE_AVAILABLE)
        return 2;
    int result = 2;
    const char *mixed = NULL; /* Why the observation may combine two repositories. */
    static const char moved[] = "repository changed or unavailable during inspection";
    obs->available = !snapshot_at_fd(&obs->now, o, worktree.fd, saved->root);
    if (!obs->available)
        goto done;
    const struct session *s = &obs->now;
    obs->changed = strcmp(s->branch, saved->branch) || strcmp(s->head, saved->head);
    /* Without every store, equal tips do not show that the history is readable. */
    bool stores = alternates_available(o, worktree.fd);
    obs->tracked = stores && *s->head && *s->branch &&
        !cached_counts_at_fd(o, worktree.fd, &obs->ahead, &obs->behind);
    if (obs->tracked)
        obs->local = upstream_is_local(o, worktree.fd, NULL, s->branch);
    else
        obs->why = stores ? upstream_reason(s, o, worktree.fd) : "alternate store unavailable";
    obs->embedded = embedded_repositories(o, worktree.fd, saved->root);
    bool blocked = pending_operation(&obs->operation, o, worktree.fd) || s->staged < 0 ||
        !obs->tracked || obs->local < 0 || obs->embedded < 0;
    bool review = obs->changed || obs->ahead || obs->behind || s->staged || s->modified ||
        s->untracked || obs->embedded || operation_pending(&obs->operation);
    /* A row that can still be clean gets the slower look for commits at the end. */
    obs->submodules = unusable_submodules(o, worktree.fd, saved->root, blocked || review);
    if (blocked || obs->submodules) /* Git saw no edit in what it never compared. */
        goto done;
    if (review) {
        result = 1;
        goto done;
    }
    /* Count again so an edit saved after the first scan cannot look clean. The
     * branch and commit check stays last to cover this scan as well. */
    struct session again;
    int failed = snapshot_at_fd(&again, o, worktree.fd, saved->root);
    obs->submodules = unusable_submodules(o, worktree.fd, saved->root, true);
    if (failed || again.staged || again.modified || again.untracked) {
        obs->now.staged = obs->now.modified = obs->now.untracked = -1;
        obs->now.conflicts = failed ? -1 : again.conflicts;
        obs->now.scan = failed ? -1 : again.scan;
        if (failed && !saved_root_selected(o, worktree.fd, saved->root))
            mixed = moved;
        goto done;
    }
    /* A .git damaged meanwhile makes Git answer from a repository above it. */
    if (!saved_root_selected(o, worktree.fd, saved->root))
        mixed = moved;
    else if (obs->submodules) /* Damaged since the first look. */
        goto done;
    /* Never report a clean result across a branch or commit transition. */
    else if (GIT_AT(o, worktree.fd, "symbolic-ref", "--quiet", "HEAD") ||
        o->len != strlen(s->branch) + 12 || strncmp(o->data, "refs/heads/", 11) ||
        strncmp(o->data + 11, s->branch, strlen(s->branch)) ||
        GIT_AT(o, worktree.fd, "rev-parse", "--verify", "HEAD^{commit}") ||
        o->len != strlen(s->head) + 1 || strncmp(o->data, s->head, strlen(s->head))) {
        obs->tracked = false;
        obs->why = "HEAD changed or unreadable during inspection";
    } else
        result = 0;
done:;
    enum saved_worktree_state after = saved_worktree_unchanged(&worktree, saved->root);
    if (after != SAVED_WORKTREE_AVAILABLE)
        mixed = after == SAVED_WORKTREE_UNAVAILABLE ?
            "worktree changed during inspection" : "cannot recheck worktree";
    if (mixed) { /* Keep only the reason. */
        memset(obs, 0, sizeof *obs);
        obs->why = mixed;
        result = 2;
    }
    saved_worktree_close(&worktree);
    return result;
}

static void row(const struct session *s, const struct observation *obs,
                size_t number, int code, bool json)
{
    const char *status = sweep_status(code);
    if (json) {
        printf("%s{\"number\":%zu,\"status\":\"%s\",\"saved\":",
               number == 1 ? "" : ",", number, status);
        session_json(s, false);
        fputs(",\"current\":", stdout);
        if (obs->available)
            current_json(&obs->now);
        else
            fputs("null", stdout);
        printf(",\"changed\":%s,\"cached_upstream\":",
               !obs->available ? "null" : obs->changed ? "true" : "false");
        if (obs->tracked)
            printf("{\"ahead\":%u,\"behind\":%u}", obs->ahead, obs->behind);
        else
            fputs("null", stdout);
        printf(",\"upstream_local_path\":%s", !obs->tracked || obs->local < 0 ? "null" :
               obs->local ? "true" : "false");
        if (obs->operation.kind)
            printf(",\"operation\":{\"kind\":\"%s\",\"autostash\":%s}",
                   obs->operation.kind, obs->operation.autostash ? "true" : "false");
        else
            fputs(",\"operation\":null", stdout);
        printf(",\"embedded_repos\":%s", !obs->available || obs->embedded < 0 ? "null" :
               obs->embedded ? "true" : "false");
        /* The search stops at the first kind of problem, so the other is unknown. */
        bool loose = obs->submodules == SUBMODULE_UNUSABLE;
        bool known = obs->available && obs->submodules >= 0;
        printf(",\"submodule_files\":%s", !known ? "null" : loose ? "true" : "false");
        printf(",\"submodule_no_commit\":%s}", !known || loose ? "null" :
               obs->submodules ? "true" : "false");
        return;
    }
    printf("%-8s  j resume %-2zu   ", status, number);
    write_string(project_name(s), false);
    if (!obs->available) {
        printf("   %s\n", obs->why ? obs->why : "worktree unavailable");
        return;
    }
    if (obs->changed)
        fputs("   revision changed", stdout);
    char conflicts[32];
    conflict_label(&obs->now, ", ", conflicts);
    if (obs->now.staged < 0)
        printf("   %schanges unknown (%s)", conflicts,
               obs->now.scan == 1 ? "Git filters, run j doctor" :
               obs->now.scan == 2 ? "index flags may hide edits" :
               obs->now.scan == 3 ? "files outside the sparse checkout" :
               obs->now.scan ? "Git scan failed" : "files changed during inspection");
    else if (obs->now.staged || obs->now.modified || obs->now.untracked)
        printf("   %s%d staged, %d modified, %d new", conflicts, obs->now.staged,
               obs->now.modified, obs->now.untracked);
    if (obs->embedded)
        fputs(obs->embedded < 0 ? "   embedded repositories unknown" :
                                  "   embedded repository without its files", stdout);
    if (obs->submodules)
        fputs(obs->submodules < 0 ? "   submodule folders unknown" :
              obs->submodules == SUBMODULE_NO_COMMIT ? "   " NO_SUBMODULE_COMMIT :
              "   files in a submodule folder without a usable .git", stdout);
    if (obs->tracked)
        printf("   %u ahead, %u behind%s", obs->ahead, obs->behind,
               obs->local < 0 ? "   upstream address unknown" :
               obs->local ? "   upstream is a local path" : "");
    else if (obs->why)
        printf("   upstream unknown (%s)", obs->why);
    else
        fputs("   upstream unknown", stdout);
    if (!obs->operation.kind)
        fputs("   operation unknown", stdout);
    else if (strcmp(obs->operation.kind, "none"))
        printf("   unfinished %s", obs->operation.kind);
    if (obs->operation.autostash)
        fputs("   autostash pending", stdout);
    putchar('\n');
}

int sweep(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j sweep [--json]   Inspect up to 32 trusted, explicitly paused worktrees.\n"
             "Offline, current branches only. No live verification, transfer or saved notes.\n"
             "Exit 0 clean, 1 review, 2 incomplete, 64 invalid arguments.");
        return 0;
    }
    bool json = argc == 2 && !strcmp(argv[1], "--json");
    if (argc != 1 && !json) {
        fputs("Usage: j sweep [--json]\n", stderr);
        return 64;
    }
    struct history *h = malloc(sizeof *h);
    struct output *o = malloc(sizeof *o);
    bool memory = h && o;
    bool loaded = memory && !history_load(h);
    if (!loaded || !saved_git_allowed()) {
        if (json)
            puts("{\"schema\":1,\"offline\":true,\"projects\":null,\"exit_code\":2}");
        if (!memory)
            fputs("Cannot inspect sessions. Out of memory.\n", stderr);
        else if (!loaded)
            fputs("Cannot inspect sessions. Check private history.\n", stderr);
        else
            fprintf(stderr, "Cannot inspect sessions. Unset %s to run j sweep "
                            "without Git overrides.\n", saved_git_override());
        free(h);
        free(o);
        return 2;
    }
    if (json)
        fputs("{\"schema\":1,\"offline\":true,\"projects\":[", stdout);
    else
        puts("JALONNE   /   PAUSED PROJECTS   /   cached upstreams may be stale");
    int result = 0;
    bool changed = false;
    for (size_t i = 0; i < h->count; i++) {
        struct observation obs = {0};
        int code = sweep_inspect(&h->items[i], &obs, o);
        row(&h->items[i], &obs, i + 1, code, json);
        changed |= obs.available && obs.changed;
        if (code > result)
            result = code;
    }
    if (json)
        printf("],\"exit_code\":%d}\n", result);
    else if (!h->count)
        puts("Nothing to inspect. Use j pause in each project you want to review.");
    else {
        if (changed)
            puts("Revision changed: j resume N --changes lists committed paths (N is the row number).\n"
                 "j pause --keep-note from that checkout records the new revision and keeps the note.");
        puts("Cached upstream only. Push destination may differ.\n"
             "Run j departure inside a project for other branches, stashes and worktrees.");
    }
    free(o);
    free(h);
    return result;
}
