#ifndef JARVIS_SNAPSHOT_H
#define JARVIS_SNAPSHOT_H

#include "git.h"
#include "store.h"
#include <sys/types.h>

/* Room for "gitdir: ", a path as long as a saved root and line endings. */
enum { GITFILE_LIMIT = 4096 + 16 };

/* The marker is .git. Keeping it open prevents reuse of its inode. A regular
 * file names the real Git directory, so its bytes belong to its identity. */
struct saved_worktree {
    int fd, marker_fd;
    dev_t root_device;
    ino_t root_inode;
    dev_t entry_device; /* .git itself, never followed */
    ino_t entry_inode;
    dev_t marker_device; /* what .git leads to, the same object unless a link */
    ino_t marker_inode;
    bool marker_directory;
    size_t marker_length;
    char marker_text[GITFILE_LIMIT];
};

enum saved_worktree_state {
    SAVED_WORKTREE_ERROR = -1,
    SAVED_WORKTREE_UNAVAILABLE,
    SAVED_WORKTREE_AVAILABLE,
    SAVED_WORKTREE_MOVING /* In place, but its HEAD keeps changing. From session_now. */
};

/* Unfinished Git work in one worktree. Fixed strings only, never refs or messages. */
struct operation {
    const char *kind; /* "none" without one, NULL without complete evidence. */
    bool autostash;   /* Uncommitted edits are held outside the worktree and stash list. */
};

/* Check before inspecting saved sessions. Current-directory Git is unaffected. */
bool saved_git_allowed(void);
/* NULL when allowed, else a fixed variable name or prefix, never a value. */
const char *saved_git_override(void);
enum saved_worktree_state saved_worktree_open(struct saved_worktree *worktree,
                                               const char *root);
enum saved_worktree_state saved_worktree_unchanged(const struct saved_worktree *worktree,
                                                    const char *root);
void saved_worktree_close(struct saved_worktree *worktree);
bool valid_oid(const char *s);
/* NULL selects HEAD. Explicit IDs must resolve to that exact commit.
 * A negative dirfd means the current directory. */
bool resolve_commit(struct output *o, const char *id, char dest[65]);
bool resolve_commit_at_fd(struct output *o, int dirfd, const char *id, char dest[65]);
/* 0 with counts, UPSTREAM_NOT_COMPARED when Git named a cached upstream but gave no
 * counts, -1 without evidence of one. A shallow clone yields counts only when
 * HEAD equals its upstream, since any other relation needs the cut history. */
enum { UPSTREAM_NOT_COMPARED = -2 };
int cached_counts(struct output *o, const char *path, unsigned *ahead, unsigned *behind);
int cached_counts_at_fd(struct output *o, int dirfd, unsigned *ahead, unsigned *behind);
/* Return 1 if Git passed over an unusable .git and selected a repository above it,
 * 0 if not or if GIT_DIR chose the repository, -1 if unknown. */
int unusable_marker(struct output *o, const char *path);
/* After Git fails to open a repository, whether there may still be one here. Git
 * exits 128 both when there is none and when it refuses or cannot read one. False
 * only if every place it searches has no .git, or an empty directory. */
bool repository_possible(void);
/* Absolute top level of the worktree containing path. -1 if unavailable or if
 * Git is configured to inspect a directory that does not contain path, or a
 * parent that is the checkout of another repository, or if it passed over an
 * unusable .git. root is then empty. */
int worktree_root(struct output *o, const char *path, char *root, size_t size);
/* The remotes of one project. Start with {0}. Git lists the addresses and the fetch
 * settings at most once and compares each remote once, whatever the branches. */
struct remotes {
    struct output *list, *scratch, *config, *settings;
    struct remote_item {
        char *name;
        int place;
        bool served; /* See served_remote. */
    } *items;
    struct refspec { /* +source:ref */
        char *name, *source, *ref;
    } *specs;
    struct remote_rule { /* A setting that is no such refspec. */
        char *name, *value;
        enum { RULE_MIRROR, RULE_EXCLUDE /* ^source */, RULE_UNSTORED /* source */ } kind;
    } *rules;
    struct branch_setting *tracked; /* Sorted. See upstream_gap. */
    size_t count, spec_count, rule_count, tracked_count;
    bool listed, unlisted;   /* The addresses were read, or could not be. */
    bool specs_read, specs_known;
    bool tracked_read, tracked_known;
    const char *cause; /* The first git_problem behind missing evidence, or NULL. */
};
/* Keep the git_problem of a query about these remotes that just failed. */
void remotes_unfinished(struct remotes *b);
/* Whether a remote is a path or file:// URL: 1 if so, 2 if it is the inspected
 * repository or one of its worktrees, 0 for another address, -1 if none can be
 * read, -2 if a Git query failed. A push address also gives 1 or 2, because a push
 * updates the cached refs. A path on a Windows drive gives 1, never 2. A path can
 * still be a network share. root is the top level. Uses dirfd unless it is negative, else path. */
int remote_place(struct remotes *b, int dirfd, const char *path, const char *root,
                 const char *remote);
/* Whether remote_place gave 1 although Git here takes the fetch address for a server,
 * so that only a push address is a path, or the path is on a Windows drive. Call it
 * after remote_place. */
bool served_remote(const struct remotes *b, const char *remote);
/* The same for a cached_ref_place of 1: no remote that writes the ref is fetched from
 * a path that Git here can open. */
bool served_ref(const struct remotes *b, const char *remote, const char *ref);
/* The same as remote_place for the refs/remotes/ ref that a branch of this remote tracks, combined
 * with every other remote that writes that ref. The only place that decides this. */
int cached_ref_place(struct remotes *b, int dirfd, const char *path, const char *root,
                     const char *remote, const char *ref);
/* Fill specs with the fetch refspecs that name a target, and rules with the settings
 * that change what a push does or leave refs out. False if unreadable. */
bool remote_refspecs(struct remotes *b, int dirfd, const char *path);
/* Whether remote.NAME.mirror makes git push send every ref to this remote and delete
 * there those that are not here. Call it after remote_refspecs succeeded. */
bool push_mirrors(const struct remotes *b, const char *remote);
/* Whether a fetch without --refmap= can write over local branches, as in a mirror clone.
 * -1 if the settings are unreadable. */
int fetch_writes_branches(struct remotes *b, int dirfd, const char *path);
/* Whether the fetch settings of a remote leave out a branch, given by its full name
 * there, so that no fetch or push gives it a cached ref that later fetches update.
 * Call it after remote_refspecs succeeded. */
enum fetch_gap {
    GAP_UNREAD = -1, /* A query failed. */
    GAP_NONE,        /* Fetched, or nothing shows the opposite. */
    GAP_BRANCH,      /* The remote fetches other branches only. */
    GAP_REMOTE,      /* The remote has no fetch refspec, as in a bare clone. */
    GAP_EXCLUDED,    /* A negative refspec. A push can still write a cached ref. */
    GAP_OUTSIDE,     /* It is fetched, but not to a ref below refs/remotes. */
    GAP_MIRROR,      /* The same, and a push to this remote mirrors every ref. */
    GAP_REWRITTEN,   /* No gap: git filter-branch wrote the cached ref. See rewrites.h. */
    GAP_IMPORTED,    /* The cached ref came from fast-import. */
    GAP_COUNT
};
enum fetch_gap fetch_gap(const struct remotes *b, const char *remote, const char *ref);
/* The same for the configured upstream of a local branch for which Git reports none
 * below refs/remotes. Without a configured one, only GAP_OUTSIDE and GAP_MIRROR are
 * reported, for the branch of the same name on the default remote.
 * It needs one more Git call for all branches, and none when the addresses were
 * listed and every remote fetches all branches. */
enum fetch_gap upstream_gap(struct remotes *b, int dirfd, const char *path,
                            const char *branch);
/* For a branch whose upstream Git reports as cached, which may be empty: GAP_EXCLUDED if
 * a negative refspec excludes the branch or freezes that ref, GAP_UNREAD if that is
 * unknown, else GAP_NONE. The branch settings are read only if some remote has a
 * negative refspec. */
enum fetch_gap upstream_exclusion(struct remotes *b, int dirfd, const char *path,
                                  const char *branch, const char *cached);
/* The same for the branch at HEAD of the current directory, after asking Git for its
 * upstream. GAP_NONE when HEAD is detached. Skip it when one configured_filters call
 * already showed that there is no negative refspec. */
enum fetch_gap current_exclusion(struct output *o);
/* Give add every ref below refs/remotes that a negative refspec can leave outdated: a
 * full name or a pattern with one star, which stands for any text, as in a refspec and
 * in rev-list --exclude. A ref that another refspec or remote also writes is included,
 * because nothing tells who wrote it last or whether a fetch prunes it. The HEAD of any
 * remote can point to one, so it is added after them. False if add returns false or a
 * setting cannot be mapped. Runs no Git: call it after remote_refspecs succeeded. */
bool frozen_refs(const struct remotes *b, bool (*add)(void *context, const char *ref),
                 void *context);
/* Whether this full ref name is, or may be, one of them. */
bool cached_ref_frozen(const struct remotes *b, const char *ref);
/* The commands that end such a gap, or NULL. */
const char *fetch_gap_hint(enum fetch_gap gap);
void remotes_free(struct remotes *b);
/* 1 if git push sends to more than one address of this remote, 0 if not, -1 if the
 * addresses were not read. Git moves one cached ref once any of them accepts. Runs
 * no Git: call it after remote_place or cached_ref_place. */
int several_push_addresses(const struct remotes *b, const char *remote);
/* Merge the results of two remotes that can write the same cached ref. This
 * repository outweighs missing evidence, which outweighs a path. */
int combined_place(int a, int b);
/* Whether a refspec such as +source:ref can put another ref's commit below
 * refs/remotes. A mirror of this repository copies each ref onto itself. */
bool refspec_caches(const char *spec, const char *ref);
struct inspection;
bool writes_ref(const struct refspec *spec, const char *ref);
/* cached_ref_place for the upstream of a branch, or -1 without one. several receives
 * several_push_addresses for its remote, and gap its upstream_exclusion or
 * GAP_REWRITTEN or GAP_IMPORTED. in holds the facts of a scan. */
int upstream_is_local(struct output *o, int dirfd, const char *path, const char *root,
                      const char *branch, const struct inspection *in, int *several,
                      enum fetch_gap *gap);
/* Why Git opened a repository and puts the current directory in no worktree. */
enum no_worktree {
    NO_WORKTREE_EXPECTED, /* A Git directory, a bare repository or a variable. */
    HIDDEN_BY_WORKTREE,   /* core.worktree names another directory. */
    HIDDEN_BY_BARE,       /* core.bare is true beside an index. */
    BARE_INDEX_UNKNOWN,
    NO_WORKTREE_UNKNOWN,  /* The query did not give a complete answer. */
};
/* Call only after Git said that the current directory is not inside a worktree. */
enum no_worktree classify_no_worktree(struct output *o);
/* After a snapshot fails, tell a directory without a worktree from one that Git
 * cannot inspect or whose checkout a setting hides. False for incomplete evidence. */
bool worktree_absent(struct output *o);
/* Call only after Git could not open a worktree. Runs a version probe with the flags
 * of every Git call. UNSUPPORTED if it finds no Git or exits 129, as for an unknown
 * option. BROKEN if it exits with another failure, as for a broken user configuration
 * or the macOS wrapper without its tools. A timeout or a kill proves neither. After a
 * timeout, Git does not run again. */
enum git_start { GIT_STARTS, GIT_UNSUPPORTED, GIT_BROKEN };
enum git_start probe_git(struct output *o);
/* The same as a fixed sentence that names j doctor, or NULL for GIT_STARTS. */
const char *git_start_problem(struct output *o);
/* Fixed text if the latest Git call timed out, was killed or could not start, else
 * NULL. Ask before any other Git call. NULL also for a missing or older Git, which
 * probe_git names. Only a Git that did not start is probed again. */
const char *git_unfinished(struct output *o);
/* Fixed text if the latest Git call timed out, was killed, could not start or was cut
 * off by the output limit, else otherwise. Runs no Git, so it keeps the reply, but any
 * later call replaces the cause. */
const char *git_problem(const char *otherwise);
/* What a failed version probe with this exit status shows, by the same rule. */
const char *git_probe_failure(int rc);
#define GIT_REQUIRED "Git 2.45 or newer required, run j doctor"
#define GIT_REQUIRED_SENTENCE "Git 2.45 or newer is required. Run j doctor."
#define GIT_CANNOT_START "Git cannot start, run j doctor"
/* Call only after Git could not open a worktree. True if a .git entry is there
 * and Git completed with its refusal. A timeout or an older Git proves neither,
 * and Git does not run again after a timeout. A negative dirfd means the current
 * directory and its parents. */
bool repository_refused(struct output *o, int dirfd);
#define REFUSED_HINT "Git cannot open this repository, run j doctor"
#define REFUSED_SENTENCE "Git cannot open this repository. Run j doctor."
/* Call only after Git could not open a worktree. True if, before any .git entry,
 * the current directory or a parent has the files of a bare repository, which
 * Git opens only when GIT_DIR names it. Runs no Git and reads no configuration,
 * so it says nothing about the health or the origin of that folder. */
bool bare_layout_here(void);
#define BARE_HINT "bare repository layout, name it with GIT_DIR only if you trust it"
/* After Git fails in the current directory. True only if getcwd proves that the
 * directory no longer exists, as after a removal and a new clone at its path. */
bool folder_gone(void);
#define GONE_HINT "current folder deleted or replaced, enter the project folder again"
#define GONE_SENTENCE \
    "The current folder was deleted or replaced. Enter the project folder again."
/* True if Git, run from the pinned saved root, reports that root and uses its own
 * .git. A repository above a damaged one can name root as its core.worktree. */
bool saved_root_selected(struct output *o, int dirfd, const char *root);
/* Read the branch and commit of the saved root through a directory descriptor pinned
 * by the caller. Every count stays at -1. 0 on success, SNAPSHOT_COMMIT_UNREADABLE
 * when HEAD names an ID that Git cannot read as a commit, -1 on other failures. */
enum { SNAPSHOT_COMMIT_UNREADABLE = -2, SNAPSHOT_MOVED = -3 };
struct inspection;
int revision_at_fd(struct session *s, struct output *o, int dirfd, const char *root);
/* Ask again for the branch and commit, usually in one short Git call. 0 if they are those
 * of s, so that everything read in between belongs to them unless HEAD left and came back.
 * SNAPSHOT_MOVED if not, else a failure as above. Uses dirfd unless it is negative. */
int revision_again(const struct session *s, struct output *o, int dirfd);
/* Look for index links whose folder holds files although Git cannot open a
 * repository there. Git reports nothing about those files, and a command started
 * in such a folder can describe the outer repository instead. Git also reports
 * nothing about a repository there whose HEAD it cannot resolve. */
enum submodule_folders {
    SUBMODULES_UNCHECKED = -2, /* Not looked for. Only from snapshot_folders. */
    SUBMODULES_UNKNOWN = -1, /* A listing or a folder could not be read. */
    SUBMODULES_USABLE,       /* None. An empty or absent folder is not reported. */
    SUBMODULE_UNUSABLE,
    SUBMODULE_NO_COMMIT,     /* Every .git is usable, but a HEAD leads to no commit. */
    SUBMODULE_HERE           /* The current directory is in one. Never with dirfd. */
};
/* root is the top of the worktree that Git selects from dirfd or, when it is
 * negative, from the current directory. Git starts nothing in the folders. Only
 * commits can give SUBMODULE_NO_COMMIT. It costs one Git process per submodule,
 * so ask once per inspection. */
enum submodule_folders unusable_submodules(struct output *o, int dirfd, const char *root,
                                           bool commits);
/* Give visit each submodule that has a usable .git and a declaration, with the ID that
 * commit records for it. dirfd is its folder and root the path of that folder. Until
 * visit returns, every Git call inspects the repository of that .git, wherever it
 * runs, and only a fixed number of them can start. False from visit ends the pass.
 * in can hold the links of a scan, or is NULL. 0 when every such submodule was
 * visited, or visit ended the pass, -1 otherwise. */
typedef bool (*submodule_visitor)(void *context, struct output *o, int dirfd,
                                  const char *root, char *id);
int visit_submodules(const struct inspection *in, struct output *o, int dirfd,
                     const char *root, const char *commit, submodule_visitor visit,
                     void *context);
/* The same for the commits that others record and commit does not. others holds lines of
 * another commit, a space and commit, each at most 512 bytes. visit receives in id every
 * distinct ID for its submodule, each ended by a line feed. Git reads all of others at
 * once, so the number of processes follows the submodules. Too many IDs give -1. */
int visit_other_records(const struct inspection *in, struct output *o, int dirfd,
                        const char *root, const char *others, submodule_visitor visit,
                        void *context);
/* How many unstaged changes are index links: another commit is checked out, or the
 * folder is gone. Uses the settings of the scan that filled s. -1 if unknown, also
 * without a completed scan or if the configured filters changed since. Starts nothing
 * in a submodule. */
int modified_submodules(struct output *o, int dirfd, const char *path,
                        const struct session *s);
/* The SUBMODULE_HERE case alone. 1 if so, 0 if not, -1 if the links could not be
 * listed. No Git call when started at the top. */
int inside_unusable_submodule(struct output *o, const char *root);
/* The same when the caller has no root. Also 0 outside any worktree. */
int started_in_unusable_submodule(struct output *o);
/* As inspect_at_fd, without its facts. Also sets s->submodules to what
 * unusable_submodules finds, commits included, from the index listing of the scan.
 * If the scan gave no complete listing, a project that shows no sign of submodules
 * stays unchecked instead of costing another Git process. root is unused with a
 * negative dirfd. */
int snapshot_folders(struct session *s, struct output *o, int dirfd, const char *root);
/* The warning about s->submodules, in shorter words if the full text needs more than
 * room columns. The shortest takes 25. NULL without a problem or a check. */
const char *submodule_warning(const struct session *s, int room);
#define LOOSE_SUBMODULE_FILES "files in a submodule folder without a usable .git"
#define NO_SUBMODULE_COMMIT "submodule repository without a readable commit"
#define OUTER_PROJECT_ONLY \
    "submodule folder without a usable .git, Git only sees the outer project"

/* Facts about one worktree that a single rev-parse returned, plus the index
 * links listed by its scan. Each inspected_ function below uses them, or runs the
 * separate query when they are missing. The pointers lead into text. */
struct inspection {
    bool known, files, reftable, shallow;
    bool listed; /* links is complete. */
    bool letters; /* The scan must keep the tracked paths if the volume ignores case. */
    bool folds;   /* It does. */
    bool named;   /* names is complete. */
    const char *cdup, *objects, *directory, *common;
    const char *upstream; /* Full name of a remote-tracking ref, or NULL. Only with dirfd. */
    size_t stable; /* Length of the part of text before the commit and names. */
    struct link_scan *links;
    struct path_list *names; /* Every tracked path, or NULL. */
    char text[6 * 4096];
};

/* Set the root, branch and commit of s, with unknown counts. 1 on success, 0 if the
 * reply proves nothing and separate queries must decide, -1 after a timeout. A
 * negative dirfd means the current directory, with any root and without its upstream. */
int inspect_revision(struct session *s, struct output *o, int dirfd, const char *root,
                     struct inspection *in);
/* Then also count the changes. Returns the same values as revision_at_fd. The descriptor
 * is that of a saved root, or negative for the current directory. Call inspection_close
 * afterwards, even on failure. */
int inspect_at_fd(struct session *s, struct output *o, int dirfd, const char *root,
                  struct inspection *in);
/* For a caller without the links of a scan: list those of the index once, for the
 * inspected_ functions and visit_submodules. in starts as {0} or comes from a scan
 * without a listing. False if the listing failed. Those functions then make their own.
 * root is the top of the worktree. */
bool inspection_list(struct inspection *in, struct output *o, int dirfd, const char *root);
/* Look on disk, now, for a file or folder that was renamed by letter case only. On a
 * volume that ignores case, Git opens it under the old name and reports nothing. Give the
 * same dirfd and root as for the listing in in. 1 if there is one, 0 if not or if the
 * volume does not ignore case, -1 if unknown. Then a failed scan already has the same
 * status, so only ask when the changes were counted. Runs no Git. */
int inspected_letters(const struct inspection *in, int dirfd, const char *root);
#define RENAMED_LETTERS "file or folder renamed by letter case only, here or in Git"
#define UNREAD_LETTERS "cannot compare the letter case of tracked names on disk"
#define BACK_LETTERS_HINT "If Git has the right name, as after a pull, rename yours back instead"
#define LIST_LETTERS_HINT "Find the names on disk with git -c core.ignoreCase=false status -uall"
#define FILE_LETTERS_HINT "File: git mv OLD NEW works after the rename. Commit and push"
#define FOLDER_LETTERS_HINT "Folder: git mv OLD TMP, git mv TMP NEW, with an unused TMP. Commit and push"
/* Whether a complete listing has no link, so that no change can be a submodule. */
bool inspection_no_links(const struct inspection *in);
void inspection_close(struct inspection *in);
/* Whether both saw the same repository. Compare its commit and names separately. */
bool inspection_same(const struct inspection *a, const struct inspection *b);
bool inspection_same_upstream(const struct inspection *a, const struct inspection *b);
/* Whether both scans listed the same links. True if the first has no list. */
bool inspection_same_links(const struct inspection *a, const struct inspection *b);
int inspected_counts(const struct inspection *in, struct output *o, int dirfd,
                     unsigned *ahead, unsigned *behind);
int inspected_operation(const struct inspection *in, struct operation *op,
                        struct output *o, int dirfd);
int inspected_embedded(const struct inspection *in, struct output *o, int dirfd,
                       const char *root, int *local);
/* As unusable_submodules: the folders are examined now, for the links that the scan of
 * in listed. */
enum submodule_folders inspected_submodules(const struct inspection *in, struct output *o,
                                            int dirfd, const char *root, bool commits);
/* Inspect the worktree at dirfd, or the current directory when it is negative.
 * 0 on success, -1 if any part of the state is unreadable. */
int pending_operation(struct operation *op, struct output *o, int dirfd);
/* Whether Git can list every branch, remote-tracking branch and tag of the
 * repository at dirfd. It passes over a folder it cannot read without a warning.
 * False also covers any incomplete inspection. Damaged content goes unnoticed. */
bool refs_readable(struct output *o, int dirfd);
/* Known unfinished work. False for incomplete evidence, so test kind first. */
bool operation_pending(const struct operation *op);
/* Describe op, including "none" and missing evidence, in shorter words if the
 * full text needs more than room columns. The shortest can still exceed it. */
void operation_text(const struct operation *op, int room, char text[80]);
/* While disabled, snapshots leave staged, modified and untracked unknown. */
void snapshot_set_scan(bool enabled);
/* List the clean and process filter keys, one per line: 0 with a list, 1 without any, -1
 * for a malformed reply, else the failure of Git. The same call sets
 * no_exclusion if it shows that no remote has a negative fetch refspec. Uses dirfd
 * unless it is negative, else path. */
int configured_filters(struct output *o, int dirfd, const char *path, bool *no_exclusion);
/* The proof that lets a scan run although filters are configured. Call it in the current
 * directory, while o still holds their list. FILTERS_UNUSED only if no tracked or untracked
 * path of the worktree selects one. FILTERS_UNPROVEN also for missing evidence. No filter
 * runs. The tracked and the untracked paths have the same limit, each on its own. */
enum filter_proof { FILTERS_UNPROVEN, FILTERS_UNUSED, PATHS_OVER_LIMIT };
#define PATHS_OVER_TEXT "path list over 8 MiB"
enum filter_proof filters_unused(struct output *o);
/* 0 on success, 1 for configured filters unless no path selects them, 2 for
 * index flags that can hide edits, 3 for staged changes with files outside a
 * sparse checkout, 4 for too many paths to look for such a filter, -2 after a
 * timeout, -3 if Git was killed, -4 if it could not start, -1 if unavailable for
 * another reason. path can be nested in the worktree at root. */
int scan_changes(struct session *s, struct output *o, const char *path, const char *root);
/* Why evidence is missing: a value from codes.h for JSON and the same cause in
 * words for the plain report, NULL when there is nothing to add. */
struct cause {
    const char *code, *text;
};
/* The words of every command for changes that could not be counted. */
struct scan_cause {
    struct cause why;   /* The text includes the next step. */
    const char *brief;  /* At most 13 columns, without the next step. */
    const char *next;   /* Works in any directory of the worktree. At most 40 columns. */
    const char *narrow; /* The same in at most 25 columns. */
};
/* NULL when they were counted. Only for a session that a scan has filled. */
const struct scan_cause *scan_cause(const struct session *s);
/* Name the cause without the next step, in shorter words if the full text needs
 * more than room columns. The shortest can still exceed it. */
void scan_text(const struct session *s, int room, char text[48]);
/* Count unmerged paths from the index alone, for when that scan gives no counts.
 * No filter runs. Sets conflicts to -1 if the index is unavailable. Uses dirfd
 * unless it is negative. */
void index_conflicts(struct session *s, struct output *o, int dirfd, const char *path);
/* Options for a command that reads the index only. If files exist in a collapsed
 * directory, or sparse checkout was turned off without updating the index, Git
 * would otherwise expand a sparse index and can write objects. */
#define KEEP_SPARSE_INDEX "-c", "core.sparseCheckout=true", \
                          "-c", "sparse.expectFilesOutsideOfPatterns=true"
/* Unavailable for one certain cause: see modules_not_fetched. */
enum { MODULES_NOT_FETCHED = -2 };
/* Look for index entries that link to another repository without a path and url
 * in the index's .gitmodules. Inspect the whole worktree at dirfd, or the one that
 * contains path if it is negative. From its root, Git could discover another one.
 * 0 if none, 1 if found, negative if unavailable. Git never enters the linked repository.
 * local receives the same values for declared links whose url can only be fetched
 * from this machine. */
int embedded_repositories(struct output *o, int dirfd, const char *path, int *local);
/* Whether a partial clone can still fetch every object that the tree of commit lacks,
 * limited to a pathspec unless that is NULL. False for an object that no server promised, such
 * as one made here and then lost, and without certain evidence. Nothing is fetched.
 * Git skips a damaged object here, so first establish that none is. */
bool only_unfetched(struct output *o, int dirfd, const char *dir, const char *commit,
                    const char *path);
/* The same for .gitmodules, when a call that read the object id has just failed. Rules
 * out damage, and an id that is not the one in commit. */
bool modules_not_fetched(struct output *o, int dirfd, const char *dir, const char *commit,
                         const char *id);
/* Nothing in the current directory below root is tracked or could be added without
 * force, because Git ignores the directory, or because a rule ignores everything and
 * another reopens directories only. 0 otherwise, -1 if unavailable. */
enum { DIRECTORY_IGNORED = 1, DIRECTORY_REOPENED };
int directory_ignored(struct output *o, const char *root);

#endif
