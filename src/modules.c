#define _POSIX_C_SOURCE 200809L
#include "modules.h"
#include "receipt.h"
#include "rules.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { LINK_BATCH = 16 };

struct setting {
    const char *name, *value;
    bool url;
};

static int setting_order(const void *left, const void *right)
{
    const struct setting *a = left, *b = right;
    int order = strcmp(a->name, b->name);
    /* Names point into one reply, so their addresses keep the file order. */
    return order ? order : (a->name > b->name) - (a->name < b->name);
}

static int declaration_order(const void *left, const void *right)
{
    const struct declaration *a = left, *b = right;
    int order = strcmp(a->path, b->path);
    /* For Git the last declaration of a path counts, so put it first. */
    return order ? order : (a->path < b->path) - (a->path > b->path);
}

/* Git ignores a submodule without a name or with ".." as a part of it. */
static bool usable_name(const char *name)
{
    if (!*name)
        return false;
    for (;;) {
        size_t n = strcspn(name, "/\\");
        if (n == 2 && !strncmp(name, "..", 2))
            return false;
        if (!name[n])
            return true;
        name += n + 1;
    }
}

/* Read a git config -z --list reply as Git reads .gitmodules: the last path and
 * url of each name count, and a clone needs both. The result points into the
 * modified reply and is sorted by path, with the declaration that counts first. */
struct declaration *submodule_declarations(struct output *o, size_t *count)
{
    static const char *const text[] = {"path", "url", "update", "branch", "ignore"};
    size_t lines = 1, used = 0;
    if (o->len && o->data[o->len - 1])
        return NULL; /* The end is missing, so the last value can be cut. */
    for (size_t i = 0; i < o->len; i += strlen(o->data + i) + 1)
        lines++;
    struct setting *settings = malloc(lines * sizeof *settings);
    struct declaration *found = malloc(lines * sizeof *found);
    if (!settings || !found) {
        free(settings);
        free(found);
        return NULL;
    }
    bool rejected = false;
    for (size_t i = 0; i < o->len;) {
        char *name = o->data + i;
        i += strlen(name) + 1;
        char *value = strchr(name, '\n');
        if (value)
            *value++ = 0;
        char *item = strrchr(name, '.');
        if (strncmp(name, "submodule.", 10) || item < name + 10)
            continue;
        *item++ = 0;
        size_t kind = 0;
        while (kind < sizeof text / sizeof *text && strcmp(item, text[kind]))
            kind++;
        /* Git refuses the whole file if one of these has no value at all. */
        if (!value)
            rejected |= kind < sizeof text / sizeof *text;
        /* Git skips a path or url that looks like an option. */
        else if (kind < 2 && *value != '-')
            settings[used++] = (struct setting){name + 10, value, kind == 1};
    }
    qsort(settings, used, sizeof *settings, setting_order);
    *count = 0;
    for (size_t i = 0; i < used && !rejected;) {
        const char *name = settings[i].name, *path = NULL, *url = NULL;
        for (; i < used && !strcmp(settings[i].name, name); i++)
            *(settings[i].url ? &url : &path) = settings[i].value;
        if (path && usable_name(name))
            found[(*count)++] = (struct declaration){path, url && *url ? url : NULL};
    }
    free(settings);
    qsort(found, *count, sizeof *found, declaration_order);
    return found;
}

bool local_url(const char *url)
{
    const char *colon = strchr(url, ':'), *slash = strchr(url, '/');
    return !strncmp(url, "file://", 7) || !colon || (slash && slash < colon);
}

/* Git for Windows records such a path as it is. Elsewhere Git takes the letter for
 * a host name, which no hosted repository has. */
bool drive_path(const char *url)
{
    return ((*url >= 'a' && *url <= 'z') || (*url >= 'A' && *url <= 'Z')) &&
           url[1] == ':' && (url[2] == '/' || url[2] == '\\');
}

/* Judge the recorded url as another clone would. url.*.insteadOf rewriting is a
 * setting of this machine and does not travel with the submission. */
unsigned submodule_source(const char *url)
{
    bool inside = false;
    for (; !strncmp(url, "./", 2); url += 2)
        inside = true;
    if (!strncmp(url, "../", 3))
        return SOURCE_BESIDE;
    return inside || local_url(url) || drive_path(url) ? SOURCE_LOCAL : 0;
}

/* Git starts a ../ url from the address of the remote, or from the repository itself
 * without one. However many ../ it has, it never turns a server into a local path. */
bool local_sources(unsigned sources, const char *remote)
{
    return sources & SOURCE_LOCAL ||
           (sources & SOURCE_BESIDE && (!remote || local_url(remote)));
}

int local_sources_listed(unsigned sources, struct output *remotes)
{
    bool here = false, elsewhere = false;
    char *save = NULL;
    for (char *p = strtok_r(remotes->data, "\n", &save); p; p = strtok_r(NULL, "\n", &save)) {
        char *url = strchr(p, '\t'), *end = url ? strstr(url, " (fetch)") : NULL;
        if (!end) /* A push address, or a remote with settings but no address. */
            continue;
        *end = 0;
        if (local_sources(sources, url + 1))
            here = true;
        else
            elsewhere = true;
    }
    return here && elsewhere ? -1 : here || (!elsewhere && local_sources(sources, NULL));
}

/* Read the .gitmodules of a commit. Return 0 with an empty reply when the commit
 * has no regular file of that name, which is the only kind Git accepts. Negative as
 * for undeclared_links. */
static int recorded_modules(struct output *o, char *commit)
{
    const char *path;
    char blob[80];
    size_t width = strlen(commit);
    if (GIT(o, "ls-tree", "-z", "--full-tree", commit, "--", ".gitmodules") ||
        (o->len && tree_record(o, 0, width, &path) + 1 != o->len))
        return -1;
    if (strncmp(o->data, "100", 3)) {
        o->len = 0;
        return 0;
    }
    snprintf(blob, sizeof blob, "--blob=%.*s", (int)width, o->data + sizeof "100644 blob " - 1);
    if (!GIT(o, "config", blob, "--no-includes", "-z", "--list"))
        return 0;
    return modules_not_fetched(o, -1, ".", commit, strchr(blob, '=') + 1) ?
           MODULES_NOT_FETCHED : -1;
}

/* Count the links of a commit at the declared paths and collect their sources.
 * Return false on failure. */
static bool count_links(struct output *o, char *commit, const struct declaration *batch,
                        size_t count, size_t *links, unsigned *sources)
{
    char *args[LINK_BATCH + 6] = {"ls-tree", "-z", "--full-tree", commit, "--"};
    for (size_t i = 0; i < count; i++)
        args[5 + i] = (char *)batch[i].path;
    if (git_run(o, args))
        return false;
    for (size_t pos = 0; pos < o->len;) {
        const char *path;
        size_t length = tree_record(o, pos, strlen(commit), &path);
        if (!length)
            return false;
        if (!strncmp(o->data + pos, "160000 ", 7))
            for (size_t i = 0; i < count; i++)
                if (!strcmp(batch[i].path, path)) {
                    ++*links;
                    *sources |= submodule_source(batch[i].url);
                }
        pos += length + 1;
    }
    return true;
}

int undeclared_links(struct output *o, char *commit, size_t links, unsigned *sources)
{
    struct output *modules = malloc(sizeof *modules);
    struct declaration *found = NULL;
    size_t count = 0, declared = 0, used = 0;
    int read = modules ? recorded_modules(modules, commit) : -1;
    if (!read)
        found = submodule_declarations(modules, &count);
    bool ok = found;
    struct declaration batch[LINK_BATCH];
    *sources = 0;
    for (size_t i = 0; ok && i < count; i++) {
        bool first = !i || strcmp(found[i - 1].path, found[i].path);
        /* Only such a path can name a tree entry. Git may reject the others. */
        if (first && found[i].url && valid_path(found[i].path))
            batch[used++] = found[i];
        if (used == LINK_BATCH || (used && i + 1 == count)) {
            ok = count_links(o, commit, batch, used, &declared, sources);
            used = 0;
        }
    }
    free(found);
    free(modules);
    return ok ? declared < links : read ? read : -1;
}
