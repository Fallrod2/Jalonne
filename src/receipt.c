#define _POSIX_C_SOURCE 200809L
#include "snapshot.h"
#include "departure.h"
#include "links.h"
#include "missing.h"
#include "modules.h"
#include "names.h"
#include "receipt.h"
#include "report.h"
#include "rules.h"
#include "https.h"
#include "lfs.h"
#include "ssh.h"
#include <errno.h>
#include <fcntl.h>
#include <pwd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

enum { WIDTH = 4096, MAX_PATHS = 64 };
struct options {
    char *remote, *branch, *tag, *spec, *expect;
    struct rules *rules;
    char *paths[MAX_PATHS];
    size_t count;
};

static const char help[] =
    "j receipt [--json] [--remote NAME] [--branch NAME | --tag NAME]\n"
    "          [--require PATH | --require=PATH]... [--spec FILE]\n"
    "          [--expect OID] [--offline]\n"
    "Defaults to the configured upstream or origin and the current branch.\n"
    "An explicit remote uses the current branch unless a target is given.\n"
    "Without --remote, --branch NAME uses the remote set for local branch NAME.\n"
    "If it has none, and for --tag, the current branch or your only remote decides.\n"
    "If a remote is not configured, list yours with git remote -v and pass\n"
    "--remote NAME.\n"
    "Detached HEAD needs a branch or tag. Use only in trusted Git clones.\n"
    "Paths are literal, relative to the repository root, without ./ or a\n"
    "final /. Use --require=PATH for a name that starts with --.\n"
    "No builds or pushes.\n"
    "--expect compares the advertised commit to a full lowercase commit ID.\n"
    "  j receipt --require Makefile\n"
    "  j receipt --spec ~/handin.rules   (see j spec template)\n"
    "  j receipt --tag submission --json\n"
    "Exit 0 clean, 1 mismatch or warning, 2 incomplete, 64 invalid usage.\n"
    "A receipt cannot verify academic acceptance.";

bool valid_path(const char *p)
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
    return git_problem(otherwise);
}

/* HEAD still resolves to an ID, or its ref is invalid, when a commit exists but
 * cannot be read. Only a branch without any ID has no commit. */
static const char *head_problem(struct output *o)
{
    const char *cause = why(NULL);
    if (cause)
        return cause;
    bool unborn = !GIT(o, "symbolic-ref", "--quiet", "HEAD") &&
                  GIT(o, "rev-parse", "--verify", "--quiet", "HEAD") == 1;
    return unborn ? "no local commit" : why("current commit unreadable");
}

/* in holds the index links listed before the scan. has_head tells that HEAD has a commit. */
static bool worktree(struct report *r, struct output *o, struct session *s, const char *root,
                     const struct inspection *in, bool has_head)
{
    int rc = scan_changes(s, o, ".", root);
    /* Name the cause before the next Git call replaces it. */
    const char *cause = !rc ? NULL : rc == -1 ? why(scan_cause(s)->why.text) :
                                                scan_cause(s)->why.text;
    if (rc)
        index_conflicts(s, o, -1, ".");
    if (s->conflicts >= 0)
        check(r, "conflicts", s->conflicts ? FAIL : PASS,
              s->conflicts ? "unmerged entries" : "none");
    /* A Git process failure is its own cause and gets no other advice. */
    if (has_head && (rc ? rc > 0 : s->staged) && index_missing(root))
        r->hint = "do not commit, it would delete every file: Git has no index here, as after "
                  "a failed checkout; save any file of your own elsewhere, then run "
                  RESTORE_ALL;
    if (rc) {
        check(r, "worktree", UNKNOWN, cause);
        return false;
    }
    check(r, "staged", s->staged ? WARNING : PASS, s->staged ? "changes staged" : "none");
    check(r, "unstaged", s->modified ? WARNING : PASS,
          s->modified ? "changes present" : "none");
    check(r, "untracked", s->untracked ? WARNING : PASS,
          s->untracked ? "files present" : "none");
    char detail[80];
    if (!inspection_no_links(in) && submodule_changes(o, -1, ".", s, detail)) {
        r->hint = SUBMODULE_CHANGES_HINT;
        check(r, "submodule_changes", SKIPPED, detail);
    }
    return true;
}

/* A finished resolution can look clean while Git still holds other edits. Silent
 * without such work, unlike departure, so that other reports stay as they are. */
static void unfinished(struct report *r, struct output *o)
{
    struct operation op;
    char detail[80];
    int rc = pending_operation(&op, o, -1);
    if (!rc && !operation_pending(&op))
        return;
    operation_text(&op, sizeof detail, detail);
    check(r, "operation", rc ? UNKNOWN : WARNING, rc ? why(detail) : detail);
}

/* Like Git, take the last value of a single-valued key. Git keeps every
 * branch.NAME.merge, so several of those remain ambiguous. */
static bool setting(struct output *o, char *branch, const char *suffix, char *dest)
{
    char key[WIDTH + 32];
    if (branch)
        snprintf(key, sizeof key, "branch.%s.%s", branch, suffix);
    else
        snprintf(key, sizeof key, "%s", suffix);
    int rc = GIT(o, "config", strcmp(suffix, "merge") ? "--get" : "--get-all", key);
    return rc == 1 || (rc == 0 && line(o, dest, WIDTH));
}

/* Whether one push refspec sends the current branch to a ref other than the
 * inferred branch ref. A refspec for other sources redirects nothing. */
static bool redirects(const char *spec, const char *branch, const char *ref)
{
    spec += *spec == '+';
    if (!strcmp(spec, ":")) /* Matching branches keep their names. */
        return strcmp(branch, ref);
    const char *colon = strrchr(spec, ':'), *dst = colon ? colon + 1 : branch;
    size_t src = colon ? (size_t)(colon - spec) : strlen(spec), length = strlen(branch);
    const char *star = memchr(spec, '*', src);
    char expanded[WIDTH];
    if (star) {
        size_t head = (size_t)(star - spec), tail = src - head - 1;
        if (length < head + tail || strncmp(branch, spec, head) ||
            strncmp(branch + length - tail, star + 1, tail))
            return false;
        const char *out = colon ? strchr(dst, '*') : NULL;
        if (out) {
            int n = snprintf(expanded, sizeof expanded, "%.*s%.*s%s", (int)(out - dst), dst,
                             (int)(length - head - tail), branch + head, out + 1);
            if (n < 0 || n >= WIDTH)
                return true;
            dst = expanded;
        }
    } else {
        const char *names[] = {"HEAD", "@", branch, branch + 5, branch + 11};
        size_t i = 0;
        while (i < 5 && (strlen(names[i]) != src || strncmp(spec, names[i], src)))
            i++;
        if (i == 5)
            return false;
        if (!colon)
            dst = branch;
    }
    /* Git also accepts the heads/NAME and NAME forms of a branch destination. */
    return strcmp(dst, ref) && strcmp(dst, ref + 5) && strcmp(dst, ref + 11);
}

/* Whether this push.default value goes by the local branch name. */
static bool pushes_by_name(const char *mode)
{
    return !strcmp(mode, "current") || !strcmp(mode, "matching");
}

/* Explain why a plain `git push` may not update the inferred ref, or return
 * NULL. Push refspecs take precedence over push.default. */
static const char *redirected(struct output *o, char *branch, const char *remote,
                              const char *ref, bool *unread)
{
    static const char elsewhere[] = "git push updates another ref; use --branch or --tag";
    char key[WIDTH + 32], mode[WIDTH] = "";
    snprintf(key, sizeof key, "remote.%s.push", remote);
    int rc = GIT(o, "config", "--null", "--get-all", key);
    if (!rc && o->len && !o->data[o->len - 1]) { /* Else unread: Git exits 1 for none. */
        for (size_t pos = 0; pos < o->len; pos += strlen(o->data + pos) + 1)
            if (redirects(o->data + pos, branch, ref))
                return elsewhere;
        return NULL;
    }
    if (rc != 1 || (strcmp(branch, ref) && !setting(o, NULL, "push.default", mode))) {
        *unread = true;
        return "push settings unreadable; use --branch or --tag";
    }
    return pushes_by_name(mode) ? elsewhere : NULL;
}

struct destination {
    char branch[WIDTH], remote[WIDTH], ref[WIDTH];
    const char *problem; /* Fixed text. Set only when target() fails. */
    bool unread;         /* target() failed without a complete answer from Git. */
};

/* The remote of a tag or a named branch when no branch setting gives one: the only one
 * with an address, else origin. Tell whether several have one. False when Git cannot
 * list them. */
static bool default_remote(struct output *o, char *remote, bool *several)
{
    strcpy(remote, "origin");
    int rc = GIT(o, "config", "--null", "--name-only", "--get-regexp", "^remote\\..*\\.url$");
    if (rc)
        return rc == 1; /* Git exits 1 when there is none. */
    size_t length = strlen(o->data);
    if (length < sizeof "remote..url" || length >= WIDTH || o->data[o->len - 1])
        return false;
    for (size_t at = length + 1; at < o->len; at += strlen(o->data + at) + 1)
        if (strcmp(o->data, o->data + at)) { /* A remote can have several addresses. */
            *several = true;
            return true;
        }
    length -= sizeof "remote..url" - 1;
    memcpy(remote, o->data + sizeof "remote." - 1, length);
    remote[length] = 0;
    return true;
}

/* Whether the branch in HEAD, if any, names no other remote than the default one. Tell
 * whether it names that one. */
static bool undisputed(struct output *o, struct destination *dst, bool *named)
{
    static const char *const keys[] = {"remote", "pushRemote"};
    for (size_t i = 0; *dst->branch && i < 2; i++) {
        char other[WIDTH] = "";
        dst->problem = "ambiguous or unreadable Git configuration";
        if (!setting(o, dst->branch + 11, keys[i], other))
            return false;
        dst->problem = "the named branch has no remote setting; choose with --remote";
        if (*other && strcmp(other, dst->remote))
            return false;
        *named |= *other != 0;
    }
    return true;
}

/* Whether the latest reply is complete and holds more than one line. */
static bool several_lines(const struct output *o)
{
    const char *end = memchr(o->data, '\n', o->len);
    return end && end != o->data + o->len - 1 && o->data[o->len - 1] == '\n' &&
           !memchr(o->data, 0, o->len);
}

static bool target(struct output *o, struct options *opt, struct destination *dst)
{
    char *branch = dst->branch, *remote = dst->remote, *ref = dst->ref;
    char merge[WIDTH] = "";
    bool unset = false; /* No setting gives the remote of the named branch or tag. */
    bool several = false, named = false;
    int rc = GIT(o, "symbolic-ref", "--quiet", "HEAD");
    dst->problem = "HEAD unavailable or not a local branch";
    if ((rc == 0 && (!line(o, branch, WIDTH) || strncmp(branch, "refs/heads/", 11))) ||
        (rc != 0 && rc != 1)) {
        dst->unread = true;
        return false;
    }
    /* The branch whose settings choose the remote. HEAD must not decide for another. */
    char *owner = opt->branch ? opt->branch : *branch ? branch + 11 : NULL;
    if (!opt->remote) {
        dst->problem = "ambiguous or unreadable Git configuration";
        if (owner && !setting(o, owner, "remote", remote)) {
            dst->unread = true;
            return false;
        }
        if (owner && !opt->tag && !opt->branch && !setting(o, owner, "merge", merge)) {
            dst->unread = git_last_failure() != GIT_COMPLETED || !several_lines(o);
            return false;
        }
        unset = (opt->branch || opt->tag) && !*remote;
        if (unset && !default_remote(o, remote, &several)) {
            dst->unread = true;
            return false;
        }
    }
    if (opt->remote)
        strcpy(remote, opt->remote);
    else if (!*remote)
        strcpy(remote, "origin");
    /* Git stores "." as the remote of a branch that tracks a local one. */
    dst->problem = !opt->remote && !strcmp(remote, ".") ?
        "upstream is a local branch; choose with --remote" : "unsupported configured remote name";
    if (!name_ok(remote))
        return false;
    if (!opt->remote) {
        char push_remote[WIDTH] = "";
        dst->problem = "ambiguous or unreadable Git configuration";
        if ((owner && !setting(o, owner, "pushRemote", push_remote)) ||
            (!*push_remote && !setting(o, NULL, "remote.pushDefault", push_remote))) {
            dst->unread = true;
            return false;
        }
        dst->problem = "push remote differs; choose with --remote";
        if (*push_remote && strcmp(push_remote, remote))
            return false;
        if (unset && !*push_remote) {
            if (opt->branch && !undisputed(o, dst, &named))
                return false;
            /* Nothing says which remote takes the ref, so origin would be a guess. */
            dst->problem = opt->tag ? "several remotes for this tag; choose with --remote" :
                                      "several remotes for this branch; choose with --remote";
            if (several && !named)
                return false;
        }
    }
    dst->problem = "invalid branch or tag name";
    if (opt->tag || opt->branch) {
        int n = snprintf(ref, WIDTH, "%s%s", opt->tag ? "refs/tags/" : "refs/heads/",
                         opt->tag ? opt->tag : opt->branch);
        if (n < 0 || n >= WIDTH)
            return false;
    } else {
        dst->problem = "detached HEAD; use --branch or --tag";
        if (!*branch)
            return false;
        dst->problem = "upstream is not a branch; use --branch or --tag";
        if (*merge && strncmp(merge, "refs/heads/", 11))
            return false;
        dst->problem = "invalid branch or tag name";
        strcpy(ref, *merge ? merge : branch);
        const char *why = opt->remote ? NULL :
                          redirected(o, branch, remote, ref, &dst->unread);
        if (why) { /* Keep any earlier text when nothing redirects. */
            dst->problem = why;
            return false;
        }
    }
    rc = GIT(o, "check-ref-format", ref);
    if (rc) {
        if (rc != 1) {
            dst->problem = "ref name check unavailable";
            dst->unread = true;
        }
        return false;
    }
    return true;
}

enum { LOCAL_PATH = 2 * WIDTH + 16 };
enum identity { DISTINCT, INSPECTED, UNVERIFIED, FAILED };

static int hex(char c)
{
    static const char digits[] = "0123456789abcdef0123456789ABCDEF";
    const char *p = c ? strchr(digits, c) : NULL;
    return p ? (int)(p - digits) % 16 : -1;
}

/* Turn a URL into the path that Git opens on this machine. Return 0 for any
 * other transport and -1 when the path cannot be determined. */
static int local_path(const char *root, const char *url, char *path)
{
    const char *colon = strchr(url, ':'), *slash = strchr(url, '/');
    const char *base = "", *separator = "";
    if (!strncmp(url, "file://", 7)) {
        /* Git decodes the URL first, then ignores everything before the path. */
        char *end = path;
        for (const char *p = url + 7; *p; p++) {
            int high = *p == '%' ? hex(p[1]) : -1;
            int low = high >= 0 ? hex(p[2]) : -1;
            bool encoded = low >= 0 && high + low > 0;
            *end++ = encoded ? (char)(high * 16 + low) : *p;
            p += encoded ? 2 : 0;
        }
        *end = 0;
        char *start = strchr(path, '/');
        if (!start)
            return 0;
        memmove(path, start, strlen(start) + 1);
        return 1;
    }
    if (strstr(url, "://") || (colon && (!slash || colon < slash)))
        return 0;
    if (*url == '~') {
        char user[WIDTH];
        size_t n = strcspn(url, "/");
        memcpy(user, url + 1, n - 1);
        user[n - 1] = 0;
        struct passwd *entry = n > 1 ? getpwnam(user) : NULL;
        base = n > 1 ? (entry ? entry->pw_dir : NULL) : getenv("HOME");
        if (!base)
            return -1;
        url += n;
    } else if (*url != '/') {
        /* Git resolves a relative URL from the top level. Receipt never runs
         * outside the worktree, where the current directory would count. */
        base = root;
        separator = "/";
    }
    int n = snprintf(path, LOCAL_PATH, "%s%s%s", base, separator, url);
    return n < 0 || n >= LOCAL_PATH ? -1 : 1;
}

/* Replace path with the directory named by a gitfile. Return 0 for another
 * kind of file and -1 when its target cannot be determined. */
static int follow_gitfile(char *path)
{
    char data[WIDTH + 1], linked[LOCAL_PATH];
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    FILE *stream = fd < 0 ? NULL : fdopen(fd, "r");
    if (!stream) {
        if (fd >= 0)
            close(fd);
        return -1;
    }
    size_t n = fread(data, 1, WIDTH, stream);
    bool complete = feof(stream) && !ferror(stream);
    fclose(stream);
    data[n] = 0;
    if (n < 8 || memcmp(data, "gitdir: ", 8))
        return n < 8 && !complete ? -1 : 0;
    while (n > 8 && (data[n - 1] == '\n' || data[n - 1] == '\r'))
        data[--n] = 0;
    const char *slash = strrchr(path, '/');
    int parent = data[8] == '/' || !slash ? 0 : (int)(slash - path) + 1;
    int length = snprintf(linked, sizeof linked, "%.*s%s", parent, path, data + 8);
    if (!complete || length < 0 || length >= LOCAL_PATH)
        return -1;
    strcpy(path, linked);
    return 1;
}

bool index_missing(const char *root)
{
    char path[LOCAL_PATH + sizeof "/index"];
    struct stat st;
    if (getenv("GIT_DIR") || getenv("GIT_WORK_TREE") || getenv("GIT_INDEX_FILE"))
        return false;
    int n = snprintf(path, LOCAL_PATH, "%s/.git", root);
    if (n < 0 || n >= LOCAL_PATH || stat(path, &st) ||
        (S_ISREG(st.st_mode) && follow_gitfile(path) != 1) ||
        stat(path, &st) || !S_ISDIR(st.st_mode))
        return false;
    strcat(path, "/index");
    return lstat(path, &st) && errno == ENOENT;
}

/* A new-workdir checkout shares refs through a symlink but not its common
 * directory, so identify a repository by the refs below the reported one. */
static bool refs_identity(struct output *o, struct stat *st)
{
    char path[WIDTH + sizeof "/refs"];
    if (!line(o, path, WIDTH))
        return false;
    strcat(path, "/refs");
    return !stat(path, st);
}

/* What a directory is. REFUSED and HOLLOW come from its files alone, because Git
 * refused it or cut its reply: HOLLOW has no refs, so Git tries its next path. */
enum { SILENT = -2, UNOPENED, NO_REPOSITORY, REPOSITORY, REFUSED, HOLLOW };

/* The identity that refs_identity finds, without Git. A linked worktree names its
 * common directory in a file. SILENT when the files do not decide. */
static int stored_identity(int dir, struct stat *st)
{
    char common[WIDTH + sizeof "/refs"] = ".";
    int fd = openat(dir, "commondir", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0 && errno != ENOENT)
        return SILENT;
    if (fd >= 0) {
        ssize_t n = read(fd, common, WIDTH);
        close(fd);
        if (n <= 0 || n == WIDTH || memchr(common, 0, (size_t)n))
            return SILENT;
        while (n && (common[n - 1] == '\n' || common[n - 1] == '\r'))
            n--;
        if (!n)
            return SILENT;
        common[n] = 0;
    }
    strcat(common, "/refs");
    if (!fstatat(dir, common, st, 0))
        return REFUSED;
    return errno == ENOENT ? HOLLOW : SILENT;
}

/* Git resolves linked worktrees. A pinned directory keeps the path out of argv.
 * The files decide only after a complete run of Git without a usable answer. */
static int common_directory(struct output *o, const char *path, struct stat *st)
{
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0)
        return UNOPENED;
    /* Like upload-pack, ignore an inherited common directory and any work tree
     * setting. A missing work tree must not hide a repository. */
    const char *inherited = getenv("GIT_COMMON_DIR");
    char *saved = inherited ? strdup(inherited) : NULL;
    int rc = -1;
    if (!inherited || (saved && !unsetenv("GIT_COMMON_DIR")))
        rc = GIT_AT(o, fd, "--git-dir=.", "--work-tree=.", "rev-parse",
                    "--path-format=absolute", "--git-common-dir");
    if (saved && setenv("GIT_COMMON_DIR", saved, 1))
        rc = -1;
    free(saved);
    /* Git can also refuse a real repository, for example over an extension. */
    bool missing = rc == 128 && fstatat(fd, "HEAD", st, AT_SYMLINK_NOFOLLOW) &&
                   errno == ENOENT;
    int found = missing ? NO_REPOSITORY : SILENT;
    if (!rc && refs_identity(o, st))
        found = REPOSITORY;
    else if (!missing && rc >= 0 && git_last_failure() == GIT_COMPLETED)
        found = stored_identity(fd, st);
    close(fd);
    return found;
}

/* A remote that shares the inspected refs advertises local refs, so
 * it proves nothing about a submission. Try paths in the order Git uses. */
static enum identity identify(struct output *o, int dirfd, const char *root, const char *url)
{
    static const char *const suffixes[] = {"/.git", "", ".git/.git", ".git"};
    char path[LOCAL_PATH], candidate[LOCAL_PATH + 16];
    struct stat st, own;
    enum identity other = DISTINCT;
    int local = local_path(root, url, path);
    if (local <= 0)
        return local ? UNVERIFIED : DISTINCT;
    for (size_t n = strlen(path); n > 1 && path[n - 1] == '/';)
        path[--n] = 0;
    for (size_t i = 0; i < sizeof suffixes / sizeof *suffixes; i++) {
        snprintf(candidate, sizeof candidate, "%s%s", path, suffixes[i]);
        if (stat(candidate, &st)) {
            if (errno != ENOENT && errno != ENOTDIR)
                return UNVERIFIED;
            continue;
        }
        bool file = S_ISREG(st.st_mode);
        if (!file && !S_ISDIR(st.st_mode))
            continue;
        int found = file ? follow_gitfile(candidate) : 1;
        if (found > 0)
            found = common_directory(o, candidate, &st);
        if (found < 0)
            return found == SILENT ? FAILED : UNVERIFIED;
        if (found == HOLLOW)
            other = UNVERIFIED;
        else if (found) {
            char *const own_directory[] = {"rev-parse", "--path-format=absolute",
                                           "--git-common-dir", NULL};
            if ((dirfd < 0 ? git_run(o, own_directory) : git_run_at(o, dirfd, own_directory)) ||
                !refs_identity(o, &own))
                return FAILED;
            if (st.st_dev == own.st_dev && st.st_ino == own.st_ino)
                return INSPECTED;
            return found == REFUSED ? UNVERIFIED : DISTINCT;
        }
        if (file)
            break; /* Git reads a bundle here or fails. */
    }
    return other;
}

/* Every worktree shares the cached refs, but Git resolves a relative address from
 * the one where it fetched, so try them all. */
int inspected_remote(struct output *o, int dirfd, const char *root, const char *url)
{
    char path[LOCAL_PATH];
    enum identity identity = identify(o, dirfd, root, url);
    if (identity == INSPECTED || identity == FAILED)
        return identity == INSPECTED ? 1 : -1;
    if (*url == '/' || *url == '~' || local_path(root, url, path) != 1 ||
        !strncmp(url, "file://", 7))
        return 0;
    char *const list[] = {"worktree", "list", "--porcelain", "-z", NULL};
    if (dirfd < 0 ? git_run(o, list) : git_run_at(o, dirfd, list))
        return -1;
    size_t len = o->len;
    char *fields = malloc(len + 1);
    if (!fields)
        return -1;
    memcpy(fields, o->data, len + 1);
    struct stat st, last = {0};
    bool seen = !stat(path, &last);
    int same = 0;
    for (size_t i = 0; i < len && same < 1; i += strlen(fields + i) + 1) {
        const char *base = fields + i + sizeof "worktree " - 1;
        if (strncmp(fields + i, "worktree ", sizeof "worktree " - 1) ||
            !strcmp(base, root) || local_path(base, url, path) != 1)
            continue;
        /* Neighbouring worktrees usually lead to the directory just tried. */
        bool found = !stat(path, &st);
        if (found && seen && st.st_dev == last.st_dev && st.st_ino == last.st_ino)
            continue;
        seen = found;
        last = st;
        identity = identify(o, dirfd, base, url);
        same = identity == INSPECTED ? 1 : identity == FAILED ? -1 : same;
    }
    free(fields);
    return same;
}

/* get-url can return the remote's name (possibly rewritten by insteadOf)
 * even when no fetch URL exists. The listing distinguishes that from a real
 * relative address with the same name. Only inspect the selected remote. */
static int configured_fetch(struct output *o, const char *remote, const char *url)
{
    static const char fetch[] = " (fetch)", push[] = " (push)";
    if (GIT(o, "remote", "-v") || o->warned || !o->len ||
        o->data[o->len - 1] != '\n' || memchr(o->data, 0, o->len))
        return -1;
    size_t name = strlen(remote);
    int found = -1;
    for (const char *p = o->data; *p;) {
        const char *end = strchr(p, '\n');
        size_t length = (size_t)(end - p);
        if (length > name && !memcmp(p, remote, name) && p[name] == '\t') {
            size_t n = length - name - 1;
            if (n < sizeof push - 1 || memcmp(end - (sizeof push - 1), push, sizeof push - 1)) {
                const char *address = p + name + 1;
                size_t url_length = strlen(url), ordinary = url_length + sizeof fetch - 1;
                if (found != -1)
                    return -1;
                if (!n || (n == sizeof fetch - 1 && !memcmp(address, fetch, n)))
                    found = 0;
                else if (n >= ordinary && !memcmp(address, url, url_length) &&
                         !memcmp(address + url_length, fetch, sizeof fetch - 1) &&
                         (n == ordinary || (n > ordinary + 2 && address[ordinary] == ' ' &&
                                           address[ordinary + 1] == '[' && end[-1] == ']')))
                    found = 1; /* A partial clone may append its filter in brackets. */
                else
                    return -1;
            }
        }
        p = end + 1;
    }
    return found;
}

/* Resolve the effective fetch and push destinations locally. Never include
 * these values in reports or pass them in arguments to another command. */
static bool destination_url(struct report *r, struct output *o, const char *root,
                            char *remote, char *url)
{
    char push[WIDTH];
    int rc = GIT(o, "remote", "get-url", "--all", "--", remote);
    if (rc) {
        char missing[WIDTH + 48]; /* Git exits 2 only for an unknown name. */
        snprintf(missing, sizeof missing, "%s is not configured in this repository", remote);
        if (r)
            check(r, "remote", rc == 2 ? FAIL : UNKNOWN, rc == 2 ? missing : why(remote));
        return false;
    }
    bool single = line(o, url, WIDTH);
    if (single) {
        int configured = configured_fetch(o, remote, url);
        if (configured <= 0) {
            if (r) {
                char missing[WIDTH + 32];
                snprintf(missing, sizeof missing, "%s has no configured URL", remote);
                check(r, "remote", configured ? UNKNOWN : FAIL,
                      configured ? why("cannot read the addresses of the remote") : missing);
            }
            return false;
        }
    }
    if (!single ||
        GIT(o, "remote", "get-url", "--push", "--all", "--", remote) ||
        !line(o, push, WIDTH) || strcmp(url, push)) {
        if (r) {
            if (git_last_failure() == GIT_COMPLETED)
                r->hint = "add the push address as a second remote and pass it with --remote";
            check(r, "remote", UNKNOWN, why("multiple or different fetch and push URLs"));
        }
        return false;
    }
    enum identity identity = identify(o, -1, root, url);
    if (identity != DISTINCT) {
        if (r) {
            if (identity == INSPECTED)
                r->hint = "check the address with git remote -v, or pass another with --remote";
            else if (git_last_failure() == GIT_COMPLETED)
                r->hint = "check your access to the remote's folder with git ls-remote, then run receipt again";
            check(r, "remote", UNKNOWN, identity == INSPECTED ?
                  "remote is the inspected repository" : why("local remote unverified"));
        }
        return false;
    }
    return true;
}

/* Git reads a bundle named by a local path like a repository, but nothing can
 * be pushed to it. Git does not expand a leading tilde here. A gitfile is
 * also a regular file, but it leads to a repository. */
static bool receivable(struct report *r, const char *root, const char *url)
{
    const char *colon = strchr(url, ':'), *slash = strchr(url, '/');
    if (colon && (!slash || colon < slash))
        return true; /* A URL or host:path, not a local path to Git. */
    char path[2 * WIDTH], head[8];
    bool absolute = *url == '/';
    snprintf(path, sizeof path, "%s%s%s", absolute ? "" : root, absolute ? "" : "/", url);
    struct stat st;
    if (stat(path, &st) || !S_ISREG(st.st_mode))
        return true;
    FILE *file = fopen(path, "rb");
    bool gitfile = file && fread(head, 1, sizeof head, file) == sizeof head &&
                   !memcmp(head, "gitdir: ", sizeof head);
    if (file)
        fclose(file);
    if (!gitfile)
        check(r, "remote", UNKNOWN, "bundle cannot receive pushes");
    return gitfile;
}

/* Whether url needs a transport that the allowlist for live queries always refuses,
 * although plain Git accepts it. HTTPS can still carry a helper prefix. */
static bool unencrypted(const char *url)
{
    if (!strncmp(url, "https::", 7))
        url += 7;
    return !strncmp(url, "http://", 7) || !strncmp(url, "http::", 6) ||
           !strncmp(url, "git://", 6);
}

/* Whether settings of the repository could make an HTTPS query save cookies to
 * a file. A form for one server wins over any general override, so read them. */
static bool saves_cookies(struct output *o)
{
    static const char *const off[] = {"false", "no", "off", "0", ""};
    bool saves = false, file = false, repository = false;
    int rc = GIT(o, "config", "--show-scope", "--show-origin", "-z", "--get-regexp",
                 "^http\\.(.*\\.)?(savecookies|cookiefile)$");
    if (!rc && (!o->len || o->data[o->len - 1]))
        return true;
    for (size_t pos = 0; !rc && pos < o->len;) {
        const char *field[3]; /* Scope, origin, then key and value. */
        for (size_t i = 0; i < 3; i++) {
            if (pos >= o->len)
                return true;
            field[i] = o->data + pos;
            pos += strlen(field[i]) + 1;
        }
        size_t key = strcspn(field[2], "\n");
        const char *value = field[2][key] ? field[2] + key + 1 : "true";
        bool names = key > 10 && !strncmp(field[2] + key - 10, "cookiefile", 10);
        size_t i = 0;
        while (i < 5 && strcasecmp(value, off[i]))
            i++;
        if (!names && i < 5)
            continue;
        *(names ? &file : &saves) = true;
        /* As for SSH, a global file named by a relative path is not the user's. */
        if (strcmp(field[0], "command") &&
            ((strcmp(field[0], "global") && strcmp(field[0], "system")) ||
             strncmp(field[1], "file:/", 6)))
            repository = true;
    }
    return rc ? rc != 1 : saves && file && repository;
}

/* ls-remote patterns also match the trailing components of longer ref names. */
static bool suffixed(const char *name, size_t length, const char *ref, size_t ref_len)
{
    if (length < ref_len + 5 || memcmp(name, "refs/", 5) ||
        name[length - ref_len - 1] != '/' ||
        memcmp(name + length - ref_len, ref, ref_len))
        return false;
    for (size_t i = 0; i < length; i++)
        if ((unsigned char)name[i] <= ' ' || name[i] == 127)
            return false;
    return true;
}

/* Whether ref, the branch in HEAD, is not listed but exactly one other local
 * branch has its name in another letter case. */
static bool miscased(struct output *o, const char *ref)
{
    if (GIT(o, "for-each-ref", "--format=%(refname)", "refs/heads") || o->warned ||
        (o->len && o->data[o->len - 1] != '\n'))
        return false;
    size_t variants = 0;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        if (!strcmp(p, ref))
            return false;
        variants += case_variant(p, ref);
    }
    return variants == 1;
}

/* Whether a missing remote branch was probably there before: its cached ref is left,
 * or a branch still names it as upstream. The clone of an empty server names one
 * too, but has no cached branch of that remote. */
static bool known_before(struct output *o, const char *remote, const char *ref,
                         const char *branch)
{
    char cached[2 * WIDTH + 16];
    const char *const names[] = {branch, ref};
    snprintf(cached, sizeof cached, "refs/remotes/%s/%s", remote, ref + 11);
    if (!GIT(o, "show-ref", "--exists", cached))
        return true;
    for (size_t i = 0; i < 2; i++) {
        char source[WIDTH] = "", merge[WIDTH] = "", *name = (char *)names[i] + 11;
        if (!*names[i] || !setting(o, name, "remote", source) || strcmp(source, remote) ||
            !setting(o, name, "merge", merge) || strcmp(merge, ref))
            continue;
        snprintf(cached, sizeof cached, "refs/remotes/%s/", remote);
        return !GIT(o, "for-each-ref", "--count=1", "--format=cached", cached) && o->len;
    }
    return false;
}

/* Whether no line of a list was cut. An empty list is complete. */
static bool whole_lines(const struct output *o)
{
    return !o->len || (o->data[o->len - 1] == '\n' && !memchr(o->data, 0, o->len));
}

/* Which branch of a remote fetches keep under this cached name: 1 for ref, a full name
 * there, 0 for another branch, -1 when that is unclear or no fetch updates it. Runs no
 * Git: call it after remote_refspecs succeeded. */
static int copy_of(const struct remotes *b, const char *remote, const char *cached,
                   const char *ref)
{
    int found = -1;
    for (size_t i = 0; i < b->spec_count; i++) {
        const struct refspec *spec = &b->specs[i];
        const char *source = spec->source + (*spec->source == '+');
        const char *star = strchr(spec->ref, '*'), *from = strchr(source, '*');
        size_t length = strlen(cached), before = strcspn(spec->ref, "*");
        size_t after = star ? strlen(star + 1) : 0;
        if (star ? length < before + after || memcmp(cached, spec->ref, before) ||
                   strcmp(cached + length - after, star + 1) : strcmp(cached, spec->ref))
            continue;
        /* A pull request or another remote can have the same place. */
        if (strcmp(spec->name, remote) || strncmp(source, "refs/heads/", 11))
            return -1;
        char name[3 * WIDTH];
        const char *end = spec->ref - 1; /* The colon. */
        if (!from || from > end)
            from = end;
        int n = snprintf(name, sizeof name, "%.*s%.*s%.*s", (int)(from - source), source,
                         star ? (int)(length - before - after) : 0, cached + before,
                         from < end ? (int)(end - from) - 1 : 0, from + 1);
        int same = n > 0 && (size_t)n < sizeof name && !strcmp(name, ref);
        if (found >= 0 && found != same)
            return -1;
        found = same;
    }
    return found < 0 || cached_ref_frozen(b, cached) ? -1 : found;
}

/* Whether a cached branch of this remote other than ref contains the commit. The cached
 * copy of ref itself can be left over. A failed query counts as no. */
static bool on_other_branch(struct output *o, const struct remotes *b, const char *remote,
                            const char *ref, const char *commit)
{
    char contains[80], cached[WIDTH + 16];
    snprintf(contains, sizeof contains, "--contains=%s", commit);
    snprintf(cached, sizeof cached, "refs/remotes/%s/", remote);
    if (GIT(o, "for-each-ref", contains, "--format=%(refname)", cached) || o->warned ||
        !whole_lines(o))
        return false;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save))
        if (strcmp(p + strlen(cached), "HEAD") && !copy_of(b, remote, p, ref))
            return true;
    return false;
}

/* Whether git fetch --prune for this remote can only delete cached refs. It would also
 * delete local branches or tags that its settings write, and with pruneTags every tag
 * that was never pushed. That setting for any remote, or a failed query, counts. */
static bool prunes_cache_only(struct output *o, const struct remotes *b, const char *remote)
{
    int rc = GIT(o, "config", "--type=bool", "--get-regexp",
                 "^(fetch|remote\\..*)\\.prunetags$");
    if (rc != 1 && (rc || o->warned || !o->len || !whole_lines(o) || strstr(o->data, " true\n")))
        return false;
    size_t i = 0;
    while (i < b->spec_count && (strcmp(b->specs[i].name, remote) ||
                                 !strncmp(b->specs[i].ref, "refs/remotes/", 13)))
        i++;
    return i == b->spec_count;
}

/* Whether deleting the cached copy of a branch loses no commit: HEAD, a local branch or
 * a tag has them all. Other cached branches do not count, as they can be gone too. A
 * failed query counts as a loss. head is the commit of HEAD, or NULL. */
static bool copy_is_kept(struct output *o, const char *remote, const char *ref, const char *head)
{
    char cached[2 * WIDTH + 16];
    snprintf(cached, sizeof cached, "refs/remotes/%s/%s", remote, ref + 11);
    int rc = GIT(o, "show-ref", "--exists", cached);
    if (rc)
        return rc == 2; /* No such ref. */
    rc = head ? GIT(o, "rev-list", "--max-count=1", cached, "--not", (char *)head,
                    "--branches", "--tags", "--") :
                GIT(o, "rev-list", "--max-count=1", cached, "--not", "--branches", "--tags", "--");
    return !rc && !o->warned && !o->len;
}

/* Before the first push of a tag, its commit can still be chosen freely. head is the
 * commit of HEAD, or NULL. NULL if the tag is there or its commit cannot be read. */
static const char *off_head(struct output *o, const char *ref, const char *head)
{
    char name[WIDTH + 16], commit[65];
    snprintf(name, sizeof name, "%s^{commit}", ref);
    if (!head || GIT(o, "rev-parse", "--verify", "--quiet", name) ||
        !line(o, commit, sizeof commit) || !valid_oid(commit) || !strcmp(commit, head))
        return NULL;
    return "in this clone, that tag leads to another commit than HEAD; check which commit "
           "to submit before you push the tag";
}

/* What to do when this clone has no branch of the requested name, before its commit is
 * published under it. cased: a local branch has that name in another letter case. NULL
 * if another copy of the branch cannot be excluded. */
static const char *no_branch(struct output *o, const char *remote, const char *ref,
                             const char *branch, bool cased)
{
    const char *name = ref + sizeof "refs/heads/" - 1;
    char copies[WIDTH + 16], own[2 * WIDTH + 16];
    if (!*branch)
        return "this clone has no branch of that name, and HEAD is on no branch; check the "
               "instructions, then switch to the branch you submit";
    if (cased && !case_variant(branch, ref))
        return "a local branch has that name in different letter case; check the "
               "instructions, then switch to that branch and run receipt again";
    snprintf(copies, sizeof copies, "refs/remotes/*/%s", name);
    snprintf(own, sizeof own, "refs/remotes/%s/%s", remote, name);
    if (!strcmp(name, "HEAD") ||
        GIT(o, "for-each-ref", "--format=%(refname)", copies) || o->warned || !whole_lines(o))
        return NULL;
    char *save = NULL, *copy = strtok_r(o->data, "\n", &save);
    if (!copy)
        return "this clone has no branch of that name; check the instructions, then push your "
               "current branch under it with git push REMOTE HEAD:refs/heads/NAME";
    for (; copy; copy = strtok_r(NULL, "\n", &save))
        if (!strcmp(copy, own)) /* The query for this copy failed before. */
            return NULL;
    return "this clone has that branch only as a copy from another remote; run git switch "
           "NAME, review it, then run receipt again";
}

/* Why pushing the requested name cannot help: this clone has it only as the other
 * kind of ref, has the tag in another letter case or off HEAD, or has no such ref.
 * branch is the full ref in HEAD and head its commit, or NULL. NULL if the clone has
 * the ref itself, if there is no commit to push or if the refs cannot be read. */
static const char *misnamed(struct output *o, const char *remote, const char *ref,
                            const char *branch, bool tag, const char *head)
{
    const char *name = ref + (tag ? sizeof "refs/tags/" : sizeof "refs/heads/") - 1;
    char other[WIDTH + 16];
    snprintf(other, sizeof other, "%s%s", tag ? "refs/heads/" : "refs/tags/", name);
    /* A pattern also matches the refs below it, which the comparisons skip. */
    if (GIT(o, "for-each-ref", "--ignore-case", "--format=%(refname)", (char *)ref, other) ||
        o->warned || !whole_lines(o))
        return NULL;
    bool swapped = false, cased = false;
    size_t variants = 0;
    char *save = NULL;
    for (char *p = strtok_r(o->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        if (!strcmp(p, ref))
            return tag ? off_head(o, ref, head) : NULL;
        swapped = swapped || !strcmp(p, other);
        variants += tag && case_variant(p, ref);
        cased = cased || (!tag && case_variant(p, ref));
    }
    if (variants == 1)
        return swapped ?
               "this clone has a branch of that name, and a tag in different letter case; "
               "check the instructions, then run receipt again with --branch NAME or the "
               "exact tag name" :
               "the local tag has different letter case; compare git tag with the "
               "instructions before you create or push a tag";
    if (!swapped) {
        size_t length = strlen(remote);
        /* Git lists the branch in HEAD once it has a commit, so its absence is unclear. */
        if (!head || !strcmp(branch, ref))
            return NULL;
        /* Git would create such a ref on the server, beside the one that counts. */
        if (!strncmp(name, "refs/", 5) ||
            (!tag && !strncmp(name, remote, length) && name[length] == '/'))
            return "that name starts with refs/ or the remote; if you meant the branch or tag "
                   "after it, run receipt again with that name alone";
        return tag ? "this clone has no tag of that name; check the name, create the tag on "
                     "the commit to submit, then push it by name" :
                     no_branch(o, remote, ref, branch, cased);
    }
    return tag ?
           "this clone has a branch of that name but no such tag; if you meant the branch, "
           "run receipt again with --branch NAME" :
           "this clone has a tag of that name but no such branch; if you meant the tag, "
           "run receipt again with --tag NAME";
}

/* What a push to a remote does when remote.NAME.mirror is true. Then git push refuses
 * a branch name, so name the setting first. */
#define MIRRORS "git push mirrors all refs here and can delete branches on the server; "
#define MIRROR_OFF "run git config remote.REMOTE.mirror false, then git push REMOTE "
static const char mirror_unread[] = "could not check whether git push mirrors all refs; check "
                                    "git config remote.REMOTE.mirror before you push";

/* A plain git push can go to another remote than the target, for example to the
 * origin of a mirror clone, so name both when any remote mirrors. */
#define NAMED_PUSH "run git push REMOTE BRANCH, then run receipt again; a plain git push " \
                   "can mirror all refs to another remote and delete branches there"

static bool any_mirror(const struct remotes *b)
{
    size_t i = 0;
    while (i < b->rule_count && !push_mirrors(b, b->rules[i].name))
        i++;
    return i < b->rule_count;
}

#define FOLLOWS "in this clone, that branch follows another place, which may be a pull or " \
                "merge request; "

/* Whether branch.NAME.remote is an address. Git takes any value for one unless a remote
 * has that name. A plain word can be a removed remote, so it is none. -1 if unknown.
 * An address can hold a password, so it stays out of the arguments. */
static int addressed(struct output *o, const char *value)
{
    size_t length = strlen(value);
    if (!strpbrk(value, ":/\\") && strcmp(value, ".."))
        return 0;
    int rc = GIT(o, "config", "--null", "--name-only", "--get-regexp", "^remote\\.");
    if (rc)
        return rc == 1 ? 1 : -1; /* Git exits 1 when there is none. */
    if (!o->len || o->data[o->len - 1])
        return -1;
    for (size_t at = 0; at < o->len; at += strlen(o->data + at) + 1) {
        const char *name = o->data + at + sizeof "remote." - 1, *key = strrchr(name, '.');
        if (key && (size_t)(key - name) == length && !memcmp(name, value, length))
            return 0;
    }
    return 1;
}

/* Whether ref is a local branch set to follow an address or something other than a
 * branch, as tools do for a pull request. Pushing it would publish the work of its
 * author under a new name. False if a setting cannot be read. */
static bool follows_elsewhere(struct output *o, const char *ref)
{
    char *name = (char *)ref + sizeof "refs/heads/" - 1;
    char merge[WIDTH] = "", source[WIDTH] = "";
    if (!setting(o, name, "merge", merge) || !setting(o, name, "remote", source))
        return false;
    bool other = !strncmp(merge, "refs/", 5) && strncmp(merge, "refs/heads/", 11);
    int address = addressed(o, source);
    return address >= 0 && (other || address) &&
           !GIT(o, "show-ref", "--verify", "--quiet", (char *)ref);
}

/* The server had this branch. No text sends the reader to the main branch, which can be
 * the missing one. */
#define GONE "the branch may have been renamed, or merged and deleted; "
#define PRUNE "run git fetch --prune REMOTE, "
#define FIND "find where with git branch -r --contains HEAD, switch to the branch your team " \
             "uses now, then run receipt again"

/* Report that the remote has no such ref. Pushing a branch sends no tag.
 * branch is the full ref in HEAD: under a wrong name, pushing it is no help.
 * head is its commit, or NULL. */
static void unadvertised(struct report *r, struct output *o, const char *remote,
                         const char *ref, const char *branch, const char *head, bool tag)
{
    if (!strcmp(branch, ref) && miscased(o, ref)) {
        check(r, "remote_commit", FAIL, "ref not advertised; " CASE_DIFFERS);
        return;
    }
    struct remotes remotes = {0};
    char merge[WIDTH] = "";
    bool read = remote_refspecs(&remotes, -1, "."), mirror = push_mirrors(&remotes, remote);
    bool named = any_mirror(&remotes);
    bool before = read && !tag && known_before(o, remote, ref, branch);
    /* Only the work for this target can have moved with it to another branch. */
    bool moved = read && !tag && !mirror && head && *branch &&
                 (!strcmp(branch, ref) || (setting(o, (char *)branch + 11, "merge", merge) &&
                                           !strcmp(merge, ref))) &&
                 on_other_branch(o, &remotes, remote, ref, head);
    bool prune = before && !mirror && prunes_cache_only(o, &remotes, remote) &&
                 copy_is_kept(o, remote, ref, head);
    remotes_free(&remotes);
    r->hint = !read ? mirror_unread :
              mirror && tag ? MIRRORS "check the tag name, then " MIRROR_OFF "TAG" :
              mirror && before ?
                    MIRRORS GONE "check its name with your team; only if its work is missing "
                    "on the server, " MIRROR_OFF "BRANCH" :
              mirror ? MIRRORS "check the branch name, then " MIRROR_OFF "BRANCH" :
              /* Another cached branch can be gone too, so prune before the search. */
              before && moved ? prune ? "the branch may have been renamed or merged; " PRUNE FIND :
                                        "the branch may have been renamed or merged; " FIND :
              before && named ? prune ?
                    GONE PRUNE "check its name with your team, and only if its work is missing "
                    "on the server " NAMED_PUSH :
                    GONE "check its name with your team, and only if its work is missing on "
                    "the server " NAMED_PUSH :
              before ? prune ?
                    GONE PRUNE "check its name with your team, and push it again only if its "
                    "work is missing on the server" :
                    GONE "check its name with your team, and push it again only if its work is "
                    "missing on the server" :
              /* A new branch without commits, or an old one that was pushed without -u. */
              moved ? "another branch of this remote already has the commits of HEAD; find it "
                      "with git branch -r --contains HEAD, and check the branch name with your "
                      "team before you push it" :
              named && !tag ? "check the branch name, then " NAMED_PUSH :
              tag ? "check the tag name, push that tag by name, then run receipt again" :
                    "check the branch name, push that branch, then run receipt again";
    /* A mirror and a branch that was there before have more urgent advice. */
    if (read && !mirror && !before) {
        const char *reason = misnamed(o, remote, ref, branch, tag, head);
        if (reason)
            r->hint = reason;
    }
    if (read && !tag && follows_elsewhere(o, ref))
        r->hint = mirror ? MIRRORS FOLLOWS "only if the work is yours, " MIRROR_OFF "BRANCH" :
                  named ? FOLLOWS "only if the work is yours, " NAMED_PUSH :
                          FOLLOWS "push it only if the work is yours";
    check(r, "remote_commit", FAIL, "ref not advertised");
}

/* Whether plain Git would take a login from an askpass program. The first setting
 * that exists decides, even an empty one. */
static bool uses_askpass(struct output *o)
{
    const char *program = getenv("GIT_ASKPASS");
    if (!program && !GIT(o, "config", "-z", "--get", "core.askPass"))
        program = o->data;
    if (!program)
        program = getenv("SSH_ASKPASS");
    git_forget_failure(); /* Only the query itself explains missing evidence. */
    return program && *program;
}

#define SEE_WHY "run git ls-remote with this remote to see why"
/* note is the ssh_command detail, or NULL. git ls-remote can work where receipt does
 * not, so say when it uses an SSH command that receipt leaves out. Else NULL. */
static const char *ssh_hint(const char *note)
{
    const char *command = getenv("GIT_SSH_COMMAND");
    /* A user command with unsupported options, or that the address rules out. */
    if (note && (strstr(note, "not used") || strstr(note, "unusual")))
        return SEE_WHY "; it can work because it uses the SSH command that receipt did not "
               "use, so put the options of that command in your SSH configuration file";
    /* GIT_SSH_COMMAND also wins over the ignored setting in plain Git. */
    if (note && strstr(note, "ignored") && !(command && *command))
        return SEE_WHY "; it can work because it uses the SSH command that receipt ignored, "
               "so if you trust it, set it in your global Git configuration or put its "
               "options in your SSH configuration file";
    return NULL;
}

/* What to do after a query of url that failed for a reason only Git can show. */
static const char *connection_hint(struct output *o, const char *url, const char *note)
{
    if (https_url(url) && uses_askpass(o))
        return SEE_WHY "; it can get the login from an askpass program, which receipt "
               "does not use, so a credential helper must hold the login";
    const char *hint = ssh_hint(note);
    return hint ? hint : SEE_WHY ", then run receipt again";
}

/* branch is the full ref in HEAD, or empty. tag_object receives the advertised
 * ID of an annotated tag itself. url and note are those of connection_hint. */
static bool advertised(struct report *r, struct output *o, char *remote,
                       const char *url, const char *note,
                       const char *branch, const char *local, char *ref, char *dest,
                       char *tag_object, bool *absent)
{
    char peeled[WIDTH + 4];
    snprintf(peeled, sizeof peeled, "%s^{}", ref);
    bool tag_ref = !strncmp(ref, "refs/tags/", sizeof "refs/tags/" - 1);
    /* For a branch, also ask in the same query what a plain clone checks out. */
    char *head = tag_ref ? NULL : "HEAD";
    /* The upload-pack setting names a program on an SSH server. Elsewhere it
     * would name one on this machine, so use the standard program. */
    int rc = ssh_url(url) ?
                   GIT(o, "ls-remote", "--exit-code", "--", remote, ref, peeled, head) :
                   GIT(o, "ls-remote", "--exit-code", "--upload-pack=git-upload-pack",
                       "--", remote, ref, peeled, head);
    if (rc) {
        *absent = rc == 2 && git_answered();
        if (*absent) {
            unadvertised(r, o, remote, ref, branch, local, tag_ref);
        } else if (rc == 2) { /* A page or an empty reply holds no ref either. */
            r->hint = "check the address with git remote -v, then run receipt again";
            check(r, "remote_commit", UNKNOWN, "no proof that a Git server answered");
        } else {
            const char *detail = why("remote unavailable");
            if (git_last_failure() == GIT_COMPLETED)
                r->hint = connection_hint(o, url, note);
            else if (git_last_failure() == GIT_TIMEOUT && !(r->hint = ssh_hint(note)))
                r->hint = "the server or a login helper did not answer in time; check the network "
                          "and run git ls-remote with this remote before you raise the limit";
            check(r, "remote_commit", UNKNOWN, detail);
        }
        return false;
    }
    char base[65] = "", tag[65] = "";
    size_t ref_len = strlen(ref), peeled_len = strlen(peeled), pos = 0;
    unsigned bases = 0, tags = 0, heads = 0;
    size_t width = 0;
    bool strays = false; /* Longer names that end with the requested ref. */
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
        } else if (!tag_ref && name_len == 4 && !memcmp(name, "HEAD", 4))
            valid = ++heads == 1;
        else if (suffixed(name, name_len, ref, ref_len) ||
                 suffixed(name, name_len, peeled, peeled_len))
            strays = true;
        else
            valid = !tag_ref && suffixed(name, name_len, "HEAD", 4);
        if (!tag_ref && width && oid_len != width)
            valid = false;
        width = oid_len;
        pos = (size_t)(end - o->data) + 1;
    }
    if (valid && !tag_ref && !bases && !strays) {
        *absent = true; /* Only HEAD, or refs that share its name, matched. */
        unadvertised(r, o, remote, ref, branch, local, false);
        return false;
    }
    if (!valid || bases != 1 || tags > 1 ||
        (tags && strlen(tag) != strlen(base))) {
        check(r, "remote_commit", UNKNOWN, "exact target unresolved");
        return false;
    }
    strcpy(dest, tags ? tag : base);
    strcpy(tag_object, tags ? base : "");
    check(r, "remote_commit", PASS, dest);
    if (!tag_ref && !heads)
        check(r, "server_head", SKIPPED,
              "a plain clone selects no branch; check the branch name in the instructions");
    return true;
}

/* Read the revision of a local ref by its full name. Return 2 when it is absent
 * and another nonzero value when it cannot be read. */
static int local_ref(struct output *o, const char *ref, char local[65])
{
    char name[WIDTH + 4];
    strcpy(name, ref);
    /* rev-parse alone would also try branches or remotes for an absent ref. */
    int rc = GIT(o, "show-ref", "--exists", name);
    /* Git can report an error, not absence, for a/b when a ref is named a. */
    char *leaf = strchr(name + sizeof "refs/" - 1, '/') + 1, *slash;
    while (rc == 1 && (slash = strrchr(leaf, '/'))) {
        *slash = 0;
        if (!GIT(o, "show-ref", "--exists", name))
            rc = 2;
    }
    if (rc)
        return rc;
    snprintf(name, sizeof name, "%s^{}", ref);
    return GIT(o, "rev-parse", "--verify", name) || !line(o, local, 65) ||
           !valid_oid(local) ? -1 : 0;
}

/* Warn when this clone holds another revision under the requested tag, as after
 * a rejected push. The local tag never stands in for the advertised one. */
static void local_tag(struct report *r, struct output *o, const char *ref, const char *live)
{
    char local[65];
    int rc = local_ref(o, ref, local);
    if (rc == 2)
        return;
    if (rc)
        check(r, "local_tag", UNKNOWN, why("local tag unreadable"));
    else if (strcmp(local, live)) {
        /* The local tag can be newer and never sent, so do not call it out of date. No
         * fetch works between two object formats. */
        if (strlen(local) == strlen(live))
            r->hint = "compare both commits and do not force the tag on the server; if the "
                      "server's tag is the one to submit, note the commit of your local tag, "
                      "then replace only that copy with git fetch REMOTE "
                      "'+refs/tags/NAME:refs/tags/NAME'";
        check(r, "local_tag", WARNING, "local tag is not the advertised revision");
    }
}

/* CUT is as unclear, and only because the clone is shallow. */
enum relation { BEHIND, AHEAD, DIVERGENT, UNCLEAR, CUT };

/* Relate two different revisions. Shallow history cannot prove divergence. If the
 * relation is unclear because a query did not finish, cause says so, else it is NULL. */
static enum relation relate(struct output *o, char *local, char *live, const char **cause)
{
    int ahead = GIT(o, "merge-base", "--is-ancestor", live, local);
    *cause = why(NULL);
    int behind = GIT(o, "merge-base", "--is-ancestor", local, live);
    if (!behind || !ahead)
        return behind ? AHEAD : BEHIND;
    *cause = *cause ? *cause : why(NULL);
    if (ahead != 1 || behind != 1)
        return UNCLEAR;
    int rc = GIT(o, "rev-parse", "--is-shallow-repository");
    *cause = why(NULL);
    return rc ? UNCLEAR : !strcmp(o->data, "false\n") ? DIVERGENT :
           !strcmp(o->data, "true\n") ? CUT : UNCLEAR;
}

struct upstream {
    const char *branch, *value;
    bool merge;
};

static int upstream_order(const void *left, const void *right)
{
    const struct upstream *a = left, *b = right;
    int order = strcmp(a->branch, b->branch);
    /* Names point into one reply, so their addresses keep the file order. */
    return order ? order : (a->branch > b->branch) - (a->branch < b->branch);
}

static int upstream_name(const void *name, const void *item)
{
    return strcmp(name, ((const struct upstream *)item)->branch);
}

/* List the branches that have the target as their upstream, sorted by name, from a
 * git config -z reply with the remote and merge settings of all branches. The last
 * remote counts. The result points into the modified reply. NULL without memory. */
static struct upstream *tracking(struct output *config, const struct destination *dst,
                                 size_t *count)
{
    size_t lines = 1, used = 0;
    for (size_t i = 0; i < config->len; i += strlen(config->data + i) + 1)
        lines++;
    struct upstream *found = malloc(lines * sizeof *found);
    *count = 0;
    if (!found)
        return NULL;
    for (size_t i = 0; i < config->len;) {
        char *key = config->data + i, *value = strchr(key, '\n');
        i += strlen(key) + 1;
        if (!value || strncmp(key, "branch.", 7))
            continue;
        *value++ = 0;
        char *item = strrchr(key, '.');
        if (item < key + 7)
            continue;
        *item++ = 0;
        found[used++] = (struct upstream){key + 7, value, !strcmp(item, "merge")};
    }
    qsort(found, used, sizeof *found, upstream_order);
    for (size_t i = 0; i < used;) {
        const char *branch = found[i].branch;
        bool merge = false, remote = false;
        for (; i < used && !strcmp(found[i].branch, branch); i++)
            if (found[i].merge)
                merge |= !strcmp(found[i].value, dst->ref);
            else
                remote = !strcmp(found[i].value, dst->remote);
        if (merge && remote)
            found[(*count)++].branch = branch;
    }
    return found;
}

/* The branches that other rows cover: the current one and the one named by the
 * target. */
static bool covered(const char *branch, const struct destination *dst)
{
    const char *const names[] = {dst->branch, dst->ref};
    for (size_t i = 0; i < 2; i++)
        if (!strncmp(names[i], "refs/heads/", 11) && !strcmp(names[i] + 11, branch))
            return true;
    return false;
}

/* Relate the other local branches that track the target to the advertised commit.
 * Read their configuration, because Git reports no upstream for a branch without
 * a cached ref. At most three Git calls, whatever the number of branches. Return
 * the fixed text of a problem, or NULL. */
static const char *other_branches(struct output *o, const struct destination *dst,
                                  const char *live, enum state *state)
{
    static const char unread[] = "other local branches unreadable";
    static const char unclear[] = "insufficient history for another local branch";
    char format[128];
    const char *problem = NULL;
    size_t count, expected = 0, seen = 0;
    bool diverged = false;
    struct output *config = malloc(sizeof *config);
    *state = UNKNOWN;
    if (!config)
        return "out of memory";
    int rc = GIT(config, "config", "-z", "--get-regexp", "^branch\\..*\\.(remote|merge)$");
    if (rc) {
        free(config);
        return rc == 1 ? NULL : why("branch settings unreadable");
    }
    /* Git exits 1 when there is none, and ends each setting with a NUL byte. */
    if (!config->len || config->data[config->len - 1]) {
        free(config);
        return "branch settings unreadable";
    }
    struct upstream *branches = tracking(config, dst, &count);
    if (!branches) {
        free(config);
        return "out of memory";
    }
    for (size_t i = 0; i < count; i++)
        expected += !covered(branches[i].branch, dst);
    if (!expected)
        goto done;
    /* "AHEAD BEHIND" of the advertised commit, empty for an unreadable tip. */
    snprintf(format, sizeof format, "%%(ahead-behind:%s) %%(refname:lstrip=2)", live);
    if (GIT(o, "for-each-ref", "--format", format, "refs/heads/")) {
        problem = why(unclear);
        goto done;
    }
    /* Nothing is listed only when this clone has no local branch at all. */
    if (!o->len && !o->warned && *dst->branch) {
        if (GIT(o, "show-ref", "--exists", (char *)dst->branch) != 2)
            problem = why(unread);
        goto done;
    }
    bool warned = o->warned;
    for (size_t i = 0; i < o->len;) {
        char *record = o->data + i, *end = strchr(record, '\n');
        char *behind = strchr(record, ' ');
        char *name = behind && behind != record ? strchr(behind + 1, ' ') : behind;
        if (!end || !name || name > end) {
            problem = unread;
            break;
        }
        *end = 0;
        i += (size_t)(end - record) + 1;
        name++;
        if (covered(name, dst) ||
            !bsearch(name, branches, count, sizeof *branches, upstream_name))
            continue;
        seen++;
        if (*record == '0')
            continue;
        if (behind == record)
            problem = unread;
        else if (behind[1] != '0') /* Cut history can make an older tip look divergent. */
            diverged = true;
        else {
            *state = WARNING;
            break;
        }
    }
    /* Git skips a ref that it cannot read. Another branch is no concern here. */
    if (warned && seen < expected)
        problem = unread;
    if (*state != WARNING && diverged) {
        if (!GIT(o, "rev-parse", "--is-shallow-repository") && !strcmp(o->data, "false\n"))
            *state = WARNING;
        else if (!problem)
            problem = why(unclear);
    }
    if (*state == WARNING)
        problem = "another local branch that tracks the target has commits absent from it";
done:
    free(branches);
    free(config);
    return problem;
}

/* While HEAD is elsewhere, as in a paused rebase, unpushed work can sit on the
 * local branch named by the target, or on any other branch that tracks it. A
 * branch that is only older is no problem. One row covers them all. */
static void local_branch(struct report *r, struct output *o, const struct destination *dst,
                         char *live)
{
    char local[65];
    const char *problem = NULL;
    enum state state = UNKNOWN, other;
    int rc = strcmp(dst->branch, dst->ref) ? local_ref(o, dst->ref, local) : 2;
    if (rc != 2 && (rc || strcmp(local, live))) {
        const char *cause = rc ? why("local branch unreadable") : NULL;
        enum relation relation = rc ? UNCLEAR : relate(o, local, live, &cause);
        if (relation >= UNCLEAR)
            problem = cause ? cause : "insufficient history for the local branch";
        else if (relation != BEHIND) {
            check(r, "local_branch", WARNING, "local branch has commits absent from the target");
            return;
        }
    }
    const char *found = other_branches(o, dst, live, &other);
    if (found && (!problem || other == WARNING)) {
        problem = found;
        state = other;
    }
    if (problem)
        check(r, "local_branch", state, problem);
}

/* A plain git push sends no tag, so a tagged hand-in can be missing while its
 * branch is fine. Ask whether any local tag leads to HEAD, never for its name.
 * After a last fix the tag stays behind, so without one on HEAD look at the last
 * few commits too. Older tags are taken for release history and add no row.
 * An unreadable tag can only hide this row, so it leaves the exit code alone. */
static void head_tag(struct report *r, struct output *o, char *local)
{
    char at[80];
    snprintf(at, sizeof at, "--points-at=%s", local);
    if (GIT(o, "for-each-ref", "--count=1", at, "--format=tag", "refs/tags/") ||
        (!o->len && o->warned))
        check(r, "head_tag", SKIPPED, why("local tags unreadable"));
    else if (o->len)
        check(r, "head_tag", SKIPPED,
              "local tag on HEAD not checked; run j receipt --tag NAME");
    /* HEAD and the five commits before it. The width keeps the reply short whatever the
     * number of tags, with room for the marks of a cut or replaced commit before one. */
    else if (GIT(o, "log", "--max-count=6", "--no-show-signature", "--no-patch",
                 "--decorate-refs=refs/tags/", "--format=%<(32,trunc)%D", local, "--") ||
             (!strstr(o->data, "tag: ") && o->warned))
        check(r, "head_tag", SKIPPED, why("local tags unreadable"));
    else if (strstr(o->data, "tag: "))
        check(r, "head_tag", SKIPPED, "local tag on a recent commit, not on HEAD; "
              "if you submit a tag, run j receipt --tag NAME");
}

/* Whether a push refspec, or push.default=upstream, sends the current branch to a
 * target of another name. Unreadable settings count as no. */
static bool pushes_to(struct output *o, struct destination *dst)
{
    char key[WIDTH + 32], mode[WIDTH] = "", remote[WIDTH] = "", merge[WIDTH] = "";
    snprintf(key, sizeof key, "remote.%s.push", dst->remote);
    int rc = GIT(o, "config", "--null", "--get-all", key);
    if (!rc && (!o->len || o->data[o->len - 1]))
        return false;
    for (size_t pos = 0; !rc && pos < o->len; pos += strlen(o->data + pos) + 1)
        /* A refspec for another source redirects from neither name. */
        if (redirects(o->data + pos, dst->branch, dst->branch) &&
            !redirects(o->data + pos, dst->branch, dst->ref))
            return true;
    return rc == 1 && setting(o, NULL, "push.default", mode) &&
           (!strcmp(mode, "upstream") || !strcmp(mode, "tracking")) &&
           setting(o, dst->branch + 11, "remote", remote) && !strcmp(remote, dst->remote) &&
           setting(o, dst->branch + 11, "merge", merge) && !strcmp(merge, dst->ref);
}

/* Whether a cached ref of another configured remote contains the commit: 1 if so, 0
 * if not, -1 when a failed query or an unreadable ref leaves it open. The refs of a
 * remote that is this same repository are copies of local branches and prove nothing.
 * root is the top level. */
static int held_elsewhere(struct output *o, struct remotes *remotes, const char *remote,
                          const char *local, const char *root)
{
    char contains[80], own[WIDTH + 16];
    bool held = false, known = remote_refspecs(remotes, -1, "."), unchecked = !known;
    snprintf(contains, sizeof contains, "--contains=%s", local);
    snprintf(own, sizeof own, "refs/remotes/%s/", remote);
    for (size_t i = 0; known && !held && i < remotes->spec_count; i++) {
        const struct refspec *spec = &remotes->specs[i];
        size_t length = strcspn(spec->ref, "*");
        char prefix[WIDTH];
        /* A pattern that ends with a slash lists every ref below it. */
        if (!strcmp(spec->name, remote) || !refspec_caches(spec->source, spec->ref) ||
            strncmp(spec->ref, "refs/remotes/", 13) || length >= sizeof prefix ||
            (spec->ref[length] && (spec->ref[length + 1] || spec->ref[length - 1] != '/')))
            continue;
        memcpy(prefix, spec->ref, length);
        prefix[length] = 0;
        if (GIT(o, "for-each-ref", contains, "--format=%(refname)", prefix) || !whole_lines(o)) {
            unchecked = true;
            if (why(NULL)) /* Do not wait for a stalled Git once per remote. */
                break;
            continue;
        }
        unchecked |= o->warned; /* Git skipped a ref that it cannot read. */
        char *save = NULL;
        for (char *ref = strtok_r(o->data, "\n", &save); ref && !held;
             ref = strtok_r(NULL, "\n", &save)) {
            if (!strncmp(ref, own, strlen(own)))
                continue;
            if (cached_ref_frozen(remotes, ref)) {
                unchecked = true; /* No fetch updates it, so it can be out of date. */
                continue;
            }
            int place = cached_ref_place(remotes, -1, ".", root, spec->name, ref);
            held = place == 0 || place == 1;
            unchecked |= place == -2; /* A query about that remote failed. */
        }
    }
    return held ? 1 : unchecked ? -1 : 0;
}

static const char fetch_first[] = "fetch missing history and review the server's commits "
                                  "before you push";

/* A plain git fetch does not bring a branch that the fetch settings leave out. */
static const char *fetch_step(const struct destination *dst)
{
    struct remotes remotes = {0};
    enum fetch_gap gap = remote_refspecs(&remotes, -1, ".") ?
                         fetch_gap(&remotes, dst->remote, dst->ref) : GAP_UNREAD;
    bool left_out = gap > GAP_NONE && gap < GAP_OUTSIDE;
    remotes_free(&remotes);
    return left_out ? "a plain git fetch leaves this branch out; run git fetch with the remote "
                      "and branch names, then run receipt again" : fetch_first;
}

/* Whether two divergent commits have no common ancestor, so that Git refuses to merge
 * them. The caller has seen complete history. A failed query proves nothing. */
static bool unrelated(struct output *o, const char *local, const char *live)
{
    return GIT(o, "merge-base", (char *)local, (char *)live) == 1 && !o->len &&
           !o->warned && !why(NULL);
}

/* Whether git filter-branch moved this cached branch to commit. Then no server is known
 * to have had it. A failed query counts, as the caller needs proof of the opposite. */
static bool rewritten_to(struct output *o, char *cached, const char *commit)
{
    return GIT(o, "log", "-g", "--no-show-signature", "--no-patch",
               "--basic-regexp", "--grep-reflog=^filter-branch: rewrite", "--format=%H", cached, "--") ||
           o->warned || !whole_lines(o) || strstr(o->data, commit);
}

/* Put the entry before the one that a line of git log -g names after its commit in text. */
static void entry_before(const char *line, char *text, size_t size)
{
    const char *name = strchr(line, ' '), *at = name ? strstr(name, "@{") : NULL;
    snprintf(text, size, "%.*s@{%lu}", at ? (int)(at - name) - 1 : 0, at ? name + 1 : "",
             at ? strtoul(at + 2, NULL, 10) + 1 : 0);
}

/* Whether HEAD has commits that git filter-branch wrote here, while the target has
 * those from before. A merge would bring back what the rewrite removed. HEAD can have only a
 * part of the result, as after an amend or for a branch that was behind. foreign: HEAD and
 * the target share no history. One Git call for most clones, at most four more after a
 * rewrite, and one more if foreign. */
static bool rewritten_here(struct output *o, const struct destination *dst, bool foreign,
                           const char *local, const char *live)
{
    char cached[2 * WIDTH + 32], first[sizeof cached], contains[80], commit[65];
    /* The reflog of HEAD also has a rewrite of the current branch only, and serves a tag.
     * The brackets make a glob, so that a missing cached branch is no error. */
    bool branch = !strncmp(dst->ref, "refs/heads/", 11) && dst->ref[11];
    size_t length = branch ? strlen(dst->ref + 11) - 1 : 0;
    snprintf(cached, sizeof cached, "--glob=refs/remotes/%s/%.*s[%c]", dst->remote,
             (int)length, dst->ref + 11, branch ? dst->ref[11 + length] : '/');
    if (!GIT(o, "log", "-g", "--no-show-signature", "--no-patch",
             "--basic-regexp", "--grep-reflog=^filter-branch: rewrite", "--format=%H %gD", cached, "HEAD", "--") &&
        !o->warned && o->len && whole_lines(o)) {
        o->data[o->len - 1] = 0;
        const char *last = strrchr(o->data, '\n');
        snprintf(commit, sizeof commit, "%.*s", (int)strcspn(o->data, " "), o->data);
        entry_before(last ? last + 1 : o->data, cached, sizeof cached);
        entry_before(o->data, first, sizeof first);
        if (valid_oid(commit) && !GIT(o, "merge-base", commit, (char *)local) &&
            line(o, commit, sizeof commit) &&
            GIT(o, "merge-base", "--is-ancestor", commit, (char *)live) == 1) {
            /* The target can also differ for another reason. It has old commits if it met
             * the history before the latest or the first rewrite where HEAD does not. If
             * those entries expired, assume so: the advice is the careful one. */
            int rc = GIT(o, "merge-base", (char *)live, first, cached);
            if (rc != 1 && (rc || !line(o, commit, sizeof commit) ||
                            GIT(o, "merge-base", "--is-ancestor", commit, (char *)local)))
                return true;
        }
    }
    /* Without that reflog entry, the commit from before is the evidence. */
    snprintf(contains, sizeof contains, "--contains=%s", live);
    snprintf(cached, sizeof cached, "refs/original/refs/remotes/%s/", dst->remote);
    return foreign && !GIT(o, "for-each-ref", contains, "--format=%(refname)", cached) &&
           !o->warned && o->len;
}

/* Whether the target had commit before, although it lacks it now: its cached copy still
 * contains it, or the reflog of that copy lists it. At most three Git calls. A copy that no
 * fetch updates, a missing reflog and a failed query prove nothing. */
static bool seen_on_target(struct output *o, const struct remotes *b,
                           const struct destination *dst, enum relation relation,
                           const char *commit)
{
    char contains[80], cached[2 * WIDTH + 16], base[65];
    snprintf(cached, sizeof cached, "refs/remotes/%s/%s", dst->remote, dst->ref + 11);
    if (copy_of(b, dst->remote, cached, dst->ref) != 1)
        return false;
    if (relation == AHEAD) { /* Else the copy was updated, or a fetch hint came first. */
        snprintf(contains, sizeof contains, "--contains=%s", commit);
        if (GIT(o, "for-each-ref", contains, "--format=%(objectname)", cached) || o->warned ||
            !whole_lines(o))
            return false;
        if (line(o, base, sizeof base))
            return !rewritten_to(o, cached, base);
    }
    /* The result is the commit itself only if that ref once led to it. */
    return !GIT(o, "merge-base", "--fork-point", cached, (char *)commit) && !o->warned &&
           line(o, base, sizeof base) && !strcmp(base, commit) &&
           !rewritten_to(o, cached, commit);
}

/* A push, or a merge before it, would bring back what someone may have removed. */
#define TAKEN_BACK "this remote had the commits of HEAD before; someone may have removed them " \
                   "on purpose, or its address changed, so agree with your team before you " \
                   "merge or push"

#define REWRITTEN_HERE "git filter-branch rewrote these commits here, and the server has the " \
                       "old ones; merging them, or copying files into a new clone, can bring " \
                       "back what you removed; agree with your team, then see Rewritten " \
                       "history in the departure guide before you push"

#define NEW_CLONE "clone the server's repository in a new folder, copy your files to " \
                  "the right branch there without the old .git, then commit them"

/* Name the next safe action for each relation of HEAD to a branch or tag. Never
 * suggest a forced push, moving a published tag, or a push to the target while
 * HEAD is elsewhere: it would send the wrong commits or none. root is the top level
 * when the remote was chosen by default, else NULL. */
static const char *next_step(struct output *o, struct destination *dst,
                             enum relation relation, const char *local, const char *live,
                             const char *root)
{
    static const char merge_first[] = "another branch is checked out; merge its commits "
                                      "into the target first, or check it with --branch";
    static const char switch_first[] = "another branch is checked out; switch to the branch "
                                       "you submit, then run receipt again";
    static const char keep_first[] = "HEAD is on no branch; finish any rebase, or put its "
                                     "commits on a branch before you leave them";
    static const char *const elsewhere[][2] = {
        [BEHIND] = {switch_first, "HEAD is on no branch; finish any rebase, then switch to "
                                  "the branch you submit"},
        [AHEAD] = {merge_first, keep_first},
        [DIVERGENT] = {merge_first, keep_first},
        [UNCLEAR] = {switch_first, keep_first},
        [CUT] = {"another branch is checked out; run git fetch --unshallow REMOTE to compare "
                 "it with the target, then run receipt again",
                 "HEAD is on no branch; run git fetch --unshallow REMOTE to compare it with "
                 "the target, then run receipt again"},
    };
    static const char *const steps[][2] = {
        [BEHIND] = {"review the server's commits, then update your branch",
                    "the tag has later commits than HEAD; review them first"},
        [AHEAD] = {"push your latest commits to this branch, then run receipt again",
                   "the tag lacks your latest commits; check the resubmission rules"},
        [DIVERGENT] = {"review and integrate the server's commits before you push",
                       "HEAD and the tag have different commits; review both first"},
        [UNCLEAR] = {fetch_first,
                     "fetch missing history and review the tagged commit first"},
        [CUT] = {"this clone is shallow; run git fetch --unshallow REMOTE, then run receipt "
                 "again before you push",
                 "this clone is shallow; run git fetch --unshallow REMOTE, then run receipt "
                 "again"},
    };
    bool tag = !strncmp(dst->ref, "refs/tags/", sizeof "refs/tags/" - 1);
    bool detached = !*dst->branch;
    bool other = !tag && strcmp(dst->branch, dst->ref) && (detached || !pushes_to(o, dst));
    if (relation == CUT) {
        struct remotes settings = {0};
        bool writes = fetch_writes_branches(&settings, -1, ".") != 0;
        writes &= other || tag || !push_mirrors(&settings, dst->remote);
        remotes_free(&settings);
        if (writes)
            return "this clone is shallow, and a plain git fetch can overwrite local branches; "
                   "run git fetch --refmap= --unshallow REMOTE NAME with the name of the target "
                   "on the server, then run receipt again before you push";
    }
    bool foreign = relation == DIVERGENT && unrelated(o, local, live);
    if (relation == DIVERGENT && rewritten_here(o, dst, foreign, local, live)) {
        struct remotes settings = {0};
        bool mirrored = remote_refspecs(&settings, -1, ".") &&
                        push_mirrors(&settings, dst->remote);
        remotes_free(&settings);
        return mirrored ? MIRRORS REWRITTEN_HERE : REWRITTEN_HERE;
    }
    if (foreign && other && !detached) /* It can be separate on purpose. */
        return "another branch is checked out and shares no history with the target; check it "
               "with --branch, or " NEW_CLONE;
    if (foreign && detached && (other || tag)) /* As in a rebase that rewrites the root. */
        return "HEAD is on no branch and shares no history with the target; finish any rebase, "
               "switch to the branch you submit, or " NEW_CLONE;
    if (foreign && tag)
        return "HEAD shares no history with the target; switch to the branch you submit, or "
               NEW_CLONE;
    struct remotes remotes = {0};
    if (other) {
        /* A merge into the target would bring them back too. Without a branch, the
         * commits have to be kept first. */
        bool back = !detached && (relation == AHEAD || relation == DIVERGENT) &&
                    remote_refspecs(&remotes, -1, ".") &&
                    seen_on_target(o, &remotes, dst, relation, local);
        remotes_free(&remotes);
        return back ? TAKEN_BACK : elsewhere[relation][detached];
    }
    if (tag || relation == BEHIND)
        return steps[relation][tag];
    bool read = remote_refspecs(&remotes, -1, "."), mirror = push_mirrors(&remotes, dst->remote);
    bool named = any_mirror(&remotes);
    /* The default can be the repository of the course, where answers do not belong. */
    int held = relation == AHEAD && root ?
               held_elsewhere(o, &remotes, dst->remote, local, root) : 0;
    /* Other remotes that could not be checked do not hide this, but a stalled Git does. */
    bool seen = read && (!held || (held < 0 && !why(NULL))) && !foreign && (relation == AHEAD || relation == DIVERGENT) &&
                seen_on_target(o, &remotes, dst, relation, local);
    remotes_free(&remotes);
    if (foreign)
        return mirror ? MIRRORS "HEAD shares no history with the target, so " NEW_CLONE :
                        "HEAD shares no history with the target; " NEW_CLONE;
    if (seen)
        return mirror ? MIRRORS TAKEN_BACK : TAKEN_BACK;
    if (mirror)
        return relation == DIVERGENT ?
                   MIRRORS "integrate the server's commits, then run receipt again" :
               relation == CUT ?
                   MIRRORS "this clone is shallow; run git fetch --refmap= --unshallow REMOTE "
                   "BRANCH with its name on the server, then run receipt again" :
               relation == UNCLEAR ? /* A mirror fetch would write over local branches. */
                   MIRRORS "run git fetch --refmap= REMOTE BRANCH with its name on the server, "
                   "then run receipt again" :
               held ? MIRRORS "other remotes may already have these commits; choose the "
                      "submission remote with --remote NAME" :
                      MIRRORS "to send only this branch, " MIRROR_OFF "BRANCH";
    if (relation == AHEAD) {
        if (held > 0)
            return "another remote already has these commits, as last seen; choose the "
                   "submission remote with --remote NAME before you push";
        if (held < 0 && !read)
            return "could not read your remote settings; check git remote -v and git config "
                   "remote.REMOTE.mirror before you push";
        if (held < 0)
            return "could not check your other remotes; check the submission remote with "
                   "git remote -v before you push";
        if (!read)
            return mirror_unread;
        if (named)
            return NAMED_PUSH;
    }
    return steps[relation][tag];
}

static void compare(struct report *r, struct output *o, char *local, char *live,
                    struct destination *dst, const char *root)
{
    if (!strcmp(local, live)) {
        check(r, "revision", PASS, "synchronized");
        check(r, "unpushed", PASS, "none");
        return;
    }
    const char *cause;
    enum relation relation = relate(o, local, live, &cause);
    r->hint = next_step(o, dst, relation, local, live, root);
    if (relation == BEHIND) {
        check(r, "revision", FAIL, "behind");
        check(r, "unpushed", PASS, "none");
    } else if (relation < UNCLEAR) {
        check(r, "revision", FAIL, relation == AHEAD ? "ahead" : "divergent");
        check(r, "unpushed", FAIL, "HEAD absent from target history");
    } else {
        check(r, "revision", FAIL, "different");
        check(r, "unpushed", UNKNOWN, cause ? cause : "insufficient history");
    }
}

/* Git for macOS composes the accents of its arguments and can find the file
 * under other bytes than the given ones. A path queried alone needs no match. */
static enum state accented(struct output *o, char *live, char *path)
{
    const char *p = path, *name;
    while (*p && (unsigned char)*p < 128)
        p++;
    if (!*p)
        return FAIL;
    if (GIT(o, "ls-tree", "-z", "--full-tree", live, "--", path))
        return UNKNOWN;
    if (!o->len)
        return FAIL;
    size_t length = tree_record(o, 0, strlen(live), &name);
    if (!length || length + 1 != o->len)
        return UNKNOWN;
    return !strncmp(o->data, "100644 blob ", 12) ||
           !strncmp(o->data, "100755 blob ", 12) ? PASS : FAIL;
}

/* The required paths that Git did not list, and what the whole tree has instead. */
struct absent_paths {
    const char *const *paths;
    struct near_name *near;
    size_t count;
};

static int compare_entry(void *context, const char *record, const char *name, size_t len)
{
    const struct absent_paths *absent = context;
    (void)len;
    for (size_t i = 0; i < absent->count; i++)
        if (absent->paths[i])
            compare_name(&absent->near[i], record, name, absent->paths[i]);
    return 0;
}

/* Keep each argv within the adapter limit while preserving caller order.
 * Only a complete tree listing can establish that a regular file is absent. */
static void required(struct report *r, struct output *o, char *live, struct options *opt)
{
    enum { BATCH = 16 };
    _Static_assert((int)MAX_PATHS <= (int)MISSING_LIMIT, "hints cover every path");
    enum state states[MAX_PATHS];
    const char *missing[MAX_PATHS] = {NULL}, *hints[MAX_PATHS] = {NULL};
    const char *kinds[MAX_PATHS] = {NULL};
    bool any = false, stalled = false;
    for (size_t first = 0; first < opt->count; first += BATCH) {
        size_t count = opt->count - first;
        if (count > BATCH)
            count = BATCH;
        bool present[BATCH] = {false};
        const char *other[BATCH] = {NULL}; /* Why an entry is not a file. */
        char **paths = opt->paths + first;
        char *args[BATCH + 6] = {"ls-tree", "-z", "--full-tree", live, "--"};
        for (size_t j = 0; j < count; j++)
            args[5 + j] = paths[j];
        bool ok = live && !git_run(o, args);
        for (size_t pos = 0; ok && pos < o->len;) {
            const char *entry = o->data + pos;
            const char *path;
            size_t length = tree_record(o, pos, strlen(live), &path);
            if (!length) {
                ok = false;
                break;
            }
            bool regular = !strncmp(entry, "100644 blob ", 12) ||
                           !strncmp(entry, "100755 blob ", 12);
            for (size_t j = 0; j < count; j++)
                if (!strcmp(paths[j], path)) {
                    if (regular)
                        present[j] = true;
                    else
                        other[j] = entry_hint(entry);
                }
            pos += length + 1;
        }
        for (size_t j = 0; j < count; j++) {
            states[first + j] = !ok ? UNKNOWN : present[j] ? PASS :
                                accented(o, live, paths[j]);
            if (states[first + j] == FAIL && other[j]) {
                kinds[first + j] = other[j];
            } else if (states[first + j] == FAIL) {
                missing[first + j] = paths[j];
                any = true;
            }
            stalled = stalled || git_last_failure() == GIT_TIMEOUT;
        }
    }
    if (any && !stalled) { /* A reason is not worth another time limit. */
        struct near_name near[MAX_PATHS] = {{0}};
        struct absent_paths absent = {missing, near, opt->count};
        bool listed = tree_walk(o, live, compare_entry, &absent);
        for (size_t i = 0; listed && i < opt->count; i++)
            hints[i] = near[i].hint;
        missing_hints(missing, hints, opt->count);
        for (size_t i = 0; listed && i < opt->count; i++)
            if (!hints[i])
                hints[i] = near[i].parent ? near[i].parent : near[i].deeper;
    }
    for (size_t i = 0; i < opt->count; i++) {
        r->hint = kinds[i] ? kinds[i] : hints[i];
        check(r, "required_file", states[i], opt->paths[i]);
    }
}

/* A pointer satisfies a required path although its real content is elsewhere. */
static void pointers(struct report *r, struct output *o, char *live, struct options *opt)
{
    char *paths[MAX_PATHS + RULE_LIMIT];
    size_t count = 0, rules = opt->rules ? opt->rules->count : 0;
    for (size_t i = 0; i < opt->count + rules; i++) {
        const struct rule *rule = i < opt->count ? NULL : &opt->rules->entries[i - opt->count];
        if (rule && rule->kind != REQUIRE)
            continue;
        char *path = rule ? (char *)rule->path : opt->paths[i];
        size_t seen = 0;
        while (seen < count && strcmp(paths[seen], path))
            seen++;
        if (seen == count)
            paths[count++] = path;
    }
    lfs_pointers(r, o, live, paths, count);
}

static int count_link(void *context, const char *record, const char *name, size_t len)
{
    (void)name;
    (void)len;
    *(size_t *)context += !strncmp(record, "160000 ", 7);
    return 0;
}

/* Report gitlinks in the advertised tree without entering them. Only a complete
 * listing counts. remote is the address that advertised the commit. */
static void submodule_links(struct report *r, struct output *o, char *live, const char *remote)
{
    static const char unknown[] = "target tree not listed";
    size_t links = 0;
    const char *detail = !live || !tree_walk(o, live, count_link, &links) ? unknown :
                         links ? "present in target commit; contents not verified" :
                                 "none in target commit";
    check(r, "submodule_links", SKIPPED, detail);
    if (!live) /* Another check already says why. */
        return;
    unsigned sources = 0;
    int embedded = detail == unknown ? -1 : links ? undeclared_links(o, live, links, &sources) : 0;
    if (embedded == MODULES_NOT_FETCHED) {
        r->hint = "run git show ID:.gitmodules with the remote_commit ID, then run receipt again";
        check(r, "embedded_repos", UNKNOWN, ".gitmodules not fetched by this partial clone");
    } else if (embedded < 0)
        check(r, "embedded_repos", UNKNOWN, why(detail == unknown ? unknown :
              ".gitmodules of the target commit unreadable"));
    else if (embedded) {
        r->hint = "with the remote_commit ID, find mode 160000 with git ls-tree -r --full-tree ID";
        check(r, "embedded_repos", WARNING,
              "embedded Git repository; files not in the submission");
    }
    if (embedded >= 0 && local_sources(sources, remote)) {
        r->hint = "with the remote_commit ID, review the urls in git show ID:.gitmodules";
        check(r, "local_submodules", WARNING,
              "submodule url leads to a local path or inside this repository");
    }
}

/* The commit holds only the text of a link. A clone cannot follow one that leads
 * outside. One bad link is certain even when another cannot be read. */
static void symbolic_links(struct report *r, struct output *o, const char *live)
{
    unsigned found = outside_links(o, -1, live);
    if (found & LINKS_UNFETCHED) {
        r->hint = "with the remote_commit ID, run git ls-tree -r --full-tree ID | "
                  "awk '/^120000/{print $3}' | git cat-file --batch-check";
        check(r, "outside_links", UNKNOWN, "symbolic links not fetched by this partial clone");
    } else if (found & LINKS_UNREAD)
        check(r, "outside_links", UNKNOWN, why("symbolic links of the target commit unreadable"));
    if (found & LINKS_OUTSIDE) {
        r->hint = "with the remote_commit ID, find mode 120000 with git ls-tree -r --full-tree ID";
        check(r, "outside_links", WARNING,
              "symbolic link leads outside the repository; its target is not in the submission");
    }
}

/* The checkouts here tell whether others can fetch what the target commit records. */
static void submodule_commits(struct report *r, struct output *o, const char *root,
                              const char *live)
{
    enum push_advice advice;
    enum submodule_refs refs = submodule_refs(NULL, o, -1, root, live, &advice);
    if (!refs)
        return;
    const char *detail;
    enum state state = submodule_refs_row(refs, &detail);
    r->hint = submodule_refs_hint(refs, advice);
    check(r, "submodule_uncached", state, detail);
}

static void inspect(struct report *r, struct output *o, struct options *opt, bool offline)
{
    char root[WIDTH], local[65], live[65], tag_object[65], type[16], after[65];
    struct destination initial = {0}, final = {0};
    char *remote = initial.remote, *ref = initial.ref, fetch[WIDTH], final_fetch[WIDTH];
    int probe = GIT(o, "version");
    if (probe) {
        check(r, "git", UNKNOWN, git_missing() ? GIT_REQUIRED : why(git_probe_failure(probe)));
        return;
    }
    if (worktree_root(o, ".", root, sizeof root)) {
        /* Plain output only, so that JSON members stay as they are. */
        const char *detail = why("Git worktree unavailable");
        if (!r->json)
            r->hint = folder_gone() ? GONE_HINT :
                      repository_refused(o, -1) ? REFUSED_HINT : NULL;
        check(r, "repository", UNKNOWN, detail);
        return;
    }
    struct inspection in = {0};
    enum submodule_folders folders = !inspection_list(&in, o, -1, root) ? SUBMODULES_UNKNOWN :
                                     inspected_submodules(&in, o, -1, root, false);
    const char *unread = folders == SUBMODULES_UNKNOWN ? why("submodule folders unavailable") :
                         "files in a submodule folder without a usable .git";
    if (folders == SUBMODULE_HERE) {
        r->hint = COPY_FOLDER_HINT;
        check(r, "repository", UNKNOWN, "submodule folder without a usable .git");
        inspection_close(&in);
        return;
    }
    const char *name = strrchr(root, '/');
    check(r, "repository", PASS, name && name[1] ? name + 1 : root);
    int ignored = directory_ignored(o, root);
    if (ignored)
        check(r, "directory", ignored < 0 ? UNKNOWN : WARNING, ignored < 0 ?
              why("cannot tell whether Git ignores this directory") :
              "files here are ignored by Git, not in this receipt. Run j departure here");
    bool has_head = resolve_commit(o, NULL, local);
    check(r, "head", has_head ? PASS : UNKNOWN, has_head ? local : head_problem(o));
    struct session initial_worktree;
    bool worktree_known = worktree(r, o, &initial_worktree, root, &in, has_head);
    unfinished(r, o);
    check(r, "submodules", SKIPPED, "not inspected");
    if (folders) {
        r->hint = folders == SUBMODULE_UNUSABLE ? LOOSE_FILES_HINT : NULL;
        check(r, "submodule_files", UNKNOWN, unread);
    }
    check(r, "ignored_files", SKIPPED, "not inspected");
    bool known = false, typed = false, commit = false, queried = false;
    bool absent = false; /* The remote answered without the requested ref. */
    bool foreign = false; /* Its IDs have another length, so another object format. */
    bool resolved = target(o, opt, &initial);
    if (!resolved) {
        check(r, "target", UNKNOWN, why(initial.problem));
    } else {
        check(r, "target", PASS, ref);
        if (destination_url(r, o, root, remote, fetch) && receivable(r, root, fetch)) {
            check(r, "remote", PASS, remote);
            if (local_url(fetch)) /* It can be a network share, so do not warn. */
                check(r, "local_remote", SKIPPED,
                      "local path, may not be the submission server");
            if (offline)
                check(r, "remote_commit", UNKNOWN, "offline by request");
            else if (unencrypted(fetch)) {
                r->hint = "if the server also has an https:// or SSH address, "
                          "give it to this remote, then run receipt again";
                check(r, "remote_commit", UNKNOWN, "http:// and git:// are not queried");
            } else if (strstr(fetch, "://") && !ssh_url(fetch) &&
                     strncmp(fetch, "file://", 7) && saves_cookies(o))
                check(r, "remote_commit", UNKNOWN,
                      why("repository cookie settings; remote not queried"));
            else {
                queried = true;
                char ssh[SSH_WIDTH];
                const char *note = ssh_select(o, fetch, ssh, sizeof ssh);
                if (note)
                    check(r, "ssh_command", SKIPPED, note);
                int unverified = https_unverified(o, fetch);
                if (unverified)
                    check(r, "https_identity", unverified < 0 ? UNKNOWN : WARNING,
                          unverified < 0 ? why("certificate check settings unclear") :
                          "certificate checks off; server identity not verified");
                git_set_ssh_command(*ssh ? ssh : NULL);
                git_watch_packets(https_url(fetch));
                known = advertised(r, o, remote, fetch, note, initial.branch,
                                   has_head ? local : NULL, ref, live, tag_object, &absent);
                git_watch_packets(false);
                git_set_ssh_command(NULL);
            }
        }
    }
    if (known) {
        foreign = has_head && strlen(live) != strlen(local);
        typed = !GIT(o, "cat-file", "-t", live) && line(o, type, sizeof type);
        commit = typed && !strcmp(type, "commit");
        if (typed && !commit) {
            check(r, "object", FAIL, "target does not resolve to a commit");
        } else if (foreign)
            check(r, "object", UNKNOWN, "server uses another Git object format; "
                  "this clone cannot fetch or push there");
        else if (!commit)
            check(r, "object", UNKNOWN, why("target object unavailable locally; "
                  "fetch the target ref shown above and run receipt again"));
    }
    if (known && opt->tag)
        local_tag(r, o, ref, live);
    else if (known)
        local_branch(r, o, &initial, live);
    if (has_head && !opt->tag)
        head_tag(r, o, local);
    if (opt->expect) {
        if (!known)
            check(r, "expected_commit", SKIPPED, "no advertised revision");
        else if (strcmp(opt->expect, live))
            check(r, "expected_commit", FAIL,
                  !strcmp(opt->expect, tag_object) && (!typed || commit) ?
                  "ID is the advertised tag object; use remote_commit ID" :
                  "different advertised revision");
        else if (!typed)
            check(r, "expected_commit", SKIPPED, "commit type unverified");
        else if (!commit)
            check(r, "expected_commit", FAIL, "advertised object is not a commit");
        else
            check(r, "expected_commit", PASS, "matches advertised commit");
    }
    if (has_head && commit)
        compare(r, o, local, live, &initial, opt->remote ? NULL : root);
    else {
        bool different = known && has_head && strcmp(local, live);
        if (different && !typed) { /* Another type of object already failed. */
            r->hint = foreign ? "clone the server's repository and bring your work there" :
                                next_step(o, &initial, UNCLEAR, local, live, NULL);
            if (r->hint == fetch_first)
                r->hint = fetch_step(&initial);
        } else if (different)
            r->hint = "check the ref name; it does not lead to a commit";
        check(r, "revision", different ? FAIL : SKIPPED,
              different ? "different" : "no comparison");
        check(r, "unpushed", known && has_head ? UNKNOWN : SKIPPED, "no comparison");
    }
    submodule_links(r, o, commit ? live : NULL, fetch);
    if (commit && !folders)
        submodule_commits(r, o, root, live);
    if (commit)
        symbolic_links(r, o, live);
    if (absent) {
        /* That failure is definitive and leaves no revision to inspect. */
        for (size_t i = 0; i < opt->count; i++)
            check(r, "required_file", SKIPPED, opt->paths[i]);
        if (opt->rules)
            rules_skip(opt->rules, r);
    } else {
        required(r, o, commit ? live : NULL, opt);
        if (opt->rules)
            rules_check(opt->rules, r, o, commit ? live : NULL, false);
        if (commit)
            pointers(r, o, live, opt);
    }
    if (!opt->rules && !opt->count)
        check(r, "required_file", SKIPPED, "no paths supplied");
    const char *snapshot_error = NULL;
    if (has_head && (!resolve_commit(o, NULL, after) || strcmp(local, after)))
        snapshot_error = "HEAD changed during inspection";
    else if (resolved && (!target(o, opt, &final) ||
                          strcmp(initial.branch, final.branch) ||
                          strcmp(initial.remote, final.remote) || strcmp(initial.ref, final.ref)))
        snapshot_error = "branch or target changed during inspection";
    else if (queried && (!destination_url(NULL, o, root, remote, final_fetch) ||
                         strcmp(fetch, final_fetch)))
        snapshot_error = "remote destination changed or unavailable";
    /* A change seen by any closing check outweighs a Git call that did not finish. */
    const char *stopped = snapshot_error ? why(NULL) : NULL;
    if (stopped)
        snapshot_error = NULL;
    if (worktree_known) {
        struct session final_worktree;
        int failed = scan_changes(&final_worktree, o, ".", root);
        const char *cause = failed ? why(NULL) : NULL;
        if (cause)
            stopped = stopped ? stopped : cause;
        else if (failed ||
                 initial_worktree.staged != final_worktree.staged ||
                 initial_worktree.modified != final_worktree.modified ||
                 initial_worktree.untracked != final_worktree.untracked ||
                 initial_worktree.conflicts != final_worktree.conflicts) {
            if (!snapshot_error)
                snapshot_error = "worktree changed or unavailable during inspection";
        }
    }
    if (!folders) {
        /* After every scan, so that one pass over the commits covers them all. */
        folders = unusable_submodules(o, -1, root, true);
        if (folders == SUBMODULE_NO_COMMIT) {
            r->hint = NO_COMMIT_HINT;
            check(r, "submodule_commit", UNKNOWN, NO_SUBMODULE_COMMIT);
        } else if (folders == SUBMODULES_UNKNOWN)
            check(r, "submodule_files", UNKNOWN, why("submodule folders unavailable"));
        else if (folders && !snapshot_error)
            snapshot_error = "worktree changed or unavailable during inspection";
    }
    int letters = worktree_known ? inspected_letters(&in, -1, root) : 0;
    inspection_close(&in);
    if (letters < 0)
        check(r, "letter_case", UNKNOWN, UNREAD_LETTERS);
    else if (letters) {
        r->hint = "find the names on disk with git -c core.ignoreCase=false status -uall; "
                  "if Git has the right name, as after a pull, rename yours back; if not, "
                  "for a file, git mv OLD NEW works after the rename; for a folder, "
                  "git mv OLD TMP, then git mv TMP NEW, with an unused TMP; commit and push";
        check(r, "letter_case", WARNING, RENAMED_LETTERS);
    }
    /* Last, to cover every answer above. If .git was damaged meanwhile, Git gave
     * them from a repository above it. */
    char final_root[WIDTH];
    if (worktree_root(o, ".", final_root, sizeof final_root) || strcmp(root, final_root)) {
        const char *cause = why(NULL);
        if (!cause)
            snapshot_error = "repository changed or unavailable during inspection";
        else if (!stopped)
            stopped = cause;
    }
    if (snapshot_error || stopped)
        check(r, "snapshot", UNKNOWN, snapshot_error ? snapshot_error : stopped);
}

/* Store the value of one option. On failure, name the option and the expected
 * form. Never repeat the input, which can hold a private URL or path. A value
 * attached with = cannot be a following option, so it can start with --. */
static bool set_option(struct options *opt, const char *arg, char *value, bool attached)
{
    static const char *const names[] = {"--remote", "--branch", "--tag", "--spec", "--expect"};
    char **const slots[] = {&opt->remote, &opt->branch, &opt->tag, &opt->spec, &opt->expect};
    const char *problem = NULL;
    char **slot = NULL;
    bool path = !strcmp(arg, "--require");
    for (size_t i = 0; i < sizeof names / sizeof *names; i++)
        if (!strcmp(arg, names[i]))
            slot = slots[i];
    if (!slot && !path) {
        size_t length = strcspn(arg, "=");
        for (size_t i = 0; arg[length] && i < sizeof names / sizeof *names; i++)
            if (strlen(names[i]) == length && !strncmp(arg, names[i], length)) {
                fprintf(stderr,
                        "Invalid arguments: %s needs a space before its value, not =. "
                        "See j receipt --help.\n",
                        names[i]);
                return false;
            }
        fprintf(stderr, "Invalid arguments: %s. See j receipt --help.\n",
                strcmp(arg, "--help") ? "unknown option or unexpected value" : "use --help alone");
        return false;
    }
    if (value && !*value)
        problem = "needs a value, but the value is empty (a shell variable may not be set)";
    else if (!attached && (!value || !strncmp(value, "--", 2)))
        problem = "needs a value that does not start with --";
    else if (path && opt->count == MAX_PATHS)
        problem = "can be used at most 64 times";
    else if (path && !valid_path(value))
        problem = "needs a file path from the repository root, "
                  "without ./, .., // or a leading or final /";
    else if (slot && *slot)
        problem = "can be used only once";
    else if ((slot == &opt->branch && opt->tag) || (slot == &opt->tag && opt->branch))
        problem = "conflicts with an earlier option; choose either --branch or --tag";
    else if (slot == &opt->remote && !name_ok(value))
        problem = "needs a simple remote name such as origin, not a URL or path";
    else if (slot == &opt->expect && !valid_oid(value))
        problem = "needs a full lowercase commit ID of 40 or 64 hexadecimal digits";
    if (problem) { /* Here arg is a known option, not free text. */
        fprintf(stderr, "Invalid arguments: %s %s. See j receipt --help.\n", arg, problem);
        return false;
    }
    if (path)
        opt->paths[opt->count++] = value;
    else
        *slot = value;
    return true;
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
        else if (!strncmp(arg, "--require=", sizeof "--require=" - 1)) {
            if (!set_option(&opt, "--require", arg + sizeof "--require=" - 1, true))
                return 64;
        } else {
            i++;
            if (!set_option(&opt, arg, i < argc ? argv[i] : NULL, false))
                return 64;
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
}

bool receipt_remote(struct output *o, char remote[RECEIPT_REMOTE])
{
    _Static_assert((int)RECEIPT_REMOTE == (int)WIDTH, "remote name capacity");
    struct options opt = {0};
    struct destination dst = {0};
    if (!target(o, &opt, &dst))
        return false;
    strcpy(remote, dst.remote);
    return true;
}

static int compare_key(const void *a, const void *b)
{
    return strcmp(*(const char *const *)a, *(const char *const *)b);
}

/* Whether a setting is present that can make target() refuse a branch with an
 * upstream. True also when that is unclear: this only saves the questions of
 * target(), which decides. Set others when a branch names another remote than this one. */
static bool unusual_settings(struct output *o, const char *only, bool *others)
{
    int rc = GIT(o, "config", "--null", "--get-regexp",
                 "\\.(push|pushdefault|pushremote|merge)$|^branch\\..*\\.remote$|^push\\.default$");
    if (rc)
        return rc != 1;
    if (!o->len || o->data[o->len - 1])
        return true;
    const char *end = o->data + o->len;
    const char **merges = NULL;
    size_t count = 0, cap = 0;
    bool unusual = false;
    for (char *key = o->data, *next; key < end; key = next) {
        next = key + strlen(key) + 1;
        char *value = strchr(key, '\n');
        if (!value) {
            unusual = true;
            goto done;
        }
        *value++ = 0; /* Only keys stay comparable below. */
        size_t length = strlen(key);
        bool merge = length > 6 && !strcmp(key + length - 6, ".merge");
        bool remote = length > 7 && !strcmp(key + length - 7, ".remote");
        if (!strcmp(key, "push.default")) {
            if (pushes_by_name(value)) {
                unusual = true;
                goto done;
            }
        } else if (!strncmp(key, "branch.", 7) && remote) {
            if (strcmp(value, ".") && !name_ok(value)) {
                unusual = true;
                goto done;
            }
            *others |= strcmp(value, ".") && strcmp(value, only);
        } else if (!strncmp(key, "branch.", 7) && merge) {
            if (strncmp(value, "refs/heads/", 11)) {
                unusual = true;
                goto done;
            }
            if (count == cap) {
                size_t next_cap = cap ? cap * 2 : 64;
                if (next_cap <= cap || next_cap > (size_t)-1 / sizeof *merges) {
                    unusual = true;
                    goto done;
                }
                const char **grown = realloc(merges, next_cap * sizeof *merges);
                if (!grown) {
                    unusual = true;
                    goto done;
                }
                merges = grown;
                cap = next_cap;
            }
            merges[count++] = key;
        } else if (!strncmp(key, "remote.", 7) || !strncmp(key, "branch.", 7)) {
            unusual = true;
            goto done;
        }
    }
    if (count > 1) {
        qsort(merges, count, sizeof *merges, compare_key);
        for (size_t i = 1; i < count; i++)
            if (!strcmp(merges[i - 1], merges[i])) {
                unusual = true;
                break;
            }
    }
done:
    free(merges);
    return unusual;
}

int receipt_chooses(struct output *o, const char *only, bool *others)
{
    if (!unusual_settings(o, only, others))
        return 1;
    *others = true; /* Not every setting was read. */
    struct options opt = {0};
    struct destination dst = {0};
    return target(o, &opt, &dst) ? 1 : dst.unread ? -1 : 0;
}
