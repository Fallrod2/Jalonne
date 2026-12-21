#define _POSIX_C_SOURCE 200809L
#include "git.h"
#include "report.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { WIDTH = 4096, MAX_PATHS = 64 };
struct options {
    char *remote, *branch, *tag;
    char *paths[MAX_PATHS];
    size_t count;
};

static const char help[] =
    "j receipt [--json] [--remote NAME] [--branch NAME | --tag NAME]\n"
    "          [--require PATH]... [--offline]\n"
    "Defaults to the configured upstream or origin and the current branch.\n"
    "An explicit remote uses the current branch unless a target is given.\n"
    "Detached HEAD needs a branch or tag. Use only in trusted Git clones.\n"
    "Paths are literal, relative to the repository root. No builds or pushes.\n"
    "  j receipt --require Makefile\n"
    "  j receipt --tag submission --json\n"
    "Exit 0 clean, 1 mismatch or warning, 2 incomplete, 64 invalid usage.\n"
    "A receipt cannot verify academic acceptance.";

static bool valid_path(const char *p)
{
    while (*p) {
        size_t n = strcspn(p, "/");
        if (!n || (n == 1 && *p == '.') || (n == 2 && !strncmp(p, "..", 2)))
            return false;
        if (!p[n])
            return true;
        p += n + 1;
    }
    return false;
}

static bool name_ok(const char *s)
{
    return *s && *s != '-' && strcmp(s, ".") &&
           strspn(s, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                     "0123456789._-") == strlen(s) && strlen(s) < WIDTH;
}

static bool line(struct output *o, char *dest, size_t size)
{
    if (o->len < 2 || o->len > size || o->data[o->len - 1] != '\n' ||
        memchr(o->data, '\n', o->len - 1) || memchr(o->data, 0, o->len))
        return false;
    memcpy(dest, o->data, o->len - 1);
    dest[o->len - 1] = 0;
    return true;
}

static bool oid(const char *s)
{
    size_t n = strlen(s);
    return (n == 40 || n == 64) && strspn(s, "0123456789abcdef") == n;
}

static bool head(struct output *o, char *dest)
{
    return !GIT(o, "rev-parse", "--verify", "HEAD^{commit}") &&
           line(o, dest, 65) && oid(dest);
}

static void worktree(struct report *r, struct output *o)
{
    int filters = GIT(o, "config", "--name-only", "--get-regexp",
                      "^filter\\..*\\.(clean|process)$");
    if (filters != 1 || GIT(o, "status", "--porcelain=v1", "-z", "--no-renames",
                             "--untracked-files=all", "--ignore-submodules=all")) {
        check(r, "worktree", UNKNOWN, filters == 0 ? "external filters configured" :
                                                   "status unavailable");
        return;
    }
    bool staged = false, modified = false, untracked = false;
    for (size_t i = 0; i < o->len;) {
        char *p = o->data + i;
        size_t n = strlen(p);
        if (n < 4 || i + n >= o->len || p[2] != ' ') {
            check(r, "worktree", UNKNOWN, "malformed status");
            return;
        }
        if (!strncmp(p, "??", 2))
            untracked = true;
        else {
            staged |= p[0] != ' ';
            modified |= p[1] != ' ';
        }
        i += n + 1;
    }
    check(r, "staged", staged ? WARNING : PASS, staged ? "changes staged" : "none");
    check(r, "unstaged", modified ? WARNING : PASS, modified ? "changes present" : "none");
    check(r, "untracked", untracked ? WARNING : PASS, untracked ? "files present" : "none");
}

/* Read a single configured value. Multiple values are ambiguous. */
static bool setting(struct output *o, char *branch, const char *suffix, char *dest)
{
    char key[WIDTH + 32];
    if (branch)
        snprintf(key, sizeof key, "branch.%s.%s", branch, suffix);
    else
        snprintf(key, sizeof key, "%s", suffix);
    int rc = GIT(o, "config", "--get-all", key);
    return rc == 1 || (rc == 0 && line(o, dest, WIDTH));
}

static bool target(struct report *r, struct output *o, struct options *opt,
                   char *remote, char *ref)
{
    char branch[WIDTH] = "", merge[WIDTH] = "";
    int rc = GIT(o, "symbolic-ref", "--quiet", "HEAD");
    if ((rc == 0 && (!line(o, branch, WIDTH) || strncmp(branch, "refs/heads/", 11))) ||
        (rc != 0 && rc != 1))
        return false;
    if (*branch && !opt->remote) {
        if (!setting(o, branch + 11, "remote", remote) ||
            (!opt->tag && !opt->branch && !setting(o, branch + 11, "merge", merge)))
            return false;
    }
    if (opt->remote)
        strcpy(remote, opt->remote);
    else if (!*remote)
        strcpy(remote, "origin");
    if (!name_ok(remote))
        return false;
    if (!opt->remote) {
        char push_remote[WIDTH] = "";
        if ((*branch && !setting(o, branch + 11, "pushRemote", push_remote)) ||
            (!*push_remote && !setting(o, NULL, "remote.pushDefault", push_remote)) ||
            (*push_remote && strcmp(push_remote, remote)))
            return false;
    }
    if (opt->tag || opt->branch) {
        int n = snprintf(ref, WIDTH, "%s%s", opt->tag ? "refs/tags/" : "refs/heads/",
                         opt->tag ? opt->tag : opt->branch);
        if (n < 0 || n >= WIDTH)
            return false;
    } else {
        if (!*branch || (*merge && strncmp(merge, "refs/heads/", 11)))
            return false;
        strcpy(ref, *merge ? merge : branch);
    }
    if (GIT(o, "check-ref-format", ref))
        return false;
    check(r, "target", PASS, ref);
    return true;
}

static bool advertised(struct report *r, struct output *o, char *remote,
                       char *ref, char *dest)
{
    char peeled[WIDTH + 4];
    snprintf(peeled, sizeof peeled, "%s^{}", ref);
    int rc = GIT(o, "ls-remote", "--exit-code", "--", remote, ref, peeled);
    if (rc) {
        check(r, "remote_commit", rc == 2 ? FAIL : UNKNOWN,
              rc == 2 ? "ref not advertised" : "remote unavailable");
        return false;
    }
    char *base = NULL, *tag = NULL, *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        char *tab = strchr(p, '\t');
        if (!tab)
            continue;
        *tab++ = 0;
        if (!strcmp(tab, ref))
            base = p;
        else if (!strcmp(tab, peeled))
            tag = p;
    }
    if (!base || !oid(base) || (tag && !oid(tag))) {
        check(r, "remote_commit", UNKNOWN, "exact target unresolved");
        return false;
    }
    strcpy(dest, tag ? tag : base);
    check(r, "remote_commit", PASS, dest);
    return true;
}

static void compare(struct report *r, struct output *o, char *local, char *live)
{
    if (!strcmp(local, live)) {
        check(r, "revision", PASS, "synchronized");
        check(r, "unpushed", PASS, "none");
        return;
    }
    int ahead = GIT(o, "merge-base", "--is-ancestor", live, local);
    int behind = GIT(o, "merge-base", "--is-ancestor", local, live);
    bool complete = !GIT(o, "rev-parse", "--is-shallow-repository") &&
                    !strcmp(o->data, "false\n");
    if (behind == 0) {
        check(r, "revision", FAIL, "behind");
        check(r, "unpushed", PASS, "none");
    } else if (ahead == 0 || (ahead == 1 && behind == 1 && complete)) {
        check(r, "revision", FAIL, ahead == 0 ? "ahead" : "divergent");
        check(r, "unpushed", FAIL, "HEAD absent from target history");
    } else {
        check(r, "revision", FAIL, "different");
        check(r, "unpushed", UNKNOWN, "insufficient history");
    }
}

static void required(struct report *r, struct output *o, char *live, char *path)
{
    enum state status = UNKNOWN;
    if (live && !GIT(o, "ls-tree", "-z", "--full-tree", live, "--", path)) {
        char *tab = strchr(o->data, '\t');
        if (!o->len)
            status = FAIL;
        else if (tab && !strcmp(tab + 1, path))
            status = !strncmp(o->data, "100", 3) ? PASS : FAIL;
    }
    check(r, "required_file", status, path);
}

static void inspect(struct report *r, struct output *o, struct options *opt, bool offline)
{
    char root[WIDTH], local[65], live[65], type[16], after[65];
    char remote[WIDTH] = "", ref[WIDTH] = "", fetch[WIDTH], push[WIDTH];
    if (GIT(o, "version")) {
        check(r, "git", UNKNOWN, "Git 2.45 or newer required");
        return;
    }
    if (GIT(o, "rev-parse", "--show-toplevel") || !line(o, root, sizeof root)) {
        check(r, "repository", UNKNOWN, "Git worktree unavailable");
        return;
    }
    const char *name = strrchr(root, '/');
    check(r, "repository", PASS, name && name[1] ? name + 1 : root);
    bool has_head = head(o, local);
    check(r, "head", has_head ? PASS : UNKNOWN, has_head ? local : "no local commit");
    worktree(r, o);
    check(r, "submodules", SKIPPED, "not inspected");
    bool known = false, commit = false;
    if (!target(r, o, opt, remote, ref)) {
        check(r, "target", UNKNOWN, "specify a valid remote and branch or tag");
    } else {
        int rc = GIT(o, "remote", "get-url", "--all", "--", remote);
        if (rc) {
            check(r, "remote", rc == 2 ? FAIL : UNKNOWN, remote);
        } else if (!line(o, fetch, WIDTH) ||
                   GIT(o, "remote", "get-url", "--push", "--all", "--", remote) ||
                   !line(o, push, WIDTH) || strcmp(fetch, push)) {
            check(r, "remote", UNKNOWN, "multiple or different fetch and push URLs");
        } else {
            check(r, "remote", PASS, remote);
            if (offline)
                check(r, "remote_commit", UNKNOWN, "offline by request");
            else
                known = advertised(r, o, remote, ref, live);
        }
    }
    if (known) {
        commit = !GIT(o, "cat-file", "-t", live) && line(o, type, sizeof type);
        if (commit && strcmp(type, "commit")) {
            commit = false;
            check(r, "object", FAIL, "target does not resolve to a commit");
        } else if (!commit)
            check(r, "object", UNKNOWN, "target object unavailable locally");
    }
    if (has_head && commit)
        compare(r, o, local, live);
    else {
        check(r, "revision", known && has_head && strcmp(local, live) ? FAIL : SKIPPED,
              known && has_head && strcmp(local, live) ? "different" : "no comparison");
        check(r, "unpushed", known && has_head ? UNKNOWN : SKIPPED, "no comparison");
    }
    for (size_t i = 0; i < opt->count; i++)
        required(r, o, commit ? live : NULL, opt->paths[i]);
    if (!opt->count)
        check(r, "required_file", SKIPPED, "no paths supplied");
    if (has_head && (!head(o, after) || strcmp(local, after)))
        check(r, "snapshot", UNKNOWN, "HEAD changed during inspection");
}

int main(int argc, char **argv)
{
    struct options opt = {0};
    struct report r = {0};
    bool offline = false;
    if (argc == 1 || !strcmp(argv[1], "--help") ||
        (argc == 3 && !strcmp(argv[1], "receipt") && !strcmp(argv[2], "--help"))) {
        puts(help);
        return 0;
    }
    if (strcmp(argv[1], "receipt"))
        goto usage;
    for (int i = 2; i < argc; i++) {
        char *arg = argv[i];
        if (!strcmp(arg, "--json"))
            r.json = true;
        else if (!strcmp(arg, "--offline"))
            offline = true;
        else {
            if (++i >= argc || !*argv[i] || !strncmp(argv[i], "--", 2))
                goto usage;
            if (!strcmp(arg, "--remote") && !opt.remote && name_ok(argv[i]))
                opt.remote = argv[i];
            else if (!strcmp(arg, "--branch") && !opt.branch && !opt.tag)
                opt.branch = argv[i];
            else if (!strcmp(arg, "--tag") && !opt.tag && !opt.branch)
                opt.tag = argv[i];
            else if (!strcmp(arg, "--require") && opt.count < MAX_PATHS && valid_path(argv[i]))
                opt.paths[opt.count++] = argv[i];
            else
                goto usage;
        }
    }
    begin(&r);
    struct output *out = malloc(sizeof *out);
    if (!out)
        check(&r, "runtime", UNKNOWN, "out of memory");
    else
        inspect(&r, out, &opt, offline);
    free(out);
    return end(&r);
usage:
    fputs("Invalid arguments. See j receipt --help.\n", stderr);
    return 64;
}
