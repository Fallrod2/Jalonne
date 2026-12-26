#ifndef JARVIS_WORKSPACE_H
#define JARVIS_WORKSPACE_H

#include "snapshot.h"
#include "store.h"
#include <stdbool.h>
#include <stdio.h>

int workspace(int argc, char **argv);
void write_string(const char *text, bool json);
void write_text(FILE *out, const char *text, bool json);
/* Plain text with each saved line indented under a nine-column label. */
void write_note(FILE *out, const char *note);
/* Whether a terminal and a shell would show the path exactly as stored. False for
 * invalid UTF-8, characters that are not printable and bidirectional controls. */
bool printable_path(const char *path);
void session_json(const struct session *s, bool note);
/* A session observed now, without its note. Adds the unsaved conflict count. */
void current_json(const struct session *s);
/* The operation member, after a comma. Null without complete evidence. */
void operation_json(const struct operation *op);
/* Two members about the submodule folders, null when folders does not tell. */
void submodules_json(int folders);
/* "1 conflict" followed by gap, or empty when none are known. */
void conflict_label(const struct session *s, const char *gap, char text[32]);
void recent_json(const struct history *h);
void local_date(long long saved, char date[32]);
const char *project_name(const struct session *s);
/* Strict RFC 3629 check, independent of the locale. */
bool valid_utf8(const char *text);
/* Print the exact bytes of text as a quoted lowercase hexadecimal JSON string. */
void write_hex(const char *text);
/* A validated stream of status NUL path NUL records. The caller owns data
 * on success. A static diagnostic means no allocation is retained. */
struct changed_paths {
    char from[65], to[65];
    char *data;
    size_t count;
    const char *code; /* From codes.h, set with every diagnostic. */
};
const char *load_changes(const struct session *s, struct changed_paths *paths);
/* NULL after printing a complete comparison, otherwise a static diagnostic and
 * its code from codes.h. */
const char *show_changes(const struct session *s, bool json, const char **code);
/* Where the commit saved at pause is now. Zero when it does not apply: no commit was
 * saved, or the worktree could not be compared. */
enum saved_commit {
    SAVED_COMMIT_NONE,
    SAVED_COMMIT_CONTAINED,    /* In the current commit, a branch or a tag. */
    SAVED_COMMIT_UNREFERENCED, /* Readable, but in none of them. */
    SAVED_COMMIT_MISSING,      /* Not in this object store, nor promised by a server. */
    SAVED_COMMIT_UNKNOWN       /* A query failed, or cut history hides the answer. */
};
/* head is the current commit, empty when unborn. Equal commits need no Git call, a
 * contained one normally a single call, others at most nine. Uses local objects and
 * refs only. */
enum saved_commit saved_commit_at_fd(struct output *o, int dirfd, const char *saved,
                                     const char *head);
/* Whether a local branch, cached remote branch or tag contains a commit:
 * 1 if so, 0 if none does, -1 if Git cannot tell. The current HEAD is not a name. Its
 * commit counts too when given as tip, which can be NULL or empty. */
int commit_named_at_fd(struct output *o, int dirfd, const char *id, const char *tip);
/* The saved_commit member, after a comma. */
void saved_commit_json(enum saved_commit commit);
/* What was found and what to do, one sentence each. False if nothing to add. */
bool saved_commit_text(enum saved_commit commit, const char **fact, const char **advice);
/* What the branches and tags of the saved worktree show. False proves nothing. */
struct saved_names {
    bool branch_gone; /* No local or cached remote branch has the saved name. */
    bool commit_named; /* One contains the commit of a detached pause. */
};
/* Inspect the saved root now. The caller first checks saved_git_allowed().
 * now->root is empty unless Git reports the saved root and it stayed in place.
 * A null op stops at the branch and commit. Otherwise op->kind is NULL unless
 * the worktree is available and its operation state is readable. A null commit
 * skips that question. names, if not null, needs a commit pointer. */
enum saved_worktree_state session_now(const struct session *s, struct session *now,
                                     struct output *o, struct operation *op,
                                     enum saved_commit *commit, struct saved_names *names);
/* Write cause and next step when a saved path is unavailable. When wrap is true,
 * omit manual line breaks so the caller can wrap to the terminal width. */
void write_path_advice(FILE *out, const struct session *s, enum saved_worktree_state state,
                       bool suggest_doctor, bool wrap);
/* number is the one-based session position named in suggested commands. */
int show_session(const struct session *s, size_t number, bool json, bool path_only);

#endif
