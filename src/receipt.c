#define _POSIX_C_SOURCE 200809L
#include "snapshot.h"
#include "receipt.h"
#include "report.h"
#include "rules.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { WIDTH = 4096, MAX_PATHS = 64 };
struct options {
    char *remote, *branch, *tag, *spec, *expect;
    struct rules *rules;
    char *paths[MAX_PATHS];
    size_t count;
};

static const char help[] =
    "j receipt [--json] [--remote NAME] [--branch NAME | --tag NAME]\n"
    "          [--require PATH]... [--spec FILE] [--expect OID] [--offline]\n"
    "Defaults to the configured upstream or origin and the current branch.\n"
    "An explicit remote uses the current branch unless a target is given.\n"
    "Detached HEAD needs a branch or tag. Use only in trusted Git clones.\n"
    "Paths are literal, relative to the repository root. No builds or pushes.\n"
    "--expect compares the advertised commit to a full lowercase commit ID.\n"
    "  j receipt --require Makefile\n"
    "  j receipt --spec ~/handin.rules   (see j spec template)\n"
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

/* Prefer a process failure of the latest Git call over a claim about its cause. */
static const char *why(const char *otherwise)
{
    switch (git_last_failure()) {
    case GIT_TIMEOUT: return "Git check timed out";
    case GIT_OUTPUT_LIMIT: return "Git output limit exceeded";
    case GIT_NOT_STARTED: return "Git could not start";
    case GIT_KILLED: return "Git process was killed";
    case GIT_FAILED: return "Git process unavailable";
    case GIT_REFUSED:
    case GIT_COMPLETED: break;
    }
    return otherwise;
}

static bool worktree(struct report *r, struct output *o, struct session *s, const char *root)
{
    int rc = scan_changes(s, o, ".", root);
    /* Name the cause before the next Git call replaces it. */
    const char *cause = rc == 1 ? "external filters configured" :
                        rc == 2 ? "index flags may hide edits" :
                        rc == 3 ? "files outside the sparse checkout" :
                                  why("status unavailable");
    if (rc)
        index_conflicts(s, o, -1, ".");
    if (s->conflicts >= 0)
        check(r, "conflicts", s->conflicts ? FAIL : PASS,
              s->conflicts ? "unmerged entries" : "none");
    if (rc) {
        check(r, "worktree", UNKNOWN, cause);
        return false;
    }
    check(r, "staged", s->staged ? WARNING : PASS, s->staged ? "changes staged" : "none");
    check(r, "unstaged", s->modified ? WARNING : PASS,
          s->modified ? "changes present" : "none");
    check(r, "untracked", s->untracked ? WARNING : PASS,
          s->untracked ? "files present" : "none");
    return true;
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

struct destination {
    char branch[WIDTH], remote[WIDTH], ref[WIDTH];
};

static bool target(struct output *o, struct options *opt, struct destination *dst)
{
    char *branch = dst->branch, *remote = dst->remote, *ref = dst->ref;
    char merge[WIDTH] = "";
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
    return true;
}

/* Resolve the effective fetch and push destinations locally. Never include
 * these values in reports or pass them in arguments to another command. */
static bool destination_url(struct report *r, struct output *o, char *remote, char *url)
{
    char push[WIDTH];
    int rc = GIT(o, "remote", "get-url", "--all", "--", remote);
    if (rc) {
        if (r)
            check(r, "remote", rc == 2 ? FAIL : UNKNOWN, why(remote));
        return false;
    }
    if (!line(o, url, WIDTH) ||
        GIT(o, "remote", "get-url", "--push", "--all", "--", remote) ||
        !line(o, push, WIDTH) || strcmp(url, push)) {
        if (r)
            check(r, "remote", UNKNOWN, why("multiple or different fetch and push URLs"));
        return false;
    }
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
              rc == 2 ? "ref not advertised" : why("remote unavailable"));
        return false;
    }
    char base[65] = "", tag[65] = "";
    size_t ref_len = strlen(ref), peeled_len = strlen(peeled), pos = 0;
    bool tag_ref = !strncmp(ref, "refs/tags/", sizeof "refs/tags/" - 1);
    unsigned bases = 0, tags = 0;
    bool valid = o->len > 0;
    while (valid && pos < o->len) {
        const char *line = o->data + pos;
        const char *end = memchr(line, '\n', o->len - pos);
        size_t length = end ? (size_t)(end - line) : 0;
        const char *tab = end ? memchr(line, '\t', length) : NULL;
        valid = end && length && tab && tab != line &&
                !memchr(line, 0, length) &&
                !memchr(tab + 1, '\t', (size_t)(end - tab - 1));
        if (!valid)
            break;
        size_t oid_len = (size_t)(tab - line);
        char oid[65];
        if ((oid_len != 40 && oid_len != 64) || oid_len >= sizeof oid) {
            valid = false;
            break;
        }
        memcpy(oid, line, oid_len);
        oid[oid_len] = 0;
        const char *name = tab + 1;
        size_t name_len = (size_t)(end - name);
        if (!valid_oid(oid))
            valid = false;
        else if (name_len == ref_len && !memcmp(name, ref, ref_len)) {
            valid = ++bases == 1;
            if (valid)
                strcpy(base, oid);
        } else if (tag_ref && name_len == peeled_len &&
                   !memcmp(name, peeled, peeled_len)) {
            valid = ++tags == 1;
            if (valid)
                strcpy(tag, oid);
        } else
            valid = false;
        pos = (size_t)(end - o->data) + 1;
    }
    if (!valid || bases != 1 || tags > 1 ||
        (tags && strlen(tag) != strlen(base))) {
        check(r, "remote_commit", UNKNOWN, "exact target unresolved");
        return false;
    }
    strcpy(dest, tags ? tag : base);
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

/* Keep each argv within the adapter limit while preserving caller order.
 * Only a complete tree listing can establish that a regular file is absent. */
static void required(struct report *r, struct output *o, char *live, struct options *opt)
{
    enum { BATCH = 16 };
    for (size_t first = 0; first < opt->count; first += BATCH) {
        size_t count = opt->count - first;
        if (count > BATCH)
            count = BATCH;
        bool present[BATCH] = {false};
        char **paths = opt->paths + first;
        char *args[BATCH + 6] = {"ls-tree", "-z", "--full-tree", live, "--"};
        for (size_t j = 0; j < count; j++)
            args[5 + j] = paths[j];
        bool ok = live && !git_run(o, args);
        for (size_t pos = 0; ok && pos < o->len;) {
            const char *entry = o->data + pos;
            const char *tab = strchr(entry, '\t');
            size_t length = strlen(entry);
            if (!tab || pos + length >= o->len || tab - entry < 12 || !tab[1]) {
                ok = false;
                break;
            }
            if (!strncmp(entry, "100644 blob ", 12) || !strncmp(entry, "100755 blob ", 12))
                for (size_t j = 0; j < count; j++)
                    if (!strcmp(paths[j], tab + 1))
                        present[j] = true;
            pos += length + 1;
        }
        for (size_t j = 0; j < count; j++)
            check(r, "required_file", ok ? (present[j] ? PASS : FAIL) : UNKNOWN, paths[j]);
    }
}

static void inspect(struct report *r, struct output *o, struct options *opt, bool offline)
{
    char root[WIDTH], local[65], live[65], type[16], after[65];
    struct destination initial = {0}, final = {0};
    char *remote = initial.remote, *ref = initial.ref, fetch[WIDTH], final_fetch[WIDTH];
    if (GIT(o, "version")) {
        check(r, "git", UNKNOWN, why("Git 2.45 or newer required"));
        return;
    }
    if (worktree_root(o, ".", root, sizeof root)) {
        check(r, "repository", UNKNOWN, why("Git worktree unavailable"));
        return;
    }
    const char *name = strrchr(root, '/');
    check(r, "repository", PASS, name && name[1] ? name + 1 : root);
    int ignored = directory_ignored(o, root);
    if (ignored)
        check(r, "directory", ignored < 0 ? UNKNOWN : WARNING, ignored < 0 ?
              "cannot tell whether Git ignores this directory" :
              "files here are ignored by Git, not in this receipt. Run j departure here");
    bool has_head = resolve_commit(o, NULL, local);
    check(r, "head", has_head ? PASS : UNKNOWN, has_head ? local : why("no local commit"));
    struct session initial_worktree;
    bool worktree_known = worktree(r, o, &initial_worktree, root);
    check(r, "submodules", SKIPPED, "not inspected");
    bool known = false, typed = false, commit = false, queried = false;
    bool resolved = target(o, opt, &initial);
    if (!resolved) {
        check(r, "target", UNKNOWN, why("specify a valid remote and branch or tag"));
    } else {
        check(r, "target", PASS, ref);
        if (destination_url(r, o, remote, fetch)) {
            check(r, "remote", PASS, remote);
            if (offline)
                check(r, "remote_commit", UNKNOWN, "offline by request");
            else {
                queried = true;
                known = advertised(r, o, remote, ref, live);
            }
        }
    }
    if (known) {
        typed = !GIT(o, "cat-file", "-t", live) && line(o, type, sizeof type);
        commit = typed && !strcmp(type, "commit");
        if (typed && !commit) {
            check(r, "object", FAIL, "target does not resolve to a commit");
        } else if (!commit)
            check(r, "object", UNKNOWN, why("target object unavailable locally"));
    }
    if (opt->expect) {
        if (!known)
            check(r, "expected_commit", SKIPPED, "no advertised revision");
        else if (strcmp(opt->expect, live))
            check(r, "expected_commit", FAIL, "different advertised revision");
        else if (!typed)
            check(r, "expected_commit", SKIPPED, "commit type unverified");
        else if (!commit)
            check(r, "expected_commit", FAIL, "advertised object is not a commit");
        else
            check(r, "expected_commit", PASS, "matches advertised commit");
    }
    if (has_head && commit)
        compare(r, o, local, live);
    else {
        check(r, "revision", known && has_head && strcmp(local, live) ? FAIL : SKIPPED,
              known && has_head && strcmp(local, live) ? "different" : "no comparison");
        check(r, "unpushed", known && has_head ? UNKNOWN : SKIPPED, "no comparison");
    }
    required(r, o, commit ? live : NULL, opt);
    if (opt->rules)
        rules_check(opt->rules, r, o, commit ? live : NULL, false);
    else if (!opt->count)
        check(r, "required_file", SKIPPED, "no paths supplied");
    const char *snapshot_error = NULL;
    if (has_head && (!resolve_commit(o, NULL, after) || strcmp(local, after)))
        snapshot_error = "HEAD changed during inspection";
    else if (resolved && (!target(o, opt, &final) ||
                          strcmp(initial.branch, final.branch) ||
                          strcmp(initial.remote, final.remote) || strcmp(initial.ref, final.ref)))
        snapshot_error = "branch or target changed during inspection";
    else if (queried && (!destination_url(NULL, o, remote, final_fetch) ||
                         strcmp(fetch, final_fetch)))
        snapshot_error = "remote destination changed or unavailable";
    if (worktree_known) {
        struct session final_worktree;
        if (scan_changes(&final_worktree, o, ".", root) ||
            initial_worktree.staged != final_worktree.staged ||
            initial_worktree.modified != final_worktree.modified ||
            initial_worktree.untracked != final_worktree.untracked ||
            initial_worktree.conflicts != final_worktree.conflicts) {
            if (!snapshot_error)
                snapshot_error = "worktree changed or unavailable during inspection";
        }
    }
    if (snapshot_error)
        check(r, "snapshot", UNKNOWN, snapshot_error);
}

int receipt(int argc, char **argv)
{
    struct options opt = {0};
    struct report r = {0};
    bool offline = false;
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts(help);
        return 0;
    }
    for (int i = 1; i < argc; i++) {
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
            else if (!strcmp(arg, "--expect") && !opt.expect && valid_oid(argv[i]))
                opt.expect = argv[i];
            else if (!strcmp(arg, "--spec") && !opt.spec)
                opt.spec = argv[i];
            else if (!strcmp(arg, "--require") && opt.count < MAX_PATHS && valid_path(argv[i]))
                opt.paths[opt.count++] = argv[i];
            else
                goto usage;
        }
    }
    if (opt.spec) {
        opt.rules = malloc(sizeof *opt.rules);
        if (!opt.rules)
            return 2;
        if (rules_load(opt.rules, opt.spec)) {
            free(opt.rules);
            return 64;
        }
    }
    begin(&r);
    struct output *out = malloc(sizeof *out);
    if (!out)
        check(&r, "runtime", UNKNOWN, "out of memory");
    else
        inspect(&r, out, &opt, offline);
    free(out);
    free(opt.rules);
    return end(&r);
usage:
    fputs("Invalid arguments. See j receipt --help.\n", stderr);
    return 64;
}
