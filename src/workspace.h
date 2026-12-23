#ifndef JARVIS_WORKSPACE_H
#define JARVIS_WORKSPACE_H

#include "store.h"
#include <stdbool.h>

int workspace(int argc, char **argv);
void write_string(const char *text, bool json);
void session_json(const struct session *s, bool note);
/* A session observed now, without its note. Adds the unsaved conflict count. */
void current_json(const struct session *s);
/* "1 conflict" followed by gap, or empty when none are known. */
void conflict_label(const struct session *s, const char *gap, char text[32]);
void recent_json(const struct history *h);
void local_date(long long saved, char date[32]);
const char *project_name(const struct session *s);
/* A validated stream of status NUL path NUL records. The caller owns data
 * on success. A static diagnostic means no allocation is retained. */
struct changed_paths {
    char from[65], to[65];
    char *data;
    size_t count;
};
const char *load_changes(const struct session *s, struct changed_paths *paths);
/* NULL after printing a complete comparison, otherwise a static diagnostic. */
const char *show_changes(const struct session *s, bool json);
int show_session(const struct session *s, bool json, bool path_only);

#endif
