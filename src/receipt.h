#ifndef JARVIS_RECEIPT_H
#define JARVIS_RECEIPT_H

#include "git.h"
#include <stdbool.h>

enum { RECEIPT_REMOTE = 4096 };
int receipt(int argc, char **argv);
/* Name the remote that j receipt selects without options. Return false when
 * it needs an explicit target. Reads local configuration only. */
bool receipt_remote(struct output *o, char remote[RECEIPT_REMOTE]);
/* Whether j receipt without options can choose a target here: 1 if so, 0 if it
 * needs an explicit one, -1 if a setting could not be read. The latest Git call is
 * then the one that failed, for git_problem. Ordinary settings of a branch with an
 * upstream take one Git process. Reads local configuration only. Set others when a
 * branch names, or may name, another remote than this one. */
int receipt_chooses(struct output *o, const char *only, bool *others);
/* Whether Git finds the inspected repository, or one of its worktrees, at a fetch
 * address. root is its top level. Git runs from dirfd unless it is negative. No
 * network is used. 1 if so, 0 if not or if Git could not open the address either,
 * -1 when a Git query failed. */
int inspected_remote(struct output *o, int dirfd, const char *root, const char *url);
/* Whether the worktree at root has no index, as after a clone whose checkout failed. Git
 * then counts every file of HEAD as a staged deletion. False in doubt, and when a variable
 * selects the repository, the worktree or the index. Runs no Git. Ask only with a commit in HEAD. */
bool index_missing(const char *root);
#define RESTORE_ALL "git restore --source=HEAD --staged --worktree :/"
/* Whether a path is relative, without empty or dot components. */
bool valid_path(const char *p);

#endif
