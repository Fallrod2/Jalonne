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
/* Inspect the saved root now. The caller first checks saved_git_allowed().
 * now->root is empty unless Git reports the saved root and it stayed in place.
 * A null op stops at the branch and commit. Otherwise op->kind is NULL unless
 * the worktree is available and its operation state is readable. */
enum saved_worktree_state session_now(const struct session *s, struct session *now,
                                     struct output *o, struct operation *op);
/* number is the one-based session position named in suggested commands. */
int show_session(const struct session *s, size_t number, bool json, bool path_only);

#endif
