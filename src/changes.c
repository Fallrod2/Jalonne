#include "workspace.h"
#include "alternates.h"
#include "codes.h"
#include "report.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#include <wctype.h>

/* A moved checkout must not silently resolve to a parent repository. */
static bool current_head(struct output *o, int dirfd, const char *root, char head[65])
{
    return saved_root_selected(o, dirfd, root) &&
           resolve_commit_at_fd(o, dirfd, NULL, head);
}

/* True only when HEAD names a branch with no ref yet. */
static bool unborn_head(struct output *o, int dirfd)
{
    char ref[4096];
    if (GIT_AT(o, dirfd, "symbolic-ref", "--quiet", "HEAD") || o->warned)
        return false;
    if (o->len < 2 || o->len > sizeof ref || o->data[o->len - 1] != '\n' ||
        memchr(o->data, '\n', o->len - 1) || memchr(o->data, 0, o->len))
        return false;
    memcpy(ref, o->data, o->len - 1);
    ref[o->len - 1] = '\0';
    return GIT_AT(o, dirfd, "show-ref", "--exists", ref) == 2;
}

/* Look for one ID in a list of them. */
struct commit_search {
    const char *id;
    size_t size, at;
    bool differs, found;
};

static int search_commit(void *context, const char *data, size_t len)
{
    struct commit_search *s = context;
    for (size_t i = 0; i < len; i++) {
        if (data[i] == '\n') {
            if (s->at != s->size)
                return -1;
            s->found = s->found || !s->differs;
            s->at = 0;
            s->differs = false;
        } else if (s->at == s->size)
            return -1;
        else
            s->differs |= data[i] != s->id[s->at++];
    }
    return 0;
}

int commit_named_at_fd(struct output *o, int dirfd, const char *id, const char *tip)
{
    /* A walk by commit date can miss a path when clocks were wrong. This one cannot:
     * no commit between a ref and this one is an ancestor of its parents, so Git
     * excludes none of them. One walk serves all refs, unlike for-each-ref --contains. */
    char parents[65 + 2];
    int n = snprintf(parents, sizeof parents, "%s^@", id);
    if (n < 0 || (size_t)n >= sizeof parents)
        return -1;
    struct commit_search search = {.id = id, .size = strlen(id)};
    if (git_stream(o, dirfd, (char *const[]){"rev-list", "--branches", "--remotes", "--tags",
                                             tip && *tip ? (char *)tip : "--tags",
                                             "--not", parents, "--", NULL},
                   search_commit, &search) || o->warned || search.at)
        return -1;
    if (search.found)
        return 1;
    /* Git lists the other refs when it cannot read a folder of them. */
    return refs_readable(o, dirfd) ? 0 : -1;
}

/* Whether a server may still send this absent commit. True as well if Git cannot tell. */
static bool commit_promised(struct output *o, int dirfd, const char *id)
{
    int rc = GIT_AT(o, dirfd, "config", "--name-only", "--get-regexp",
                    "^(remote\\..*\\.promisor|extensions\\.partialclone)$");
    if (rc == 1 && !o->warned) /* Not a partial clone. */
        return false;
    if (rc)
        return true;
    /* Only fsck tells the two apart by its status: 0 when a promisor remote sent an
     * object that refers to this one, else its bits for a missing object, 1 in older
     * versions of Git and 2 in newer ones. It then prints an error, so o->warned means
     * nothing here. */
    rc = GIT_AT(o, dirfd, "-c", "core.commitGraph=false", "-c", "core.multiPackIndex=false",
                "fsck", "--connectivity-only", "--no-dangling", "--no-progress", (char *)id);
    return rc < 1 || rc > 3;
}

/* For a commit that Git could not read. Only status 1 proves absence, and only with
 * every store open. */
static enum saved_commit unread_commit(struct output *o, int dirfd, const char *id)
{
    return GIT_AT(o, dirfd, "cat-file", "-e", (char *)id) == 1 && !o->warned &&
           alternates_available(o, dirfd) && !commit_promised(o, dirfd, id) ?
           SAVED_COMMIT_MISSING : SAVED_COMMIT_UNKNOWN;
}

enum saved_commit saved_commit_at_fd(struct output *o, int dirfd, const char *saved,
                                     const char *head)
{
    if (!*saved)
        return SAVED_COMMIT_NONE;
    if (!strcmp(saved, head))
        return SAVED_COMMIT_CONTAINED;
    char id[65], tip[65];
    if (!valid_oid(saved) || (*head && !valid_oid(head)))
        return SAVED_COMMIT_UNKNOWN;
    strcpy(id, saved);
    strcpy(tip, head);
    /* An empty reply proves that something listed after --not contains the commit. */
    int rc = *tip ? GIT_AT(o, dirfd, "rev-list", "--max-count=1", id, "--not", tip,
                           "--branches", "--remotes", "--tags", "--") :
                    GIT_AT(o, dirfd, "rev-list", "--max-count=1", id, "--not",
                           "--branches", "--remotes", "--tags", "--");
    if (rc < 0 || o->warned)
        return SAVED_COMMIT_UNKNOWN;
    if (rc)
        return unread_commit(o, dirfd, id);
    if (!o->len)
        return SAVED_COMMIT_CONTAINED;
    size_t n = strlen(id);
    if (o->len != n + 1 || memcmp(o->data, id, n) || o->data[n] != '\n' ||
        GIT_AT(o, dirfd, "rev-parse", "--is-shallow-repository") || strcmp(o->data, "false\n"))
        return SAVED_COMMIT_UNKNOWN;
    int named = commit_named_at_fd(o, dirfd, id, tip);
    if (named)
        return named < 0 ? SAVED_COMMIT_UNKNOWN : SAVED_COMMIT_CONTAINED;
    /* The commit-graph can still list a pruned commit, so read the object itself. */
    rc = GIT_AT(o, dirfd, "cat-file", "commit", id);
    if (rc < 0 || (!rc && o->warned))
        return SAVED_COMMIT_UNKNOWN;
    return rc ? unread_commit(o, dirfd, id) : SAVED_COMMIT_UNREFERENCED;
}

void saved_commit_json(enum saved_commit commit)
{
    static const char *const names[] = {
        "null", "\"contained\"", "\"unreferenced\"", "\"missing\"", "\"unknown\""
    };
    printf(",\"saved_commit\":%s", names[commit]);
}

#define COMMIT_MISSING "The saved commit is not available in this checkout."
#define COMMIT_MISSING_ADVICE \
    "Check unfetched branches, old checkouts and backups before a new pause."

bool saved_commit_text(enum saved_commit commit, const char **fact, const char **advice)
{
    switch (commit) {
    case SAVED_COMMIT_UNREFERENCED:
        *fact = "No branch or tag in this checkout contains the saved commit.";
        *advice = "An amend, a rebase or a squash merge followed by deleting the branch also causes this. Review it before you record a new pause.";
        return true;
    case SAVED_COMMIT_MISSING:
        *fact = COMMIT_MISSING;
        *advice = COMMIT_MISSING_ADVICE;
        return true;
    case SAVED_COMMIT_UNKNOWN:
        *fact = "Cannot tell whether a branch or tag still contains the saved commit.";
        *advice = "Check it before you record a new pause.";
        return true;
    default:
        return false;
    }
}

/* With rename detection off, each record is one status byte, NUL, path, NUL.
 * Validate the entire reply before emitting even the first path. */
static bool complete(const struct output *o, int rc, size_t *count)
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
        (*count)++;
        pos = (size_t)(end - o->data) + 1;
    }
    return true;
}

/* Keep printable text readable. Escape every other byte, and the characters
 * that would make an escape ambiguous, so that each path stays on one line. */
static void write_path(const char *path)
{
    mbstate_t state = {0};
    for (const char *p = path; *p;) {
        wchar_t wc;
        size_t n = mbrtowc(&wc, p, MB_CUR_MAX, &state);
        bool valid = n != (size_t)-1 && n != (size_t)-2;
        if (!valid) {
            memset(&state, 0, sizeof state);
            n = 1;
        }
        if (valid && iswprint(wc) && wc != 0x061c && wc != 0x200e && wc != 0x200f &&
            !(wc >= 0x202a && wc <= 0x202e) && !(wc >= 0x2066 && wc <= 0x2069)) {
            if (*p == '\\' || *p == '"')
                putchar('\\');
            fwrite(p, 1, n, stdout);
        } else {
            for (size_t i = 0; i < n; i++)
                printf("\\x%02x", (unsigned)(unsigned char)p[i]);
        }
        p += n;
    }
}

static void display(const struct changed_paths *paths, const char *project, bool json)
{
    const char *from = paths->from, *to = paths->to, *data = paths->data;
    if (json)
        printf("{\"schema\":1,\"scope\":\"committed_paths\",\"from\":\"%s\","
               "\"to\":\"%s\",\"changes\":[", from, to);
    else {
        fputs("COMMITTED PATHS   /   ", stdout);
        write_string(project, false);
        printf("   /   pause %.10s -> HEAD %.10s\n", from, to);
    }
    size_t count = paths->count;
    for (size_t i = 0; i < count; i++) {
        const char *path = data + 2;
        if (json)
            printf("%s{\"status\":\"%c\",\"path\":", i ? "," : "", *data);
        else
            printf("  %c  ", *data);
        if (json)
            report_bytes(path, true);
        else
            write_path(path);
        putchar(json ? '}' : '\n');
        data += strlen(path) + 3;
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

static const char *fail(struct changed_paths *paths, const char *code, const char *message)
{
    paths->code = code;
    return message;
}

/* The same, unless Git did not finish. Ask before another Git call. */
static const char *fail_git(struct changed_paths *paths, struct output *o, const char *code,
                            const char *message)
{
    static char text[80];
    const char *cause = git_unfinished(o);
    if (!cause)
        return fail(paths, code, message);
    snprintf(text, sizeof text, "%s.", cause);
    return fail(paths, CODE_QUERY_FAILED, text);
}

static const char *compare(struct output *o, const struct session *s,
                           const struct saved_worktree *worktree,
                           struct changed_paths *paths)
{
    char *from = paths->from, *to = paths->to, after[65];
    if (!*s->head)
        return fail(paths, CODE_NO_COMMIT, "No commit was saved at pause.");
    bool selected = saved_root_selected(o, worktree->fd, s->root);
    if (!selected || !resolve_commit_at_fd(o, worktree->fd, NULL, to)) {
        const char *cause = fail_git(paths, o, CODE_WORKTREE_UNAVAILABLE, NULL);
        if (!cause)
            cause = git_start_problem(o);
        if (!cause && selected) {
            if (unborn_head(o, worktree->fd))
                return fail(paths, CODE_NO_COMMIT, "The current branch has no commit yet.");
            cause = fail_git(paths, o, CODE_WORKTREE_UNAVAILABLE, NULL);
            if (!cause)
                cause = git_start_problem(o);
        }
        return cause ? cause : "Saved worktree or current commit unavailable.";
    }
    if (!resolve_commit_at_fd(o, worktree->fd, s->head, from)) {
        /* Name an unfinished Git before another call hides it. */
        const char *cause = fail_git(paths, o, CODE_QUERY_FAILED, NULL);
        return cause ? cause :
               saved_commit_at_fd(o, worktree->fd, s->head, to) == SAVED_COMMIT_MISSING ?
               fail(paths, CODE_SAVED_COMMIT_MISSING, COMMIT_MISSING " " COMMIT_MISSING_ADVICE) :
               fail(paths, CODE_QUERY_FAILED, "Cannot read the saved commit.");
    }

    int rc = GIT_AT(o, worktree->fd, KEEP_SPARSE_INDEX, "diff-tree", "-r", "--name-status", "-z",
                    "--no-renames", "--no-ext-diff", "--no-textconv", "--no-relative",
                    "--ignore-submodules=none", "--no-color", "--no-commit-id", "--exit-code",
                    from, to, "--");
    if (rc < 0 || !complete(o, rc, &paths->count)) {
        if (git_last_failure() == GIT_OUTPUT_LIMIT) {
            static char limit[160];
            snprintf(limit, sizeof limit,
                     "The list of changed paths exceeds the 1 MiB limit. In that project, "
                     "run git diff --dirstat=files %.8s %.8s", from, to);
            return fail_git(paths, o, CODE_QUERY_FAILED, limit);
        }
        return fail_git(paths, o, CODE_QUERY_FAILED, "Cannot obtain a complete local comparison.");
    }
    size_t len = o->len;
    char *data = malloc(len ? len : 1);
    if (!data)
        return fail(paths, CODE_OTHER, "Out of memory.");
    memcpy(data, o->data, len);
    bool known = current_head(o, worktree->fd, s->root, after);
    if (!known || strcmp(to, after)) {
        free(data);
        return fail_git(paths, o, known ? CODE_CHANGED : CODE_QUERY_FAILED,
                        "Worktree or HEAD changed during comparison. Retry the same selection.");
    }
    paths->data = data;
    return NULL;
}

const char *load_changes(const struct session *s, struct changed_paths *paths)
{
    *paths = (struct changed_paths){0};
    if (!saved_git_allowed()) {
        static char message[96];
        snprintf(message, sizeof message, "Unset %s to compare without Git overrides.",
                 saved_git_override());
        return fail(paths, CODE_GIT_OVERRIDE, message);
    }
    struct output *o = malloc(sizeof *o);
    if (!o)
        return fail(paths, CODE_OTHER, "Out of memory.");
    struct saved_worktree worktree;
    if (saved_worktree_open(&worktree, s->root) != SAVED_WORKTREE_AVAILABLE) {
        free(o);
        return fail(paths, CODE_WORKTREE_UNAVAILABLE,
                    "Saved worktree or current commit unavailable.");
    }
    const char *error = compare(o, s, &worktree, paths);
    enum saved_worktree_state after = saved_worktree_unchanged(&worktree, s->root);
    if (after != SAVED_WORKTREE_AVAILABLE) {
        free(paths->data);
        *paths = (struct changed_paths){0};
        error = fail(paths, after == SAVED_WORKTREE_UNAVAILABLE ? CODE_CHANGED : CODE_QUERY_FAILED,
                     "Worktree changed during comparison. Retry the same selection.");
    }
    saved_worktree_close(&worktree);
    free(o);
    return error;
}

const char *show_changes(const struct session *s, bool json, const char **code)
{
    struct changed_paths paths;
    const char *error = load_changes(s, &paths);
    if (!error) {
        display(&paths, project_name(s), json);
        free(paths.data);
    }
    *code = paths.code;
    return error;
}
