#include "workspace.h"
#include "report.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* A moved checkout must not silently resolve to a parent repository. */
static bool current_head(struct output *o, const char *root, char head[65])
{
    size_t n = strlen(root);
    return !GIT(o, "-C", (char *)root, "rev-parse", "--show-toplevel") &&
           o->len == n + 1 && o->data[n] == '\n' && !memcmp(o->data, root, n) &&
           resolve_commit_at(o, root, NULL, head);
}

/* With rename detection off, each record is one status byte, NUL, path, NUL.
 * Validate the entire reply before emitting even the first path. */
static bool complete(const struct output *o, int rc)
{
    if (!o->len)
        return rc == 0;
    if (rc != 1)
        return false;
    for (size_t pos = 0; pos < o->len;) {
        const char *p = o->data + pos;
        if (o->len - pos < 4 || !*p || !strchr("ADMT", *p) || p[1] || !p[2])
            return false;
        const char *end = memchr(p + 2, 0, o->len - pos - 2);
        if (!end)
            return false;
        pos = (size_t)(end - o->data) + 1;
    }
    return true;
}

static void display(const char *from, const char *to, const char *data, size_t len, bool json)
{
    if (json)
        printf("{\"schema\":1,\"scope\":\"committed_paths\",\"from\":\"%s\","
               "\"to\":\"%s\",\"changes\":[", from, to);
    else
        printf("COMMITTED PATHS   /   pause %.10s -> HEAD %.10s\n", from, to);
    size_t count = 0;
    for (size_t pos = 0; pos < len;) {
        const char *path = data + pos + 2;
        if (json)
            printf("%s{\"status\":\"%c\",\"path\":", count ? "," : "", data[pos]);
        else
            printf("  %c  ", data[pos]);
        report_bytes(path, json);
        putchar(json ? '}' : '\n');
        count++;
        pos += strlen(path) + 3;
    }
    if (json)
        puts("]}");
    else {
        printf("%zu changed path%s. Staged and working changes excluded.\n",
               count, count == 1 ? "" : "s");
        if (count)
            puts("A added   D deleted   M modified   T type changed");
    }
}

static const char *compare(struct output *o, const struct session *s, bool json)
{
    char from[65], to[65], after[65];
    if (!*s->head)
        return "No commit was saved at pause.";
    if (!current_head(o, s->root, to))
        return "Saved worktree or current commit unavailable.";
    if (!resolve_commit_at(o, s->root, s->head, from))
        return "Saved commit unavailable locally.";

    int rc = GIT(o, "-C", (char *)s->root, "diff-tree", "-r", "--name-status", "-z",
                 "--no-renames", "--no-ext-diff", "--no-textconv", "--no-relative",
                 "--ignore-submodules=none", "--no-color", "--no-commit-id", "--exit-code",
                 from, to, "--");
    if (rc < 0 || !complete(o, rc))
        return "Cannot obtain a complete local comparison.";
    size_t len = o->len;
    char *data = malloc(len ? len : 1);
    if (!data)
        return "Out of memory.";
    memcpy(data, o->data, len);
    bool stable = current_head(o, s->root, after) && !strcmp(to, after);
    if (stable)
        display(from, to, data, len, json);
    free(data);
    return stable ? NULL : "Worktree or HEAD changed during comparison. Retry j resume --changes.";
}

const char *show_changes(const struct session *s, bool json)
{
    /* -C changes directory but inherited repository overrides can still
     * select a different object store or HEAD, even with a matching root. */
    if (getenv("GIT_DIR") || getenv("GIT_WORK_TREE") || getenv("GIT_COMMON_DIR") ||
        getenv("GIT_OBJECT_DIRECTORY") || getenv("GIT_ALTERNATE_OBJECT_DIRECTORIES"))
        return "Run j resume --changes outside a Git hook without repository overrides.";
    struct output *o = malloc(sizeof *o);
    if (!o)
        return "Out of memory.";
    const char *error = compare(o, s, json);
    free(o);
    return error;
}
