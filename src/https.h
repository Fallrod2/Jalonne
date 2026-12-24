#ifndef JARVIS_HTTPS_H
#define JARVIS_HTTPS_H

#include "git.h"

/* Whether Git would skip the certificate check for url: 1 when it would, 0 when
 * it would not or url is not HTTPS, and -1 when the settings leave it unclear.
 * url is only compared in memory, never passed to a command. */
int https_unverified(struct output *o, const char *url);

#endif
