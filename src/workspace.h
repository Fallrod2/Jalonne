#ifndef JARVIS_WORKSPACE_H
#define JARVIS_WORKSPACE_H

#include "store.h"
#include <stdbool.h>

int workspace(int argc, char **argv);
void write_string(const char *text, bool json);
void session_json(const struct session *s, bool note);
void recent_json(const struct history *h);
void local_date(long long saved, char date[32]);
const char *project_name(const struct session *s);
int show_session(const struct session *s, bool json, bool path_only);

#endif
