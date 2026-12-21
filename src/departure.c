#define _POSIX_C_SOURCE 200809L
#include "departure.h"
#include "report.h"
#include "snapshot.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define DEPARTURE_GIT(out, dirfd, path, ...) \
    ((dirfd) >= 0 ? GIT_AT((out), (dirfd), __VA_ARGS__) : \
                    GIT((out), "-C", (char *)(path), __VA_ARGS__))

struct worktree_identity {
    dev_t root_device;
    ino_t root_inode;
    dev_t marker_device;
    ino_t marker_inode;
    bool marker_directory;
};

static bool worktree_identity(const char *root, struct worktree_identity *identity)
{
    struct stat root_status, marker_status;
    char marker[sizeof ((struct session *)0)->root + 5];
    int n = snprintf(marker, sizeof marker, "%s/.git", root);
    if (n < 0 || (size_t)n >= sizeof marker || lstat(root, &root_status) ||
        !S_ISDIR(root_status.st_mode) || lstat(marker, &marker_status) ||
        (!S_ISDIR(marker_status.st_mode) && !S_ISREG(marker_status.st_mode)))
        return false;
    *identity = (struct worktree_identity){
        .root_device = root_status.st_dev,
        .root_inode = root_status.st_ino,
        .marker_device = marker_status.st_dev,
        .marker_inode = marker_status.st_ino,
        .marker_directory = S_ISDIR(marker_status.st_mode),
    };
    return true;
}

static bool worktree_unchanged(const char *root, const struct worktree_identity *before)
{
    struct worktree_identity after;
    return worktree_identity(root, &after) &&
           after.root_device == before->root_device &&
           after.root_inode == before->root_inode &&
           after.marker_device == before->marker_device &&
           after.marker_inode == before->marker_inode &&
           after.marker_directory == before->marker_directory;
}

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

static void branches(struct report *r, struct output *o, const struct session *s,
                     const char *path, int dirfd)
{
    /* Tab and LF cannot occur in ref names. Never print refs or remote URLs. */
    if (DEPARTURE_GIT(o, dirfd, path, "for-each-ref",
                      "--format=%(HEAD)%09%(upstream)%09%(upstream:trackshort)",
                      "refs/heads")) {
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

static void inspect(struct report *r, struct output *o, const char *path, int dirfd)
{
    struct session s = {0};
    int snapshot = dirfd >= 0 ? snapshot_at_fd(&s, o, dirfd, path) :
                                snapshot_at(&s, o, path);
    if (snapshot) {
        check(r, "repository", UNKNOWN, "Git worktree unavailable");
        return;
    }
    changes(r, "staged", s.staged);
    changes(r, "modified", s.modified);
    changes(r, "untracked", s.untracked);
    if (DEPARTURE_GIT(o, dirfd, s.root, "ls-files", "--unmerged", "-z"))
        check(r, "conflicts", UNKNOWN, "index unavailable");
    else
        check(r, "conflicts", o->len ? FAIL : PASS, o->len ? "unmerged entries" : "none");

    branches(r, o, &s, path, dirfd);
    if (DEPARTURE_GIT(o, dirfd, path, "rev-parse", "--is-shallow-repository") ||
        strcmp(o->data, "false\n"))
        check(r, "history", UNKNOWN, "history may be incomplete");

    int rc = DEPARTURE_GIT(o, dirfd, path, "show-ref", "--verify", "--quiet",
                           "refs/stash");
    if (rc != 0 && rc != 1)
        check(r, "stash", UNKNOWN, "stash unavailable");
    else
        check(r, "stash", rc ? PASS : WARNING, rc ? "none" : "review git stash list");

    if (DEPARTURE_GIT(o, dirfd, path, "worktree", "list", "--porcelain", "-z") ||
        !o->len) {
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

static void inspect_saved(struct report *r, struct output *o, const char *project)
{
    struct history *h = malloc(sizeof *h);
    if (!h || history_load(h)) {
        check(r, "project", UNKNOWN, "cannot read private history");
        free(h);
        return;
    }
    size_t number = history_project(h, project);
    if (!number)
        check(r, "project", FAIL, "no unique saved project. Check j recent or use a longer path");
    else if (!saved_git_allowed())
        check(r, "project", UNKNOWN, "Git path overrides prevent saved project checks");
    else if (!saved_root_accessible(h->items[number - 1].root))
        check(r, "repository", UNKNOWN, "saved worktree unavailable");
    else {
        const char *root = h->items[number - 1].root;
        struct worktree_identity identity;
        if (!worktree_identity(root, &identity))
            check(r, "repository", UNKNOWN, "saved worktree unavailable");
        else {
            int fd = open(root, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
            struct stat opened;
            bool pinned = fd >= 0 && !fstat(fd, &opened) && S_ISDIR(opened.st_mode) &&
                          opened.st_dev == identity.root_device &&
                          opened.st_ino == identity.root_inode &&
                          worktree_unchanged(root, &identity);
            if (!pinned)
                check(r, "repository", UNKNOWN, "saved worktree changed before inspection");
            else {
                if (!r->json)
                    puts("Run follow-up commands in the selected worktree. Check its push destination.");
                inspect(r, o, root, fd);
                if (!worktree_unchanged(root, &identity))
                    check(r, "repository", UNKNOWN, "saved worktree changed during inspection");
            }
            if (fd >= 0)
                close(fd);
        }
    }
    free(h);
}

int departure(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j departure [--project NAME | --project=NAME] [--json]\n"
             "Check local work before switching machines.\n"
             "Use --project for a unique, trusted paused worktree.\n"
             "Only cached upstream refs are used. No network access or file transfer.\n"
             "Exit 0 no alerts, 1 review or no unique project, 2 incomplete, 64 invalid usage.");
        return 0;
    }
    struct report r = {0};
    const char *project = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--json") && !r.json)
            r.json = true;
        else if (!project &&
                 !strncmp(argv[i], "--project=", sizeof "--project=" - 1) &&
                 argv[i][sizeof "--project=" - 1])
            project = argv[i] + sizeof "--project=" - 1;
        else if (!strcmp(argv[i], "--project") && !project &&
                 i + 1 < argc && *argv[i + 1] && argv[i + 1][0] != '-')
            project = argv[++i];
        else {
            fputs("Usage: j departure [--project NAME | --project=NAME] [--json]\n", stderr);
            return 64;
        }
    }
    if (r.json)
        begin(&r);
    else
        puts("Jalonne | Departure check");
    check(&r, "live_remote", SKIPPED, "offline, cached refs may be stale");
    check(&r, "scope", SKIPPED, "ignored files and submodules excluded");
    struct output *o = malloc(sizeof *o);
    if (!o)
        check(&r, "runtime", UNKNOWN, "out of memory");
    else if (project)
        inspect_saved(&r, o, project);
    else
        inspect(&r, o, ".", -1);
    free(o);
    if (r.json)
        return end(&r);
    if (!project)
        puts("Cached upstream only. Push destination may differ. Try j receipt.");
    else if (!r.code)
        puts("Cached upstream only. Push destination may differ. Run j receipt there.");
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : r.code;
}
