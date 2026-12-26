#define _POSIX_C_SOURCE 200809L
#include "ssh.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

enum { LIMIT = 4096 };

bool ssh_url(const char *url)
{
    if (strstr(url, "://"))
        return !strncmp(url, "ssh://", 6) || !strncmp(url, "git+ssh://", 10) ||
               !strncmp(url, "ssh+git://", 10);
    const char *colon = strchr(url, ':'); /* [user@]host:path */
    return colon && colon < url + strcspn(url, "/");
}

/* The host and user come from the repository. ssh can pass them to a shell for
 * a proxy, so a user command only receives plain ones. */
static bool plain_address(const char *url)
{
    static const char plain[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                "0123456789._-+@:[]";
    const char *start = strstr(url, "://"), *end;
    if (start) {
        start += 3;
        end = start + strcspn(start, "/");
    } else {
        const char *bracket = strchr(url, '[');
        start = url;
        end = strchr(url, ':');
        if (bracket && bracket < end)
            end = strchr(bracket, ']');
    }
    return end && strspn(start, plain) >= (size_t)(end - start);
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
        if (s[1] != '/' || !home || *home != '/' || !append(&w, home, strlen(home)))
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

static bool listed(const char *const *names, const char *word, size_t length)
{
    for (; *names; names++)
        if (strlen(*names) == length && !strncasecmp(*names, word, length))
            return true;
    return false;
}

/* ssh starts in the inspected worktree. A relative path there would let the
 * repository supply a configuration file, and through it a program. */
static bool path_value(const char *value)
{
    return *value == '/' || !strncmp(value, "~/", 2);
}

/* Accept known settings only. Leave out those that start a program or load a
 * library, because their text can also name a file of the repository. */
static bool setting(const char *text)
{
    static const char *const values[] = {
        "AddKeysToAgent", "AddressFamily", "BatchMode", "CheckHostIP", "Ciphers",
        "Compression", "ConnectionAttempts", "ConnectTimeout", "ControlMaster",
        "ControlPersist", "ForwardAgent", "GSSAPIAuthentication",
        "GSSAPIDelegateCredentials", "HashKnownHosts", "HostKeyAlgorithms", "HostKeyAlias",
        "HostName", "IdentitiesOnly", "KbdInteractiveAuthentication", "KexAlgorithms",
        "LogLevel", "MACs", "NumberOfPasswordPrompts", "PasswordAuthentication", "Port",
        "PreferredAuthentications", "ProxyJump", "PubkeyAcceptedAlgorithms",
        "PubkeyAcceptedKeyTypes", "PubkeyAuthentication", "ServerAliveCountMax",
        "ServerAliveInterval", "StrictHostKeyChecking", "TCPKeepAlive", "UpdateHostKeys",
        "User", "VerifyHostKeyDNS", NULL
    };
    static const char *const paths[] = {
        "CertificateFile", "ControlPath", "GlobalKnownHostsFile", "IdentityAgent",
        "IdentityFile", "UserKnownHostsFile", NULL
    };
    size_t length = strcspn(text, " \t=");
    const char *value = text + length + strspn(text + length, " \t");
    value += *value == '=';
    value += strspn(value, " \t");
    if (listed(values, text, length))
        return true;
    /* Some of these take several paths, so refuse blanks and quotes. */
    return listed(paths, text, length) &&
           (!strcmp(value, "none") || (path_value(value) && !strpbrk(value, " \t\"'")));
}

static bool argument(char flag, const char *value)
{
    switch (flag) {
    case 'F': /* ssh does not expand a tilde here. */
        return *value == '/' || !strcmp(value, "none");
    case 'i':
        return path_value(value);
    case 'o':
        return setting(value);
    default:
        return true;
    }
}

/* Follow ssh's own option syntax, including grouped flags and attached values.
 * flag holds an option still waiting for its value. */
static bool option(const char *word, char *flag)
{
    if (!*flag) {
        if (*word++ != '-' || !*word)
            return false;
        word += strspn(word, "46aACkKqTvx");
        if (!*word)
            return true;
        if (!strchr("bBcFiJlmop", *word))
            return false;
        *flag = *word++;
        if (!*word)
            return true;
    }
    bool ok = argument(*flag, word);
    *flag = 0;
    return ok;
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
    char flag = 0;
    while ((rc = next_word(&rest, word)) == 1)
        if (!option(word, &flag) || !append(&t, " ", 1) || !quote(&t, word))
            return false;
    return !rc && !flag;
}

const char *ssh_select(struct output *o, const char *url, char *command, size_t size)
{
    *command = 0;
    if (!ssh_url(url))
        return NULL;
    /* Each entry is scope NUL origin NUL value NUL. The last user value wins. */
    const char *configured = "";
    bool repository = false, system = false;
    int rc = GIT(o, "config", "--show-scope", "--show-origin", "-z", "--get-all", "core.sshCommand");
    if (!rc && (!o->len || o->data[o->len - 1]))
        rc = -1;
    for (size_t pos = 0; !rc && pos < o->len;) {
        const char *scope = o->data + pos;
        pos += strlen(scope) + 1;
        if (pos >= o->len) {
            rc = -1;
            break;
        }
        const char *origin = o->data + pos;
        pos += strlen(origin) + 1;
        if (pos >= o->len) {
            rc = -1;
            break;
        }
        const char *value = o->data + pos;
        pos += strlen(value) + 1;
        /* A global file named by a relative path can belong to the repository. */
        bool user = !strcmp(scope, "command") ||
                    (!strcmp(scope, "global") && !strncmp(origin, "file:/", 6));
        if (user)
            configured = value;
        else if (!strcmp(scope, "system"))
            system = true;
        else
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
    bool selected = chosen && *chosen;
    if (selected && !plain_address(url))
        return "unusual SSH address; default ssh used";
    if (selected && !build(chosen, program, command, size)) {
        *command = 0;
        return "unsupported SSH command not used; default ssh used";
    }
    return repository ? "repository SSH command ignored" :
           system && !selected ? "system SSH command ignored" : NULL;
}
