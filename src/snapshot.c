#define _XOPEN_SOURCE 700
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>

/* Git -C changes directories, but inherited repository paths still take
 * precedence. Refuse these before inspecting a separately saved worktree.
 * Never strip them globally, as current-worktree commands may depend on them. */
bool saved_git_allowed(void)
{
    static const char *const overrides[] = {
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_IMPLICIT_WORK_TREE",
        "GIT_CONFIG"
    };
    for (size_t i = 0; i < sizeof overrides / sizeof *overrides; i++)
        if (getenv(overrides[i]))
            return false;
    return true;
}

/* A moved project must not silently resolve to a parent repository or symlink.
 * A replacement clone at the same path still requires the user's trust. */
bool saved_root_accessible(const char *root)
{
    char *actual = realpath(root, NULL);
    bool same = actual && !strcmp(actual, root);
    free(actual);
    if (!same)
        return false;
    char marker[sizeof ((struct session *)0)->root + 5];
    snprintf(marker, sizeof marker, "%s/.git", root);
    struct stat st;
    return !lstat(marker, &st) && (S_ISDIR(st.st_mode) || S_ISREG(st.st_mode));
}

static int read_line(const struct output *o, char *dest, size_t size)
{
    if (o->len < 2 || o->len > size || o->data[o->len - 1] != '\n' ||
        memchr(o->data, 0, o->len) || memchr(o->data, '\n', o->len - 1))
        return -1;
    memcpy(dest, o->data, o->len - 1);
    dest[o->len - 1] = 0;
    return 0;
}

bool valid_oid(const char *s)
{
    size_t n = strlen(s);
    return (n == 40 || n == 64) && strspn(s, "0123456789abcdef") == n;
}

bool resolve_commit(struct output *o, const char *id, char dest[65])
{
    return resolve_commit_at(o, ".", id, dest);
}

bool resolve_commit_at(struct output *o, const char *path, const char *id, char dest[65])
{
    char ref[80];
    if (id && !valid_oid(id))
        return false;
    int n = snprintf(ref, sizeof ref, "%s^{commit}", id ? id : "HEAD");
    return n > 0 && (size_t)n < sizeof ref &&
           !GIT(o, "-C", (char *)path, "rev-parse", "--verify", ref) &&
           !read_line(o, dest, 65) && valid_oid(dest) && (!id || !strcmp(dest, id));
}

int scan_changes(struct session *s, struct output *o, const char *path)
{
    s->staged = s->modified = s->untracked = -1;
    int filters = GIT(o, "-C", (char *)path, "config", "--name-only", "--get-regexp",
                      "^filter\\..*\\.(clean|process)$");
    if (filters != 1)
        return filters == 0 ? 1 : -1;
    if (GIT(o, "-C", (char *)path, "status", "--porcelain=v1", "-z", "--no-renames",
            "--untracked-files=all", "--ignore-submodules=all"))
        return -1;
    int staged = 0, modified = 0, untracked = 0;
    for (size_t i = 0; i < o->len;) {
        const char *p = o->data + i;
        size_t n = strlen(p);
        if (n < 4 || i + n >= o->len || p[2] != ' ')
            return -1;
        if (!strncmp(p, "??", 2))
            untracked++;
        else {
            staged += p[0] != ' ';
            modified += p[1] != ' ';
        }
        i += n + 1;
    }
    s->staged = staged;
    s->modified = modified;
    s->untracked = untracked;
    return 0;
}

int snapshot_at(struct session *s, struct output *o, const char *path)
{
    memset(s, 0, sizeof *s);
    char *dir = (char *)path;
    if (GIT(o, "-C", dir, "rev-parse", "--show-toplevel") ||
        read_line(o, s->root, sizeof s->root) || *s->root != '/')
        return -1;
    if (*path == '/' && strcmp(path, s->root))
        return -1;
    int rc = GIT(o, "-C", dir, "symbolic-ref", "--quiet", "HEAD");
    if (rc == 0) {
        if (read_line(o, s->branch, sizeof s->branch) ||
            strncmp(s->branch, "refs/heads/", 11) || !s->branch[11])
            return -1;
        memmove(s->branch, s->branch + 11, strlen(s->branch + 11) + 1);
    } else if (rc != 1)
        return -1;
    rc = GIT(o, "-C", dir, "rev-parse", "--verify", "--quiet", "HEAD^{commit}");
    if (rc == 0) {
        if (read_line(o, s->head, sizeof s->head) ||
            !valid_oid(s->head))
            return -1;
    } else if (rc != 1 || !*s->branch)
        return -1;
    scan_changes(s, o, path);
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

int snapshot_at_fd(struct session *s, struct output *o, int dirfd, const char *root)
{
    memset(s, 0, sizeof *s);
    char observed[sizeof s->root];
    if (GIT_AT(o, dirfd, "rev-parse", "--show-toplevel") ||
        read_line(o, observed, sizeof observed) || strcmp(observed, root))
        return -1;
    strcpy(s->root, root);
    int rc = GIT_AT(o, dirfd, "symbolic-ref", "--quiet", "HEAD");
    if (rc == 0) {
        if (read_line(o, s->branch, sizeof s->branch) ||
            strncmp(s->branch, "refs/heads/", 11) || !s->branch[11])
            return -1;
        memmove(s->branch, s->branch + 11, strlen(s->branch + 11) + 1);
    } else if (rc != 1)
        return -1;
    rc = GIT_AT(o, dirfd, "rev-parse", "--verify", "--quiet", "HEAD^{commit}");
    if (rc == 0) {
        if (read_line(o, s->head, sizeof s->head) || !valid_oid(s->head))
            return -1;
    } else if (rc != 1 || !*s->branch)
        return -1;

    s->staged = s->modified = s->untracked = -1;
    int filters = GIT_AT(o, dirfd, "config", "--name-only", "--get-regexp",
                         "^filter\\..*\\.(clean|process)$");
    if (filters == 1 && !GIT_AT(o, dirfd, "status", "--porcelain=v1", "-z",
                                "--no-renames", "--untracked-files=all",
                                "--ignore-submodules=all")) {
        int staged = 0, modified = 0, untracked = 0;
        bool valid = true;
        for (size_t i = 0; i < o->len;) {
            const char *p = o->data + i;
            size_t n = strlen(p);
            if (n < 4 || i + n >= o->len || p[2] != ' ') {
                valid = false;
                break;
            }
            if (!strncmp(p, "??", 2))
                untracked++;
            else {
                staged += p[0] != ' ';
                modified += p[1] != ' ';
            }
            i += n + 1;
        }
        if (valid) {
            s->staged = staged;
            s->modified = modified;
            s->untracked = untracked;
        }
    }
    s->saved = (long long)time(NULL);
    return s->saved < 0 ? -1 : 0;
}

int snapshot(struct session *s, struct output *o)
{
    return snapshot_at(s, o, ".");
}

int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind)
{
    char *dir = (char *)path;
    if (GIT(o, "-C", dir, "rev-parse", "--is-shallow-repository",
            "--symbolic-full-name", "@{upstream}") ||
        strncmp(o->data, "false\nrefs/remotes/", 19) ||
        GIT(o, "-C", dir, "rev-list", "--left-right", "--count", "HEAD...@{upstream}", "--"))
        return -1;
    return sscanf(o->data, "%u%u", ahead, behind) == 2 ? 0 : -1;
}
