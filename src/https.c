#define _POSIX_C_SOURCE 200809L
#include "https.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#define ALNUM "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

struct address {
    const char *user, *host, *port, *path; /* user is NULL when absent. */
    size_t user_len, host_len, port_len;
    bool plain_user, plain_path; /* Git compares them as they are written. */
};

enum match { NO, YES, MAYBE };

/* Git orders the matching settings by these fields, first to last. */
struct rank {
    size_t host, path;
    bool user;
};

/* Git decodes escapes and adds others before it compares. */
static bool plain(const char *s, size_t length)
{
    return strspn(s, ALNUM "-._~!$&'()*+,;=:@/") >= length;
}

/* Git resolves these segments, or refuses the whole URL. */
static bool dotted(const char *path)
{
    for (;; path++) {
        size_t n = strcspn(path, "/");
        if ((n == 1 && *path == '.') || (n == 2 && !strncmp(path, "..", 2)))
            return true;
        path += n;
        if (!*path)
            return false;
    }
}

static bool split(const char *url, struct address *a)
{
    if (strncasecmp(url, "https://", 8))
        return false;
    url += 8;
    const char *end = url + strcspn(url, "/?#");
    const char *at = memchr(url, '@', (size_t)(end - url));
    a->user = at ? url : NULL;
    a->user_len = at ? strcspn(url, ":@") : 0;
    a->host = at ? at + 1 : url;
    a->path = *end ? end : "/";
    a->plain_user = a->user_len && plain(url, a->user_len);
    a->plain_path = plain(end, strlen(end)) && !dotted(end);
    const char *port = end;
    while (port > a->host && port[-1] != ':' && port[-1] != ']')
        port--;
    bool given = port > a->host && port[-1] == ':';
    a->host_len = (size_t)((given ? port - 1 : end) - a->host);
    if (!given)
        port = end;
    while (*port == '0' && port + 1 < end)
        port++;
    if (end - port == 3 && !strncmp(port, "443", 3))
        port = end;
    a->port = port;
    a->port_len = (size_t)(end - port);
    return true;
}

/* Git ignores every http.<url>.* setting for a URL that it cannot normalize.
 * Accept only addresses that it certainly can. */
static bool regular(const struct address *a)
{
    const char *start = a->user ? a->user : a->host;
    for (const char *s = start; (s = strchr(s, '%')); s++)
        if (strspn(s + 1, "0123456789abcdefABCDEF") < 2 || !strncasecmp(s + 1, "2e", 2))
            return false;
    long port = a->port_len ? strtol(a->port, NULL, 10) : 443;
    return a->host_len && strspn(a->host, ALNUM ".-_[:]") >= a->host_len &&
           strspn(a->port, "0123456789") >= a->port_len && port > 0 && port < 65536 &&
           (!a->user || a->user_len) && !dotted(a->path);
}

/* A * in a setting stands for exactly one label. */
static bool same_host(const struct address *url, const struct address *key)
{
    const char *u = url->host, *u_end = u + url->host_len;
    const char *k = key->host, *k_end = k + key->host_len;
    while (u < u_end && k < k_end) {
        const char *u_dot = memchr(u, '.', (size_t)(u_end - u));
        const char *k_dot = memchr(k, '.', (size_t)(k_end - k));
        size_t n = (size_t)((u_dot ? u_dot : u_end) - u);
        size_t m = (size_t)((k_dot ? k_dot : k_end) - k);
        if (!(m == 1 && *k == '*') && (n != m || strncasecmp(u, k, n)))
            return false;
        u = u_dot ? u_dot + 1 : u_end;
        k = k_dot ? k_dot + 1 : k_end;
    }
    return u == u_end && k == k_end;
}

/* Follow Git's rules for http.<url>.* settings. A user or path that needs
 * decoding is MAYBE when the setting depends on it. */
static enum match match(const struct address *url, const struct address *key,
                        struct rank *rank)
{
    if (!same_host(url, key) || url->port_len != key->port_len ||
        strncmp(url->port, key->port, url->port_len))
        return NO;
    bool user = key->user, path = strcmp(key->path, "/");
    if (!regular(url) || (user && !key->plain_user) || (path && !key->plain_path))
        return MAYBE;
    if (user && !url->user)
        return NO;
    if ((user && !url->plain_user) || (path && !url->plain_path))
        return MAYBE;
    if (user && (url->user_len != key->user_len ||
                 strncmp(url->user, key->user, key->user_len)))
        return NO;
    /* Both paths have an implicit final slash. */
    size_t length = strlen(key->path);
    if (key->path[length - 1] == '/')
        length--;
    if (path && (strncmp(url->path, key->path, length) ||
                 (url->path[length] && url->path[length] != '/')))
        return NO;
    *rank = (struct rank){key->host_len, length + 1, user};
    return YES;
}

static bool outranks(const struct rank *a, const struct rank *b)
{
    if (a->host != b->host)
        return a->host > b->host;
    if (a->path != b->path)
        return a->path > b->path;
    return a->user && !b->user;
}

bool https_url(const char *url)
{
    return !strncmp(url, "https::", 7) || !strncasecmp(url, "https://", 8);
}

/* git config --get-urlmatch would answer this, but only takes the URL as an
 * argument, visible to other users. List the settings and match them here. */
int https_unverified(struct output *o, const char *url)
{
    static const char prefix[] = "http.", suffix[] = ".sslverify";
    struct address address, key;
    struct rank best = {0};
    bool off = false, maybe_on = false, maybe_off = false;
    if (!strncmp(url, "https::", 7)) /* Names the transport explicitly. */
        url += 7;
    if (!split(url, &address))
        return 0;
    if (getenv("GIT_SSL_NO_VERIFY")) /* Git ignores its value. */
        return 1;
    int rc = GIT(o, "config", "-z", "--type=bool", "--get-regexp", "^http\\.(.*\\.)?sslverify$");
    if (rc || !o->len || o->data[o->len - 1])
        return rc == 1 ? 0 : -1;
    for (size_t pos = 0; pos < o->len;) {
        char *name = o->data + pos, *value = strchr(name, '\n');
        pos += strlen(name) + 1;
        if (!value || (strcmp(value, "\ntrue") && strcmp(value, "\nfalse")))
            return -1;
        *value++ = 0;
        bool disabled = *value == 'f';
        struct rank rank = {0};
        enum match found = YES;
        if (strcmp(name, "http.sslverify")) {
            size_t length = strlen(name);
            if (length < sizeof prefix + sizeof suffix - 2)
                return -1;
            name[length - (sizeof suffix - 1)] = 0;
            found = split(name + sizeof prefix - 1, &key) ? match(&address, &key, &rank) : NO;
        }
        if (found == MAYBE)
            *(disabled ? &maybe_off : &maybe_on) = true;
        else if (found == YES && !outranks(&best, &rank)) {
            best = rank;
            off = disabled;
        }
    }
    return (off ? maybe_on : maybe_off) ? -1 : off;
}
