#ifndef JARVIS_STORE_H
#define JARVIS_STORE_H

#include <stdbool.h>
#include <stddef.h>

#define SESSION_LIMIT 32
#define NOTE_LIMIT 1024
#define STATE_TEMP_NAME 64
/* Writers give up on a held lock after this long and change nothing. */
#define LOCK_WAIT_SECONDS 10
#define HISTORY_BUSY 2
#define HISTORY_LEFTOVERS 3
#define HISTORY_AMBIGUOUS 4

/* Where the state files are, in the words of the guide. Never the resolved path. */
#define STATE_PLACE "$XDG_STATE_HOME/jarvis, or ~/.local/state/jarvis by default"

/* Which filter drivers no path selected in a completed scan, and how it matched case. */
enum { FILTER_LIMIT = 8, FILTER_NAME = 64 };
struct scan_settings {
    char *fold; /* One git -c setting, never freed. NULL without a completed scan. */
    size_t count;
    char name[FILTER_LIMIT][FILTER_NAME];
};

struct session {
    char root[4096], branch[4096], head[65], note[NOTE_LIMIT + 1];
    long long saved;
    int staged, modified, untracked;
    int conflicts; /* Unmerged paths. Observed only, never stored. -1 if unknown. */
    int scan; /* Not stored: why the counts are unknown. See scan_changes. */
    int submodules; /* Not stored. Set by snapshot_folders only, see its values. */
    bool hidden; /* Not stored: git status can omit a counted edit behind an index flag. */
    bool rewrites; /* Not stored: rewrites_possible, set by snapshot_folders only. */
    bool no_exclusion; /* Not stored: the scan read that no fetch refspec is negative. */
    struct scan_settings settings; /* Not stored. For a later count of the same entries. */
};

struct history {
    bool state_exists; /* Set by a successful load: false without a state directory. */
    size_t count;
    struct session items[SESSION_LIMIT];
};

/* What a successful save lost or did not find, observed under the writer lock. */
struct save_effect {
    bool evicted, note_cleared;
    bool nothing_kept; /* keep_note found no entry for this root. */
    char dropped[4096]; /* If evicted, the name of the dropped entry as session_name() gives
                         * it, also distinct from the saved root. Never its note. */
};

/* What a successful forget removed, observed under the writer lock. */
struct removal {
    size_t count;     /* Zero if the whole history was unreadable. */
    size_t leftovers; /* Session temporaries erased with it. */
    bool unreadable;
    char name[4096];  /* The one removed entry, as session_name() gave it before the
                       * removal. Empty after removing all. */
};

/* Caller owns all arguments. Unless noted, return 0 on success or -1 with errno set.
 * Most recent first. Saving a root replaces its previous entry.
 * Forget uses one-based positions. Zero explicitly removes all entries, even
 * damaged ones. A successful removal also erases leftover session temporaries,
 * which can hold a copy of any note. It returns HISTORY_LEFTOVERS when the
 * removal is done but entries with temporary names stay because they are not
 * private files of ours. */
/* Return an owned handle for lookup below a directory, without following a
 * link at name. It may not support reading entries. */
int directory_search(int parent, const char *name);
/* Return an owned directory fd. NULL opens existing state for reading.
 * A worktree path requests creation outside that root. The fd is
 * readable, so writers can sync it. */
int state_directory(const char *worktree);
/* Return 1 if the state path lies at or below this directory, 0 if not, or -1 if
 * the directory cannot be inspected. Never creates anything. */
int state_inside(const char *worktree);
/* Read-only probe for conditions that make a save fail. It neither creates nor
 * opens anything. It checks the deepest existing component of the
 * state path. Call it only after state_directory(NULL) succeeded or failed with
 * ENOENT, which means that it trusts every link on the way. */
int state_writable(void);
/* Probe the writer lock without creating it or waiting for its holder. Accept an
 * absent one. Fail with ENOLCK if the filesystem refuses locks. An existing file
 * is briefly locked for reading, so call this only while holding no lock. */
int state_lock_usable(int dir);
/* Create one private temporary without disturbing an existing collision.
 * name receives the relative name owned by the caller on success. */
int state_temporary_file(int dir, const char *prefix, char name[STATE_TEMP_NAME]);
/* Call right after a failed state or history function. Return a fixed sentence
 * without paths or saved content, or NULL when the cause is unknown. */
const char *state_failure(void);
/* The same cause as a stable code from codes.h, under the same conditions. */
const char *state_failure_code(void);
int history_load(struct history *h);
/* History writers also return HISTORY_BUSY when the lock wait expires.
 * keep_note copies a prior note for this root into s under the writer lock.
 * effect is meaningful only on success. */
int history_save(struct session *s, bool keep_note, struct save_effect *effect);
int history_forget(size_t number, struct removal *removed);

/* The folder name of entry i, or the shortest end of its path that no other entry
 * shares. It points into the entry. */
const char *session_name(const struct history *h, size_t i);
/* Return the unique one-based session number, zero for no match, or a number
 * above SESSION_LIMIT for several. */
size_t history_project(const struct history *h, const char *query);
/* 0 removed, 1 no match, HISTORY_AMBIGUOUS for several, -1 storage error,
 * HISTORY_BUSY. Resolves under the lock. */
int history_forget_project(const char *project, struct removal *removed);

#endif
