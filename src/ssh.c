#define _POSIX_C_SOURCE 200809L
#include "ssh.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

enum { LIMIT = 4096 };

static bool ssh_url(const char *url)
{
    if (strstr(url, "://"))
        return !strncmp(url, "ssh://", 6) || !strncmp(url, "git+ssh://", 10) ||
               !strncmp(url, "ssh+git://", 10);
    const char *colon = strchr(url, ':'); /* [user@]host:path */
    return colon && colon < url + strcspn(url, "/");
}

struct text {
    char *data;
    size_t len, size;
};

static bool append(struct text *t, const char *s, size_t n)
{
    if (n >= t->size - t->len)
        return false;
    memcpy(t->data + t->len, s, n);
    t->len += n;
    t->data[t->len] = 0;
    return true;
}

/* Git hands the command to a shell. Quote every word so nothing is evaluated. */
static bool quote(struct text *t, const char *word)
{
    bool ok = append(t, "'", 1);
    for (; ok && *word; word++)
        ok = *word == '\'' ? append(t, "'\\''", 4) : append(t, word, 1);
    return ok && append(t, "'", 1);
}

/* Read one word as a shell would, refusing whatever a shell would expand or
 * chain. Only a leading ~/ is expanded. 1: word, 0: end, -1: unsupported. */
static int next_word(const char **input, char *word)
{
    const char *s = *input + strspn(*input, " \t");
    struct text w = {word, 0, LIMIT};
    char quoted = 0;
    *word = 0;
    if (!*s)
        return 0;
    if (*s == '#')
        return -1;
    if (*s == '~') {
        const char *home = getenv("HOME");
        if (s[1] != '/' || !home || !*home || !append(&w, home, strlen(home)))
            return -1;
        s++;
    }
    for (; *s && (quoted || (*s != ' ' && *s != '\t')); s++) {
        if (quoted && *s == quoted) {
            quoted = 0;
            continue;
        }
        if (!quoted && (*s == '\'' || *s == '"')) {
            quoted = *s;
            continue;
        }
        if (*s == '\n' || *s == '\r' ||
            (quoted == '"' && strchr("$`\\", *s)) ||
            (!quoted && strchr("|&;<>()$`\\*?[", *s)) || !append(&w, s, 1))
            return -1;
    }
    *input = s;
    return quoted ? -1 : 1;
}

/* Jalonne's options come first, and ssh keeps the first value of each one, so
 * later arguments cannot enable prompts. That only holds for ssh itself, so
 * accept no other program, and no path relative to the inspected directory.
 * GIT_SSH names a program rather than a command line. */
static bool build(const char *configured, bool program, char *command, size_t size)
{
    static const char options[] =
        " -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no";
    char word[LIMIT];
    struct text t = {command, 0, size};
    const char *rest = configured;
    if (strlen(configured) >= LIMIT)
        return false;
    if (program)
        strcpy(word, configured);
    else if (next_word(&rest, word) != 1)
        return false;
    const char *name = strrchr(word, '/');
    if (strcmp(word, "ssh") && (*word != '/' || strcmp(name, "/ssh")))
        return false;
    if (!quote(&t, word) || !append(&t, options, sizeof options - 1))
        return false;
    if (program)
        return true;
    int rc;
    while ((rc = next_word(&rest, word)) == 1)
        if (!append(&t, " ", 1) || !quote(&t, word))
            return false;
    return !rc;
}

const char *ssh_select(struct output *o, const char *url, char *command, size_t size)
{
    *command = 0;
    if (!ssh_url(url))
        return NULL;
    /* Each entry is scope NUL value NUL. The last user value wins. */
    const char *configured = "";
    bool repository = false;
    int rc = GIT(o, "config", "--show-scope", "-z", "--get-all", "core.sshCommand");
    for (size_t pos = 0; !rc && pos < o->len;) {
        const char *scope = o->data + pos;
        pos += strlen(scope) + 1;
        if (pos >= o->len) {
            rc = -1;
            break;
        }
        const char *value = o->data + pos;
        pos += strlen(value) + 1;
        if (!strcmp(scope, "global") || !strcmp(scope, "command"))
            configured = value;
        else if (!strcmp(scope, "local") || !strcmp(scope, "worktree"))
            repository = true;
    }
    /* Git's order: GIT_SSH_COMMAND, core.sshCommand, then GIT_SSH. */
    const char *chosen = getenv("GIT_SSH_COMMAND");
    bool program = false;
    if (!chosen || !*chosen) {
        if (rc && rc != 1)
            return "SSH configuration unreadable; default ssh used";
        chosen = configured;
        if (!*chosen) {
            chosen = getenv("GIT_SSH");
            program = true;
        }
    }
    if (chosen && *chosen && !build(chosen, program, command, size)) {
        *command = 0;
        return "unsupported SSH command not used; default ssh used";
    }
    return repository ? "repository SSH command ignored" : NULL;
}
