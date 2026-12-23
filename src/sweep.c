#define _XOPEN_SOURCE 700
#include "sweep.h"
#include "snapshot.h"
#include "workspace.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

const char *sweep_status(int code)
{
    return code == 2 ? "UNKNOWN" : code ? "REVIEW" : "CLEAN";
}

int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o)
{
    memset(obs, 0, sizeof *obs);
    struct saved_worktree worktree;
    if (saved_worktree_open(&worktree, saved->root) != SAVED_WORKTREE_AVAILABLE)
        return 2;
    int result = 2;
    obs->available = !snapshot_at_fd(&obs->now, o, worktree.fd, saved->root);
    if (!obs->available)
        goto done;
    const struct session *s = &obs->now;
    obs->changed = strcmp(s->branch, saved->branch) || strcmp(s->head, saved->head);
    obs->tracked = *s->head && *s->branch &&
        !cached_counts_at_fd(o, worktree.fd, &obs->ahead, &obs->behind);
    obs->embedded = embedded_repositories(o, worktree.fd, saved->root);
    if (pending_operation(&obs->operation, o, worktree.fd) || s->staged < 0 ||
        !obs->tracked || obs->embedded < 0)
        goto done;
    if (obs->changed || obs->ahead || obs->behind || s->staged || s->modified ||
        s->untracked || obs->embedded || operation_pending(&obs->operation)) {
        result = 1;
        goto done;
    }
    /* Count again so an edit saved after the first scan cannot look clean. The
     * branch and commit check stays last to cover this scan as well. */
    struct session again;
    if (snapshot_at_fd(&again, o, worktree.fd, saved->root) ||
        again.staged || again.modified || again.untracked) {
        obs->now.staged = obs->now.modified = obs->now.untracked = -1;
        goto done;
    }
    /* Never report a clean result across a branch or commit transition. */
    if (GIT_AT(o, worktree.fd, "symbolic-ref", "--quiet", "HEAD") ||
        o->len != strlen(s->branch) + 12 || strncmp(o->data, "refs/heads/", 11) ||
        strncmp(o->data + 11, s->branch, strlen(s->branch)) ||
        GIT_AT(o, worktree.fd, "rev-parse", "--verify", "HEAD^{commit}") ||
        o->len != strlen(s->head) + 1 || strncmp(o->data, s->head, strlen(s->head)))
        obs->tracked = false;
    else
        result = 0;
done:
    if (saved_worktree_unchanged(&worktree, saved->root) != SAVED_WORKTREE_AVAILABLE) {
        obs->tracked = false;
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
            session_json(&obs->now, false);
        else
            fputs("null", stdout);
        printf(",\"changed\":%s,\"cached_upstream\":",
               !obs->available ? "null" : obs->changed ? "true" : "false");
        if (obs->tracked)
            printf("{\"ahead\":%u,\"behind\":%u}", obs->ahead, obs->behind);
        else
            fputs("null", stdout);
        if (obs->operation.kind)
            printf(",\"operation\":{\"kind\":\"%s\",\"autostash\":%s}",
                   obs->operation.kind, obs->operation.autostash ? "true" : "false");
        else
            fputs(",\"operation\":null", stdout);
        printf(",\"embedded_repos\":%s}", !obs->available || obs->embedded < 0 ? "null" :
               obs->embedded ? "true" : "false");
        return;
    }
    printf("%-8s  j resume %-2zu   ", status, number);
    write_string(project_name(s), false);
    if (!obs->available) {
        puts("   worktree unavailable");
        return;
    }
    if (obs->changed)
        fputs("   revision changed", stdout);
    if (obs->now.staged < 0)
        fputs("   changes unknown", stdout);
    else if (obs->now.staged || obs->now.modified || obs->now.untracked)
        printf("   %d staged, %d modified, %d new", obs->now.staged,
               obs->now.modified, obs->now.untracked);
    if (obs->embedded)
        fputs(obs->embedded < 0 ? "   embedded repositories unknown" :
                                  "   embedded repository without its files", stdout);
    if (obs->tracked)
        printf("   %u ahead, %u behind", obs->ahead, obs->behind);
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
    if (!h || !o || history_load(h) || !saved_git_allowed()) {
        if (json)
            puts("{\"schema\":1,\"offline\":true,\"projects\":null,\"exit_code\":2}");
        fputs("Cannot inspect sessions. Check private history and Git path overrides.\n", stderr);
        free(h);
        free(o);
        return 2;
    }
    if (json)
        fputs("{\"schema\":1,\"offline\":true,\"projects\":[", stdout);
    else
        puts("JALONNE   /   PAUSED PROJECTS   /   cached upstreams may be stale");
    int result = 0;
    for (size_t i = 0; i < h->count; i++) {
        struct observation obs = {0};
        int code = sweep_inspect(&h->items[i], &obs, o);
        row(&h->items[i], &obs, i + 1, code, json);
        if (code > result)
            result = code;
    }
    if (json)
        printf("],\"exit_code\":%d}\n", result);
    else if (!h->count)
        puts("Nothing to inspect. Use j pause in each project you want to review.");
    else
        puts("Cached upstream only. Push destination may differ.\n"
             "Run j departure inside a project for other branches, stashes and worktrees.");
    free(o);
    free(h);
    return result;
}
