#ifndef JARVIS_RULES_H
#define JARVIS_RULES_H

#include "git.h"
#include "report.h"

enum { RULE_LIMIT = 64, RULE_BYTES = 65536 };
enum rule_kind { REQUIRE, EXECUTABLE, FORBID, ALLOW };

struct rule {
    enum rule_kind kind;
    const char *path;
    size_t len, line;
    bool loose; /* Compare what is visible, not bytes. Exclusions only. */
};

/* Paths borrow from text. Keep this object at a stable address. */
struct rules {
    size_t count;
    struct rule entries[RULE_LIMIT];
    char text[RULE_BYTES + 1];
};

/* Reports validation errors to stderr without echoing input. */
int rules_load(struct rules *rules, const char *path);
/* 1 when a complete listing holds a gitlink, whose contents stay unread, 0 for any
 * other complete listing, -1 without one. local is true for spec check, whose rows
 * have line numbers and which can list the matches of an exclusion. */
int rules_check(const struct rules *rules, struct report *r, struct output *o,
                 char *commit, bool local);
/* Whether the text from entry to tab is a known ls-tree mode and type and an
 * object ID of the given width. */
bool tree_header(const char *entry, const char *tab, size_t width);
/* Validate the NUL-terminated ls-tree record at pos for an object ID width.
 * Return its length and path, or 0 when it is malformed or incomplete. */
size_t tree_record(const struct output *o, size_t pos, size_t width, const char **path);
/* Pass every entry of the commit to visit as Git lists it, trees included. record is
 * a validated ls-tree record, and name its path of len bytes, NUL-terminated. Both
 * end with the call. A nonzero return stops the listing. Only the current record is
 * kept, so the size of the tree does not matter. The entries prove nothing unless
 * the result is true: Git succeeded and its last record was complete. */
typedef int (*tree_visitor)(void *context, const char *record, const char *name, size_t len);
bool tree_walk(struct output *o, const char *commit, tree_visitor visit, void *context);
int local_check(int argc, char **argv);
int rules_command(int argc, char **argv);
/* Report every rule as SKIPPED when it is certain that no revision exists. */
void rules_skip(const struct rules *rules, struct report *r);

#endif
