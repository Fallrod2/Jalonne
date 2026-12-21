#define _POSIX_C_SOURCE 200809L
#include "snapshot.h"
#include <stdio.h>
#include <string.h>
#include <time.h>

static int read_line(const struct output *o, char *dest, size_t size)
{
    if (o->len < 2 || o->len > size || o->data[o->len - 1] != '\n' ||
        memchr(o->data, 0, o->len) || memchr(o->data, '\n', o->len - 1))
        return -1;
    memcpy(dest, o->data, o->len - 1);
    dest[o->len - 1] = 0;
    return 0;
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
            (strlen(s->head) != 40 && strlen(s->head) != 64) ||
            strspn(s->head, "abcdef0123456789") != strlen(s->head))
            return -1;
    } else if (rc != 1 || !*s->branch)
        return -1;
    scan_changes(s, o, path);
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
