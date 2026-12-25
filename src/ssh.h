#ifndef JARVIS_SSH_H
#define JARVIS_SSH_H

#include "git.h"
#include <stddef.h>

/* Room for a 4 KiB command after quoting. */
enum { SSH_WIDTH = 4 * 4096 + 256 };

/* Whether Git reaches url through SSH. */
bool ssh_url(const char *url);

/* Choose the SSH command for one live query of url. Only the user's global
 * configuration and environment can supply it, never repository configuration.
 * command receives a non-interactive command, or an empty string for the
 * built-in one. The result is a fixed note to report, or NULL. It never
 * contains the configured command. */
const char *ssh_select(struct output *o, const char *url, char *command, size_t size);

#endif
