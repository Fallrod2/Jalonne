#define _XOPEN_SOURCE 700
#include "sweep.h"
#include "alternates.h"
#include "codes.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

const char *sweep_status(int code)
{
    return code == 2 ? "UNKNOWN" : code ? "REVIEW" : "CLEAN";
}

/* A worktree cause is the whole message, the others qualify unknown evidence. */
static const struct sweep_cause
    unavailable = {{CODE_WORKTREE_UNAVAILABLE, "worktree unavailable"},
                   "path unavailable", SWEEP_RESUME},
    unreadable = {{CODE_QUERY_FAILED, "worktree unavailable (Git query failed)"},
                  "Git query failed", "j doctor"},
    no_git = {{CODE_QUERY_FAILED, GIT_REQUIRED}, "Git 2.45+ required", "j doctor"},
    no_start = {{CODE_QUERY_FAILED, GIT_CANNOT_START}, "Git cannot start", "j doctor"},
    commit_unreadable = {{CODE_COMMIT_UNREADABLE, "current commit unreadable"},
                         "commit unreadable", "git fsck"},
    replaced = {{CODE_CHANGED, "worktree changed during inspection"}, "worktree changed", NULL},
    unchecked = {{CODE_QUERY_FAILED, "cannot recheck worktree"}, "recheck failed", NULL},
    moved = {{CODE_CHANGED, "repository changed or unavailable during inspection"},
             "repository changed", NULL},
    head_moved = {{CODE_CHANGED, "HEAD changed during inspection"}, "HEAD changed", NULL},
    no_commit = {{CODE_NO_COMMIT, "no local commit"}, "no local commit", "j departure"},
    detached = {{CODE_DETACHED, "detached HEAD"}, "detached HEAD", "j departure"},
    shallow = {{CODE_SHALLOW, "shallow history"}, "shallow history", "j doctor"},
    no_store = {{CODE_OBJECTS, "alternate store unavailable"}, "store unavailable", "j doctor"},
    no_upstream = {{CODE_NO_UPSTREAM, "no cached remote upstream"},
                   "no cached upstream", "j departure"},
    left_out = {{CODE_NO_UPSTREAM, "upstream left out by the fetch settings"},
                "upstream left out", "j departure"},
    excluded = {{CODE_NO_UPSTREAM, "upstream left out by a negative fetch refspec"},
                "upstream excluded", "j departure"},
    no_refspec = {{CODE_NO_UPSTREAM, "remote without fetch settings"},
                  "no fetch settings", "j departure"},
    outside = {{CODE_NO_UPSTREAM, "fetch settings write nothing below refs/remotes"},
               "no cached copies", "j departure"},
    mirror = {{CODE_NO_UPSTREAM, "fetch settings write nothing below refs/remotes"},
              "no cached copies", "j departure"},
    imported = {{CODE_NO_UPSTREAM, "upstream updated by fast-import"},
                "upstream imported", "j departure"},
    rewritten = {{CODE_NO_UPSTREAM, "upstream may be only a local rewrite"},
                 "upstream rewritten", "j departure"},
    query_failed = {{CODE_QUERY_FAILED, "Git query failed"}, "Git query failed", NULL},
    not_established = {{CODE_OTHER, NULL}, NULL, NULL};

/* What to say, with fetch_gap_hint, about each gap in the fetch settings. */
static const struct {
    const struct sweep_cause *cause;
    const char *note;
} gaps[GAP_COUNT] = {
    [GAP_NONE] = {&no_upstream, NULL},
    [GAP_BRANCH] = {&left_out, "Upstream left out by the fetch settings"},
    [GAP_REMOTE] = {&no_refspec, "Remote without fetch settings"},
    [GAP_EXCLUDED] = {&excluded, "Upstream left out by a negative fetch refspec"},
    [GAP_OUTSIDE] = {&outside, "Fetch settings write nothing below refs/remotes"},
    [GAP_MIRROR] = {&mirror, "Fetch settings of a mirror clone write nothing below refs/remotes"},
    [GAP_IMPORTED] = {&imported, "Upstream updated by fast-import"},
    [GAP_REWRITTEN] = {&rewritten, "Upstream may be only a local rewrite by git filter-branch"},
};

/* NULL when the last Git call finished. Ask before another call hides why it did not.
 * The words are those of git_unfinished and of an unfinished scan. */
static const struct sweep_cause *unfinished_cause(struct output *o)
{
    static struct sweep_cause
        stalled = {{CODE_QUERY_FAILED, NULL}, NULL, NULL},
        killed = {{CODE_QUERY_FAILED, NULL}, NULL, NULL},
        unstarted = {{CODE_QUERY_FAILED, NULL}, NULL, "j doctor"};
    enum git_failure failure = git_last_failure();
    const char *text = git_unfinished(o);
    if (!text)
        return NULL;
    struct sweep_cause *cause = &unstarted;
    struct session scan = {.staged = -1, .scan = -4};
    if (failure == GIT_TIMEOUT) {
        cause = &stalled;
        scan.scan = -2;
    } else if (failure == GIT_KILLED) {
        cause = &killed;
        scan.scan = -3;
    }
    cause->why.text = text;
    cause->brief = scan_cause(&scan)->brief;
    return cause;
}

/* Why the last checks cannot vouch for the repository. */
static const struct sweep_cause *unsure_cause(struct output *o)
{
    const struct sweep_cause *cause = unfinished_cause(o);
    return cause ? cause : &moved;
}

static const struct sweep_cause *gap_cause(enum fetch_gap gap)
{
    return gap == GAP_UNREAD ? &query_failed : gaps[gap].cause;
}

/* The row already names this evidence. */
static const struct cause
    loose = {CODE_SUBMODULE, NULL},
    unborn = {CODE_SUBMODULE_COMMIT, NULL},
    uncompared = {CODE_SUBMODULE_REFS, NULL},
    unresolved = {CODE_SUBMODULE_ADDRESS, NULL};

/* NULL when the changes were counted. */
static const struct cause *changes_cause(const struct session *s)
{
    const struct scan_cause *cause = scan_cause(s);
    return cause ? &cause->why : NULL;
}

/* Only this exit status proves absence. Any other failure proves nothing. */
static bool missing_ref(struct output *o, int dirfd, char *ref)
{
    return GIT_AT(o, dirfd, "show-ref", "--exists", ref) == 2;
}

/* Call only after the cached counts failed. Claim a cause on positive evidence. */
static const struct sweep_cause *upstream_cause(const struct session *s, struct output *o, int dirfd)
{
    if (!*s->branch)
        return &detached;
    char ref[sizeof s->branch + 11];
    snprintf(ref, sizeof ref, "refs/heads/%s", s->branch);
    if (!*s->head) /* Unborn, or a branch whose commit Git cannot read. */
        return missing_ref(o, dirfd, ref) ? &no_commit : &query_failed;
    if (GIT_AT(o, dirfd, "rev-parse", "--is-shallow-repository"))
        return &query_failed;
    if (!strcmp(o->data, "true\n"))
        return &shallow;
    if (GIT_AT(o, dirfd, "for-each-ref", "--format=%(upstream)", ref))
        return &query_failed;
    if (!o->len || o->len > sizeof ref) /* The branch itself disappeared. */
        return &not_established;
    if (o->data[o->len - 1] != '\n')
        return &query_failed;
    bool named = !strncmp(o->data, "refs/remotes/", 13);
    memcpy(ref, o->data, o->len);
    ref[o->len - 1] = 0;
    struct remotes remotes = {0};
    enum fetch_gap gap = named ? upstream_exclusion(&remotes, dirfd, NULL, s->branch, ref) :
                         upstream_gap(&remotes, dirfd, NULL, s->branch);
    remotes_free(&remotes);
    if (!named || gap)
        return gap_cause(gap);
    /* The ref is there, so a query failed instead of finding nothing. */
    return missing_ref(o, dirfd, ref) ? &no_upstream : &query_failed;
}

/* NULL while HEAD still names the observed branch and commit. */
static const struct sweep_cause *revision_cause(const struct session *s, struct output *o, int dirfd)
{
    int rc = GIT_AT(o, dirfd, "symbolic-ref", "--quiet", "HEAD");
    if (rc)
        return rc == 1 ? &head_moved : &query_failed;
    if (o->len != strlen(s->branch) + 12 || strncmp(o->data, "refs/heads/", 11) ||
        strncmp(o->data + 11, s->branch, strlen(s->branch)))
        return &head_moved;
    if (GIT_AT(o, dirfd, "rev-parse", "--verify", "HEAD^{commit}"))
        return &query_failed;
    return o->len != strlen(s->head) + 1 || strncmp(o->data, s->head, strlen(s->head)) ?
        &head_moved : NULL;
}

int sweep_inspect(const struct session *saved, struct observation *obs, struct output *o)
{
    memset(obs, 0, sizeof *obs);
    struct saved_worktree worktree;
    if (saved_worktree_open(&worktree, saved->root) != SAVED_WORKTREE_AVAILABLE) {
        obs->worktree = &unavailable;
        return 2;
    }
    int result = 2;
    struct inspection first = {0}, last = {0};
    const struct sweep_cause *mixed = NULL; /* Why the observation may combine two repositories. */
    int snapshot = inspect_at_fd(&obs->now, o, worktree.fd, saved->root, &first);
    obs->available = !snapshot;
    if (!obs->available) {
        if (snapshot == SNAPSHOT_COMMIT_UNREADABLE)
            obs->worktree = &commit_unreadable;
        else {
            enum git_start start = probe_git(o);
            obs->worktree = start == GIT_UNSUPPORTED ? &no_git :
                            start == GIT_BROKEN ? &no_start : &unreadable;
        }
        goto done;
    }
    const struct session *s = &obs->now;
    obs->changes = changes_cause(s);
    obs->changed = strcmp(s->branch, saved->branch) || strcmp(s->head, saved->head);
    obs->commit = saved_commit_at_fd(o, worktree.fd, saved->head, s->head);
    /* Without every store, equal tips do not show that the history is readable. */
    bool stores = first.known ?
        alternates_available_at(o, worktree.fd, first.cdup, first.objects) :
        alternates_available(o, worktree.fd);
    obs->tracked = stores && *s->head && *s->branch &&
        !inspected_counts(&first, o, worktree.fd, &obs->ahead, &obs->behind);
    if (obs->tracked) {
        enum fetch_gap gap;
        obs->local = upstream_is_local(o, worktree.fd, NULL, saved->root, s->branch, &first,
                                       &obs->several, &gap);
        /* No fetch updates this cached ref, so the counts say nothing. */
        obs->tracked = gap == GAP_NONE;
        obs->upstream = obs->tracked ? NULL : gap_cause(gap);
    } else
        obs->upstream = stores ? upstream_cause(s, o, worktree.fd) : &no_store;
    obs->embedded = inspected_embedded(&first, o, worktree.fd, saved->root, &obs->local_modules);
    obs->refs = *s->head ? submodule_refs(&first, o, worktree.fd, saved->root, s->head, NULL) :
                           SUBMODULE_REFS_FOUND; /* Nothing is recorded yet. */
    obs->letters = s->staged < 0 ? 0 : inspected_letters(&first, worktree.fd, saved->root);
    bool blocked = inspected_operation(&first, &obs->operation, o, worktree.fd) ||
        s->staged < 0 || !obs->tracked || obs->local < 0 || obs->embedded < 0 ||
        obs->local_modules < 0 || obs->refs < 0 || obs->letters < 0;
    /* A match with this same repository does not show that a copy exists. */
    bool review = obs->changed || obs->ahead || obs->behind || obs->local > 1 || s->staged ||
        s->modified || s->untracked || obs->embedded || obs->local_modules || obs->refs ||
        obs->letters || operation_pending(&obs->operation);
    /* A row that can still be clean gets the slower look for commits at the end. */
    obs->submodules = inspected_submodules(&first, o, worktree.fd, saved->root,
                                           blocked || review);
    if (blocked || obs->submodules) /* Git saw no edit in what it never compared. */
        goto done;
    if (review) {
        result = 1;
        goto done;
    }
    /* Count again so an edit saved after the first scan cannot look clean. The
     * checks below follow it to cover this scan as well. */
    struct session again;
    int failed = inspect_at_fd(&again, o, worktree.fd, saved->root, &last);
    if (failed && (mixed = unfinished_cause(o)))
        goto done;
    /* A folder can lose its .git or commit at any time, so look again after this scan. */
    obs->submodules = inspected_submodules(&last, o, worktree.fd, saved->root, true);
    if (failed || again.staged || again.modified || again.untracked ||
        !inspection_same_links(&first, &last)) {
        obs->now.staged = obs->now.modified = obs->now.untracked = -1;
        obs->now.conflicts = failed ? -1 : again.conflicts;
        obs->now.scan = failed ? -1 : again.scan;
        obs->changes = changes_cause(s);
        if (failed && !saved_root_selected(o, worktree.fd, saved->root))
            mixed = unsure_cause(o);
        goto done;
    }
    if ((obs->letters = inspected_letters(&last, worktree.fd, saved->root))) {
        result = obs->letters < 0 ? 2 : 1;
        goto done;
    }
    /* Never report a clean result across a branch or commit transition. The check of
     * the repository comes last, to cover every answer above: if .git was damaged
     * meanwhile, Git gave them from a repository above it. One reply names the
     * repository, branch, commit and upstream. Without it, ask separately. */
    int final = first.known ? inspect_revision(&again, o, worktree.fd, saved->root, &last) : 0;
    /* The separate queries can name a change, but not vouch for the other facts of the
     * first reply, such as the upstream and the shallow state. */
    const struct sweep_cause *unproven = first.known && !final ? unsure_cause(o) : NULL;
    bool selected;
    if (final) {
        selected = final > 0 && inspection_same(&first, &last);
        if (selected && (strcmp(again.branch, s->branch) || strcmp(again.head, s->head)))
            obs->upstream = &head_moved;
        else if (selected) /* Otherwise the counts describe another upstream. */
            selected = inspection_same_upstream(&first, &last);
    } else {
        if (!obs->submodules) {
            obs->upstream = revision_cause(s, o, worktree.fd);
            if (obs->upstream == &query_failed && (mixed = unfinished_cause(o)))
                goto done;
        }
        selected = saved_root_selected(o, worktree.fd, saved->root);
    }
    if (!selected)
        mixed = unsure_cause(o);
    else if (obs->submodules) /* Damaged since the first look. */
        goto done;
    else if (obs->upstream)
        obs->tracked = false;
    else if (unproven)
        mixed = unproven;
    else
        result = 0;
done:
    inspection_close(&first);
    inspection_close(&last);
    enum saved_worktree_state after = saved_worktree_unchanged(&worktree, saved->root);
    if (after != SAVED_WORKTREE_AVAILABLE)
        mixed = after == SAVED_WORKTREE_UNAVAILABLE ? &replaced : &unchecked;
    if (mixed) { /* Keep only the cause. */
        memset(obs, 0, sizeof *obs);
        obs->worktree = mixed;
        result = 2;
    }
    saved_worktree_close(&worktree);
    return result;
}

bool sweep_store_unavailable(const struct observation *obs)
{
    return obs->upstream == &no_store;
}

static const char *reason(const struct observation *obs)
{
    const struct cause *upstream = obs->upstream ? &obs->upstream->why : NULL;
    const struct cause *first = obs->worktree ? &obs->worktree->why :
                                sweep_store_unavailable(obs) ? upstream :
                                obs->changes ? obs->changes :
                                obs->submodules == SUBMODULE_NO_COMMIT ? &unborn :
                                obs->submodules > 0 ? &loose : upstream;
    if (!first && obs->embedded >= 0 && obs->local_modules < 0)
        first = &unresolved;
    if (!first && obs->embedded >= 0 && obs->refs < 0)
        first = obs->refs == SUBMODULE_REFS_UNKNOWN ? &query_failed.why : &uncompared;
    if (!first && (!obs->operation.kind || obs->local < 0 || obs->embedded < 0 ||
                   obs->submodules < 0 || obs->letters < 0))
        first = &query_failed.why;
    return first ? first->code : CODE_OTHER;
}

size_t sweep_alerts(const struct observation *obs, struct sweep_alert found[SWEEP_ALERTS])
{
    static const struct sweep_alert
        renamed = {"file or folder renamed by letter case only", "",
                   "letter case renamed", "renamed", false},
        unnamed = {"letter case of tracked names unknown", "",
                   "letter case unknown", "names", false},
        unfetched = {"embedded repositories unknown (.gitmodules not fetched)", "",
                     "modules not fetched", "submodule", false},
        no_index = {"embedded repositories unknown", "", "index unavailable", "embedded", false},
        embedded = {"embedded repository without its files", "",
                    "embedded Git repo", "embedded", false},
        address = {"submodule address unknown", "", "unknown module url", "submodule", false},
        local = {"submodule url only works here", "", "local submodule", "submodule", false},
        folders = {"submodule folders unknown", "", "submodule unchecked", "submodule", false},
        no_tip = {NO_SUBMODULE_COMMIT, "", "submodule no commit", "submodule", false},
        unusable = {LOOSE_SUBMODULE_FILES, "", "submodule unusable", "submodule", false},
        uncached = {"submodule commit on no cached remote branch", "",
                    "submodule not cached", "submodule", false},
        elsewhere = {"submodule commit not in its checkout", "",
                     "submodule not here", "submodule", false},
        cut = {"submodule history may be incomplete", "", "submodule shallow", "submodule", false},
        no_remote = {"submodule without a cached remote branch", "",
                     "submodule no remote", "submodule", false},
        failed = {"submodule commits not compared", "", "submodule unknown", "submodule", false},
        state = {"operation unknown", "", "operation unknown", "operation", true},
        autostash = {"autostash pending", "", "autostash pending", "autostash", true};
    size_t n = 0;
    if (obs->letters)
        found[n++] = obs->letters < 0 ? unnamed : renamed;
    if (obs->embedded)
        found[n++] = obs->embedded == MODULES_NOT_FETCHED ? unfetched :
                     obs->embedded < 0 ? no_index : embedded;
    if (obs->local_modules && obs->embedded >= 0)
        found[n++] = obs->local_modules < 0 ? address : local;
    if (obs->submodules)
        found[n++] = obs->submodules < 0 ? folders :
                     obs->submodules == SUBMODULE_NO_COMMIT ? no_tip : unusable;
    else if (obs->refs)
        found[n++] = obs->refs == SUBMODULE_REFS_UNCACHED ? uncached :
                     obs->refs == SUBMODULE_REFS_ELSEWHERE ? elsewhere :
                     obs->refs == SUBMODULE_REFS_SHALLOW ? cut :
                     obs->refs == SUBMODULE_REFS_ABSENT ? no_remote : failed;
    const char *kind = obs->operation.kind;
    if (!kind)
        found[n++] = state;
    else if (strcmp(kind, "none"))
        found[n++] = (struct sweep_alert){"unfinished ", kind, kind, kind, true};
    if (obs->operation.autostash)
        found[n++] = autostash;
    return n;
}

static void unknown(const char *evidence, const char *conflicts, const struct cause *cause)
{
    printf("   %s%s", conflicts, evidence);
    if (cause && cause->text)
        printf(" (%s)", cause->text);
}

static void row(const struct history *h, const struct observation *obs,
                size_t number, int code, bool json)
{
    const struct session *s = &h->items[number - 1];
    const char *status = sweep_status(code);
    if (json) {
        printf("%s{\"number\":%zu,\"status\":\"%s\",\"saved\":",
               number == 1 ? "" : ",", number, status);
        session_json(s, false);
        fputs(",\"current\":", stdout);
        if (obs->available)
            current_json(&obs->now);
        else
            fputs("null", stdout);
        printf(",\"changed\":%s", !obs->available ? "null" : obs->changed ? "true" : "false");
        saved_commit_json(obs->commit);
        fputs(",\"cached_upstream\":", stdout);
        if (obs->tracked)
            printf("{\"ahead\":%u,\"behind\":%u}", obs->ahead, obs->behind);
        else
            fputs("null", stdout);
        printf(",\"upstream_local_path\":%s", !obs->tracked || obs->local < 0 ? "null" :
               obs->local ? "true" : "false");
        printf(",\"upstream_same_repository\":%s", !obs->tracked || obs->local < 0 ? "null" :
               obs->local > 1 ? "true" : "false");
        printf(",\"upstream_several_push_addresses\":%s", !obs->tracked || obs->several < 0 ?
               "null" : obs->several ? "true" : "false");
        operation_json(&obs->operation);
        printf(",\"embedded_repos\":%s", !obs->available || obs->embedded < 0 ? "null" :
               obs->embedded ? "true" : "false");
        printf(",\"local_submodules\":%s", !obs->available || obs->local_modules < 0 ? "null" :
               obs->local_modules ? "true" : "false");
        printf(",\"submodule_uncached\":%s", !obs->available || obs->refs < 0 ||
               obs->refs == SUBMODULE_REFS_ELSEWHERE ? "null" :
               obs->refs == SUBMODULE_REFS_UNCACHED ? "true" : "false");
        if (obs->letters) /* Absent otherwise, as on every volume that tells case apart. */
            printf(",\"letter_case_renamed\":%s", obs->letters < 0 ? "null" : "true");
        submodules_json(obs->available ? obs->submodules : SUBMODULES_UNKNOWN);
        if (code == 2)
            printf(",\"reason\":\"%s\"}", reason(obs));
        else
            fputs(",\"reason\":null}", stdout);
        return;
    }
    printf("%-8s  j resume %-2zu   ", status, number);
    write_string(session_name(h, number - 1), false);
    if (!obs->available) {
        printf("   %s\n", obs->worktree->why.text);
        return;
    }
    if (obs->changed)
        fputs("   revision changed", stdout);
    if (obs->commit > SAVED_COMMIT_CONTAINED)
        fputs(obs->commit == SAVED_COMMIT_UNREFERENCED ? "   saved commit in no branch or tag" :
              obs->commit == SAVED_COMMIT_MISSING ? "   saved commit not in this checkout" :
              "   saved commit unknown", stdout);
    char conflicts[32];
    conflict_label(&obs->now, ", ", conflicts);
    if (obs->now.staged < 0)
        unknown("changes unknown", conflicts, obs->changes);
    else if (obs->now.staged || obs->now.modified || obs->now.untracked)
        printf("   %s%d staged, %d modified, %d new", conflicts, obs->now.staged,
               obs->now.modified, obs->now.untracked);
    struct sweep_alert alerts[SWEEP_ALERTS];
    size_t count = sweep_alerts(obs, alerts), i = 0;
    for (; i < count && !alerts[i].operation; i++)
        printf("   %s%s", alerts[i].text, alerts[i].kind);
    if (obs->tracked)
        printf("   %u ahead, %u behind%s%s", obs->ahead, obs->behind,
               obs->local < 0 ? "   upstream address unknown" :
               obs->local > 1 ? "   upstream is this same repository" :
               obs->local ? "   upstream is a local path" : "",
               obs->several > 0 ? "   upstream has several push addresses" : "");
    else
        unknown("upstream unknown", "", obs->upstream ? &obs->upstream->why : NULL);
    for (; i < count; i++)
        printf("   %s%s", alerts[i].text, alerts[i].kind);
    putchar('\n');
}

int sweep(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("j sweep [--json]   Inspect up to 32 trusted, explicitly paused worktrees.\n"
             "Offline, current branches only. No live verification, transfer or saved notes.\n"
             "Local tags are not inspected. Use j departure inside a project.\n"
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
    const char *error = !h || !o ? CODE_OTHER :
                        history_load(h) ? state_failure_code() :
                        saved_git_allowed() ? NULL : CODE_GIT_OVERRIDE;
    const char *cause = error ? state_failure() : NULL;
    if (error) {
        if (json)
            printf("{\"schema\":1,\"offline\":true,\"projects\":null,\"exit_code\":2,"
                   "\"error_code\":\"%s\"}\n", error);
        if (!h || !o)
            fputs("Cannot inspect sessions. Out of memory.\n", stderr);
        else if (strcmp(error, CODE_GIT_OVERRIDE))
            fprintf(stderr, "Cannot inspect sessions. %s\n",
                    cause ? cause : "Check state permissions and format.");
        else
            fprintf(stderr, "Cannot inspect sessions. Unset %s to run j sweep "
                            "without Git overrides.\n", saved_git_override());
        free(h);
        free(o);
        return 2;
    }
    if (json)
        fputs("{\"schema\":1,\"offline\":true,\"projects\":[", stdout);
    else
        puts("JALONNE   /   PAUSED PROJECTS   /   cached upstreams may be stale");
    int result = 0;
    bool absent = false, unfetched = false, changed = false, comparable = false;
    bool gap[GAP_COUNT] = {false};
    bool commits[SAVED_COMMIT_UNKNOWN + 1] = {false};
    for (size_t i = 0; i < h->count; i++) {
        struct observation obs = {0};
        int code = sweep_inspect(&h->items[i], &obs, o);
        row(h, &obs, i + 1, code, json);
        absent |= obs.worktree == &unavailable;
        unfetched |= obs.embedded == MODULES_NOT_FETCHED;
        for (size_t j = GAP_NONE + 1; j < GAP_COUNT; j++)
            gap[j] |= obs.upstream == gaps[j].cause;
        changed |= obs.available && obs.changed;
        /* A comparison needs two different commits. */
        comparable |= obs.available && *h->items[i].head && *obs.now.head &&
                      strcmp(h->items[i].head, obs.now.head) &&
                      obs.commit != SAVED_COMMIT_MISSING;
        commits[obs.commit] = true;
        if (code > result)
            result = code;
    }
    if (json)
        printf("],\"state_exists\":%s,\"exit_code\":%d}\n",
               h->state_exists ? "true" : "false", result);
    else if (!h->count)
        puts("Nothing to inspect. Use j pause in each project you want to review.");
    else {
        /* A dropped project is not recorded, so only say that there can be one. */
        if (h->count == SESSION_LIMIT)
            printf("Limit of %d projects reached: older ones may have been dropped and are not "
                   "checked. Run j departure in their folder.\n", SESSION_LIMIT);
        if (comparable)
            puts("Revision changed: j resume N --changes lists committed paths (N is the row number).");
        if (commits[SAVED_COMMIT_UNREFERENCED])
            puts("Saved commit in no branch or tag: an amend or a rebase also causes this.\n"
                 "Review it with j resume N before you record a new pause.");
        if (commits[SAVED_COMMIT_UNKNOWN])
            puts("Saved commit unknown: Git could not tell whether a branch or tag still contains it.");
        if (commits[SAVED_COMMIT_MISSING])
            puts("Saved commit not in this checkout: check unfetched branches, the old checkout\n"
                 "or a backup before you record a new pause.");
        if (changed)
            puts("j pause --keep-note from that checkout keeps the note but replaces the saved branch\n"
                 "and commit. Return to the saved branch first if the note belongs there.");
        if (unfetched)
            puts(".gitmodules not fetched: run git show HEAD:.gitmodules in that partial clone, then\n"
                 "sweep again.");
        for (int j = GAP_NONE + 1; j < GAP_COUNT; j++)
            if (gap[j])
                printf("%s, in that project:\n%s.\n", gaps[j].note, fetch_gap_hint(j));
        if (absent)
            puts("Worktree unavailable: j resume N says what is at the saved path and what to do next.");
        puts("Cached upstream only. Push destination may differ.\n"
             "Run j departure inside a project for other branches, stashes and worktrees.\n"
             "Local tags are not inspected, even when CLEAN. j departure checks them.");
    }
    free(o);
    free(h);
    return result;
}
