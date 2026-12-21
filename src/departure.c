#define _POSIX_C_SOURCE 200809L
#include "departure.h"
#include "report.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void changes(struct report *r, const char *id, int count)
{
    char detail[64];
    if (count < 0) {
        check(r, id, UNKNOWN, "worktree scan unavailable");
        return;
    }
    snprintf(detail, sizeof detail, "%d", count);
    check(r, id, count ? WARNING : PASS, detail);
}

static void branches(struct report *r, struct output *o, const struct session *s)
{
    /* Tab and LF cannot occur in ref names. Never print refs or remote URLs. */
    if (GIT(o, "for-each-ref",
            "--format=%(HEAD)%09%(upstream)%09%(upstream:trackshort)", "refs/heads")) {
        check(r, "branches", UNKNOWN, "cannot inspect cached tracking refs");
        return;
    }
    const char *current = NULL;
    enum state status = UNKNOWN;
    int missing = 0, ahead = 0, behind = 0, other = 0;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        char *sep = strchr(p, '\t');
        char *track = sep ? strchr(sep + 1, '\t') : NULL;
        if (!track || sep != p + 1 || (*p != '*' && *p != ' ')) {
            check(r, "branches", UNKNOWN, "unexpected Git reply");
            return;
        }
        *track++ = 0;
        bool remote = !strncmp(sep + 1, "refs/remotes/", 13);
        bool equal = remote && !strcmp(track, "=");
        bool local = remote && (!strcmp(track, ">") || !strcmp(track, "<>"));
        bool older = remote && !strcmp(track, "<");
        if (*p != '*') {
            other++;
            ahead += local;
            behind += older;
            missing += !equal && !local && !older;
            continue;
        }
        if (equal) {
            current = "matches cached upstream";
            status = PASS;
        } else if (local) {
            current = !strcmp(track, ">") ? "ahead of cached upstream" :
                                            "diverged from cached upstream";
            status = WARNING;
        } else if (older) {
            current = "behind cached upstream";
            status = WARNING;
        } else {
            current = "no usable cached remote upstream";
        }
    }
    if (!current)
        current = !s->head[0] ? "no local commit" :
                  !s->branch[0] ? "detached HEAD" : "branch unavailable";
    check(r, "current_branch", status, current);
    char summary[128];
    snprintf(summary, sizeof summary,
             "%d total, %d ahead or divergent, %d behind, %d without cached upstream",
             other, ahead, behind, missing);
    check(r, "other_branches", missing ? UNKNOWN : ahead || behind ? WARNING : PASS, summary);
    if (!r->json && (missing || ahead || behind))
        puts("         Review individual branches with git branch -vv");
}

static void inspect(struct report *r, struct output *o)
{
    struct session s = {0};
    if (snapshot(&s, o)) {
        check(r, "repository", UNKNOWN, "Git worktree unavailable");
        return;
    }
    changes(r, "staged", s.staged);
    changes(r, "modified", s.modified);
    changes(r, "untracked", s.untracked);
    if (GIT(o, "-C", s.root, "ls-files", "--unmerged", "-z"))
        check(r, "conflicts", UNKNOWN, "index unavailable");
    else
        check(r, "conflicts", o->len ? FAIL : PASS, o->len ? "unmerged entries" : "none");

    branches(r, o, &s);
    if (GIT(o, "rev-parse", "--is-shallow-repository") || strcmp(o->data, "false\n"))
        check(r, "history", UNKNOWN, "history may be incomplete");

    int rc = GIT(o, "show-ref", "--verify", "--quiet", "refs/stash");
    if (rc != 0 && rc != 1)
        check(r, "stash", UNKNOWN, "stash unavailable");
    else
        check(r, "stash", rc ? PASS : WARNING, rc ? "none" : "review git stash list");

    if (GIT(o, "worktree", "list", "--porcelain", "-z") || !o->len) {
        check(r, "worktrees", UNKNOWN, "worktree list unavailable");
        return;
    }
    int total = 0;
    for (size_t i = 0; i < o->len; i += strlen(o->data + i) + 1)
        total += !strncmp(o->data + i, "worktree ", 9);
    if (!total)
        check(r, "worktrees", UNKNOWN, "unexpected Git reply");
    else
        check(r, "worktrees", total > 1 ? WARNING : PASS,
              total > 1 ? "inspect other worktrees with git worktree list" : "current only");
}

int departure(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j departure [--json]\nCheck local work before switching machines.\n"
             "Only cached upstream refs are used. No network access or file transfer.\n"
             "Exit 0 no alerts, 1 review needed, 2 incomplete, 64 invalid usage.");
        return 0;
    }
    if (argc != 1 && (argc != 2 || strcmp(argv[1], "--json"))) {
        fputs("Usage: j departure [--json]\n", stderr);
        return 64;
    }
    struct report r = {.json = argc == 2};
    if (r.json)
        begin(&r);
    else
        puts("Jalonne | Departure check");
    check(&r, "live_remote", SKIPPED, "offline, cached refs may be stale");
    check(&r, "scope", SKIPPED, "ignored files and submodules excluded");
    struct output *o = malloc(sizeof *o);
    if (o)
        inspect(&r, o);
    else
        check(&r, "runtime", UNKNOWN, "out of memory");
    free(o);
    if (r.json)
        return end(&r);
    puts("Cached upstream only. Push destination may differ. Try j receipt.");
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r.code;
}
