#if defined(__linux__) && !defined(_DEFAULT_SOURCE)
#define _DEFAULT_SOURCE /* d_type in struct dirent */
#endif
#define _XOPEN_SOURCE 700
#include "projects.h"
#include "codes.h"
#include "names.h"
#include "workspace.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wchar.h>
#include <wctype.h>

#define INDEX "projects.v1"
#define MAGIC "JARVIS-PROJECTS-1"
#define DIRECTORY_FLAGS (O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
enum { MAX_PROJECTS = 8192, MAX_BYTES = 4 * 1024 * 1024, PATH_CAP = 4096,
       MAX_DEPTH = 32, MAX_ENTRIES = 200000 };

/* Fixed diagnostics. They name the failed check, never a private path. */
#define KEPT " Previous index kept."
#define BAD_ROOT "Invalid root. Choose an existing directory other than '/', not a symbolic link." KEPT
#define UNREADABLE "Directory unreadable. Restore read and search permission or choose another root." KEPT
#define CHANGED "An entry changed during the scan. Run the scan again." KEPT
#define SYSTEM_ERROR "Directory read failed with a system or I/O error. Check the disk and retry." KEPT
#define INSIDE_ROOT "Jalonne state is inside the root. Choose a narrower root, such as your projects folder." KEPT
#define BAD_INDEX "Unsafe index permissions or type: projects.v1 must be your own regular file, " \
    "mode 0600, not linked. Fix or remove it in the Jalonne state directory."
#define DAMAGED "Invalid projects.v1. Run j scan --clear, then scan again."
#define INDEX_IO "Cannot read or remove projects.v1. Check the disk and state directory, then retry."
#define WRITE_FAILED "Cannot write projects.v1. Check free space, file size limits and the state directory."

struct match {
    const char *path;
    int score;
};

struct catalog {
    char *bytes;
    size_t used, count, visited;
    const char *root, *why, *code; /* code: from codes.h */
    struct match entries[MAX_PROJECTS];
};

static const char help[] =
    "j scan ROOT [--json]   Replace the local index with projects under ROOT\n"
    "j scan --clear         Remove only the local index\n"
    "j find [QUERY] [--json]  Search names and relative paths\n"
    "j go QUERY             Print one unambiguous worktree path\n"
    "Example: j scan ~/dev && j find api\n"
    "Scan only trusted directories. No fetch, checkout or repository code runs.";

static int compare(const void *left, const void *right)
{
    const struct match *a = left, *b = right;
    return a->score == b->score ? strcmp(a->path, b->path) : b->score - a->score;
}

static bool absent(int fd, const char *name)
{
    struct stat st;
    return fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT;
}

static bool entry_type(int fd, const char *name, mode_t type)
{
    struct stat st;
    return !fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) && (st.st_mode & S_IFMT) == type;
}

/* A .git file beside a .bare repository marks a container with no checkout of
 * its own. An index in .bare, as after git clone --separate-git-dir=.bare, or
 * .gitmodules means files are checked out here: keep the root. */
static bool bare_container(int fd)
{
    return entry_type(fd, ".bare", S_IFDIR) && entry_type(fd, ".bare/HEAD", S_IFREG) &&
           entry_type(fd, ".bare/objects", S_IFDIR) &&
           absent(fd, ".bare/index") && absent(fd, ".gitmodules");
}

/* A .git file can belong to a worktree or a submodule. Do not follow its
 * contents or parse repository configuration while discovering projects. */
static int marker(int fd)
{
    struct stat st;
    if (fstatat(fd, ".git", &st, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT ? 0 : -1;
    return S_ISDIR(st.st_mode) || (S_ISREG(st.st_mode) && !bare_container(fd));
}

static bool pruned(const char *name)
{
    static const char *const ignored[] = {"node_modules", "vendor", "target",
                                          "build", "dist", "__pycache__"};
    if (*name == '.')
        return true;
    for (size_t i = 0; i < sizeof ignored / sizeof *ignored; i++)
        if (!strcmp(name, ignored[i]))
            return true;
    return false;
}

/* Most file systems return the entry type with its name. A known type that is
 * not a directory saves one lookup. Unknown types still need it. */
static bool known_file(const struct dirent *entry)
{
#ifdef DT_UNKNOWN
    return entry->d_type != DT_UNKNOWN && entry->d_type != DT_DIR;
#else
    (void)entry;
    return false;
#endif
}

static const char *append(struct catalog *c, const char *path)
{
    size_t n = strlen(path) + 1;
    if (n >= MAX_BYTES - c->used)
        return NULL;
    char *dest = c->bytes + c->used;
    memcpy(dest, path, n);
    c->used += n;
    return dest;
}

static int stop_with(struct catalog *c, const char *code, const char *why)
{
    c->code = code;
    c->why = why;
    return -1;
}

static int stop(struct catalog *c, const char *why)
{
    return stop_with(c, CODE_OTHER, why);
}

static const char *traversal_error(int error)
{
    if (error == EACCES || error == EPERM)
        return UNREADABLE;
    if (error == ELOOP || error == ENOTDIR)
        return CHANGED;
    if (error == EMFILE || error == ENFILE)
        return "Limit reached: open files. Raise the limit or close other programs." KEPT;
    return SYSTEM_ERROR;
}

/* Call right after state_directory fails. */
static int stop_state(struct catalog *c)
{
    const char *cause = state_failure();
    return stop_with(c, state_failure_code(), cause ? cause :
                     "Cannot open the private state directory. Check its path and the disk.");
}

/* Own fd through each recursive call. Abort on incomplete traversal so
 * refreshing never replaces a complete index with partial results. */
static int walk(struct catalog *c, int fd, char *path, unsigned depth)
{
    int repo = marker(fd);
    if (repo != 0) {
        int error = errno;
        int closed = close(fd);
        if (repo < 0)
            return stop(c, traversal_error(error));
        if (closed)
            return stop(c, SYSTEM_ERROR);
        if (c->count == MAX_PROJECTS)
            return stop(c, "Limit reached: 8,192 projects. Choose a narrower root." KEPT);
        const char *saved = append(c, path);
        if (!saved)
            return stop(c, "Limit reached: 4 MiB index. Choose a narrower root." KEPT);
        c->entries[c->count++].path = saved;
        return 0;
    }
    DIR *stream = fdopendir(fd);
    if (!stream) {
        c->why = traversal_error(errno);
        close(fd);
        return -1;
    }
    size_t len = strlen(path);
    int rc = -1;
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(stream);
        if (!entry) {
            rc = errno ? stop(c, traversal_error(errno)) : 0;
            break;
        }
        if (++c->visited > MAX_ENTRIES) {
            c->why = "Limit reached: 200,000 directory entries. Choose a narrower root." KEPT;
            break;
        }
        const char *name = entry->d_name;
        if (pruned(name) || known_file(entry))
            continue;
        struct stat st;
        /* An entry removed after readdir has nothing left to index. */
        if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW)) {
            if (errno == ENOENT)
                continue;
            c->why = traversal_error(errno);
            break;
        }
        if (!S_ISDIR(st.st_mode))
            continue;
        if (depth == MAX_DEPTH) {
            c->why = "Limit reached: 32 directory levels. Choose another root." KEPT;
            break;
        }
        if (len + 1 + strlen(name) >= PATH_CAP) {
            c->why = "Limit reached: 4,095-byte path. Choose another root." KEPT;
            break;
        }
        int child = openat(fd, name, DIRECTORY_FLAGS);
        if (child < 0) {
            if (errno == ENOENT)
                continue;
            c->why = traversal_error(errno);
            break;
        }
        path[len] = '/';
        strcpy(path + len + 1, name);
        if (walk(c, child, path, depth + 1))
            break;
        path[len] = 0;
    }
    if (closedir(stream) && !rc)
        return stop(c, SYSTEM_ERROR);
    return rc;
}

/* Zero links means that another scan replaced or cleared the index after this
 * one was opened. The old snapshot stays complete. Refuse extra hard links. */
static bool owned(const struct stat *st)
{
    return S_ISREG(st->st_mode) && st->st_uid == geteuid() &&
           (st->st_mode & 0777) == 0600 && st->st_nlink <= 1;
}

static int save(int dir, struct catalog *c)
{
    struct stat st;
    if (fstatat(dir, INDEX, &st, AT_SYMLINK_NOFOLLOW) == 0) {
        if (!owned(&st))
            return stop_with(c, CODE_STATE_UNSAFE, BAD_INDEX);
    } else if (errno != ENOENT)
        return stop(c, INDEX_IO);
    char name[STATE_TEMP_NAME];
    int fd = state_temporary_file(dir, ".projects", name);
    if (fd < 0)
        return stop_with(c, state_failure_code(), WRITE_FAILED);
    size_t written = 0;
    while (written < c->used) {
        ssize_t n = write(fd, c->bytes + written, c->used - written);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            break;
        written += (size_t)n;
    }
    bool ok = written == c->used && !fsync(fd);
    const char *code = ok ? NULL : state_failure_code();
    if (close(fd) || !ok || renameat(dir, name, dir, INDEX)) {
        if (!code)
            code = state_failure_code();
        unlinkat(dir, name, 0);
        return stop_with(c, code, WRITE_FAILED);
    }
    return 0;
}

/* Path completion can add slashes. Keep the first so that "/" stays a root. */
static void trim_slashes(char *path)
{
    size_t n = strlen(path);
    while (n > 1 && path[n - 1] == '/')
        path[--n] = 0;
}

static int scan(struct catalog *c, const char *root)
{
    char path[PATH_CAP];
    struct stat st;
    size_t n = strlen(root);
    if (!n || n >= sizeof path)
        return stop(c, BAD_ROOT);
    memcpy(path, root, n + 1);
    trim_slashes(path);
    if (lstat(path, &st))
        return stop(c, errno == EACCES ? UNREADABLE : BAD_ROOT);
    if (!S_ISDIR(st.st_mode))
        return stop(c, BAD_ROOT);
    char *resolved = realpath(path, NULL);
    if (!resolved)
        return stop(c, errno == EACCES ? UNREADABLE : BAD_ROOT);
    if (strlen(resolved) >= sizeof path || !strcmp(resolved, "/")) {
        free(resolved);
        return stop(c, BAD_ROOT);
    }
    strcpy(path, resolved);
    free(resolved);
    append(c, MAGIC);
    c->root = append(c, path);
    if (!c->root)
        return stop(c, BAD_ROOT);
    int dir = state_directory(c->root);
    if (dir < 0) {
        stop_state(c);
        return state_inside(c->root) == 1 ? stop_with(c, c->code, INSIDE_ROOT) : -1;
    }
    int fd = open(path, DIRECTORY_FLAGS);
    if (fd < 0)
        c->why = traversal_error(errno);
    if (fd < 0 || walk(c, fd, path, 0)) {
        close(dir);
        return -1;
    }
    c->bytes[c->used++] = 0;
    int rc = save(dir, c);
    return close(dir) ? stop(c, WRITE_FAILED) : rc;
}

static bool canonical(const char *p)
{
    return *p == '/' && p[1] && strlen(p) < PATH_CAP && p[strlen(p) - 1] != '/' &&
           !strstr(p, "//") && !strstr(p, "/./") && !strstr(p, "/../") &&
           strcmp(strrchr(p, '/'), "/.") && strcmp(strrchr(p, '/'), "/..");
}

static int decode(struct catalog *c)
{
    if (c->used < sizeof MAGIC + 3 || memcmp(c->bytes, MAGIC, sizeof MAGIC) ||
        c->bytes[c->used - 1] || c->bytes[c->used - 2])
        return -1;
    c->root = c->bytes + sizeof MAGIC;
    if (!canonical(c->root))
        return -1;
    size_t n = strlen(c->root);
    const char *end = c->bytes + c->used - 1;
    for (const char *p = c->root + n + 1; p < end; p += strlen(p) + 1) {
        if (c->count == MAX_PROJECTS || !canonical(p) ||
            strncmp(p, c->root, n) || (p[n] && p[n] != '/'))
            return -1;
        c->entries[c->count++].path = p;
    }
    return 0;
}

static int load(struct catalog *c, bool clear)
{
    int dir = state_directory(NULL);
    if (dir < 0)
        return errno == ENOENT ? 0 : stop_state(c);
    int fd = openat(dir, INDEX, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) {
        int rc = 0;
        if (errno == ELOOP || errno == EACCES || errno == EPERM)
            rc = stop_with(c, CODE_STATE_UNSAFE, BAD_INDEX);
        else if (errno != ENOENT)
            rc = stop(c, INDEX_IO);
        return close(dir) ? stop(c, INDEX_IO) : rc;
    }
    int result = -1;
    struct stat st;
    c->why = INDEX_IO;
    if (fstat(fd, &st))
        result = -1;
    else if (!owned(&st))
        stop_with(c, CODE_STATE_UNSAFE, BAD_INDEX);
    else {
        if (clear)
            result = unlinkat(dir, INDEX, 0);
        else if (st.st_size > 0 && st.st_size <= MAX_BYTES) {
            while (c->used < (size_t)st.st_size) {
                ssize_t n = read(fd, c->bytes + c->used, (size_t)st.st_size - c->used);
                if (n < 0 && errno == EINTR)
                    continue;
                if (n <= 0)
                    break;
                c->used += (size_t)n;
            }
            if (c->used == (size_t)st.st_size && (result = decode(c)))
                stop_with(c, CODE_INDEX_DAMAGED, DAMAGED);
        } else
            stop_with(c, CODE_INDEX_DAMAGED, DAMAGED);
    }
    if (close(fd))
        result = stop(c, INDEX_IO);
    return close(dir) ? stop(c, INDEX_IO) : result;
}

static unsigned fold(unsigned c)
{
    return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c;
}

static int fuzzy(const char *text, const char *query, bool either)
{
    unsigned q = fold(name_unit(&query, either)), t;
    bool prefix = true;
    while ((t = fold(name_unit(&text, either)))) {
        if (!q)
            return prefix ? 3 : 1;
        if (q == t)
            q = fold(name_unit(&query, either));
        else
            prefix = false;
    }
    return q ? 0 : (prefix ? 4 : 1);
}

static int rank_path(const char *root, const char *path, const char *query, bool either)
{
    const char *base = strrchr(path, '/') + 1;
    const char *relative = path + strlen(root);
    relative = *relative ? relative + 1 : base;
    if (!query)
        return 1;
    if (*query == '/')
        return same_name(path, query, either) ? 10 : 0;
    if (strchr(query, '/')) {
        /* Whole trailing components, as history_project matches them. */
        const char *suffix = name_suffix(path, query);
        if (suffix && same_name(suffix, query, either))
            return 10;
        /* All characters matched up to the end: same suffix, other case. */
        if (suffix && fuzzy(suffix, query, either) == 4)
            return 9;
    }
    if (same_name(base, query, either))
        return 9;
    int score = fuzzy(base, query, either);
    return score ? score + 4 : fuzzy(relative, query, either);
}

/* Text the terminal and the shell would show exactly as stored. */
static bool printable_path(const char *path)
{
    mbstate_t state = {0};
    for (const char *p = path; *p;) {
        wchar_t wc;
        size_t n = mbrtowc(&wc, p, MB_CUR_MAX, &state);
        if (n == (size_t)-1 || n == (size_t)-2 || !iswprint(wc) ||
            (wc >= 0x202a && wc <= 0x202e) || (wc >= 0x2066 && wc <= 0x2069))
            return false;
        p += n;
    }
    return true;
}

/* Reopen every component without following links. Reject paths that the
 * shell or terminal could interpret differently from the saved directory. */
static bool usable(const char *path)
{
    char copy[PATH_CAP];
    strcpy(copy, path);
    int fd = directory_search(AT_FDCWD, "/");
    char *saveptr = NULL;
    for (char *name = strtok_r(copy, "/", &saveptr); fd >= 0 && name;
         name = strtok_r(NULL, "/", &saveptr)) {
        int child = directory_search(fd, name);
        close(fd);
        fd = child;
    }
    if (fd < 0)
        return false;
    int repo = marker(fd);
    return !close(fd) && repo == 1;
}

/* A lookup without results needs a different next step in each case. */
static const char *no_result(const struct catalog *c)
{
    if (!c->root)
        return "No project index yet. Run j scan ROOT to create it.";
    if (!c->count)
        return "The last scan found no projects. Run j scan with another ROOT.";
    return "No project matches. Try j find with fewer letters, or j scan ROOT to refresh the index.";
}

/* Move the matches to the front. Without any, no entry has changed. */
static size_t rank_all(struct catalog *c, const char *query, bool either)
{
    size_t matches = 0;
    for (size_t i = 0; i < c->count; i++) {
        const char *path = c->entries[i].path;
        int score = rank_path(c->root, path, query, either);
        if (score)
            c->entries[matches++] = (struct match){path, score};
    }
    return matches;
}

static int display(struct catalog *c, const char *query, bool json, bool go)
{
    size_t matches = rank_all(c, query, false);
    /* Bytes first: a query that already matches keeps its result. */
    if (query && !matches)
        matches = rank_all(c, query, true);
    qsort(c->entries, matches, sizeof *c->entries, compare);
    if (go) {
        if (!matches) {
            fprintf(stderr, "%s\n", no_result(c));
            return 1;
        }
        if (matches > 1 && c->entries[0].score == c->entries[1].score) {
            fputs("Several projects match. Use j find and specify a longer path.\n", stderr);
            return 1;
        }
        if (!printable_path(c->entries[0].path)) {
            fputs("Unsupported project name: invalid UTF-8 or control characters. "
                  "j go cannot open it.\n", stderr);
            return 1;
        }
        if (!usable(c->entries[0].path)) {
            fputs("Project unavailable or unsafe. Review the path and rescan.\n", stderr);
            return 1;
        }
        puts(c->entries[0].path);
    } else if (json) {
        fputs("{\"schema\":1,\"root\":", stdout);
        if (c->root)
            write_string(c->root, true);
        else
            fputs("null", stdout);
        if (c->root && !valid_utf8(c->root)) {
            fputs(",\"root_hex\":", stdout);
            write_hex(c->root);
        }
        fputs(",\"projects\":[", stdout);
        bool exact = true;
        for (size_t i = 0; i < matches; i++) {
            if (i)
                putchar(',');
            write_string(c->entries[i].path, true);
            exact = exact && valid_utf8(c->entries[i].path);
        }
        putchar(']');
        if (!exact) {
            /* Aligned with projects. Null means the string is already exact. */
            fputs(",\"projects_hex\":[", stdout);
            for (size_t i = 0; i < matches; i++) {
                if (i)
                    putchar(',');
                if (valid_utf8(c->entries[i].path))
                    fputs("null", stdout);
                else
                    write_hex(c->entries[i].path);
            }
            putchar(']');
        }
        puts("}");
    } else if (!matches)
        puts(no_result(c));
    else {
        for (size_t i = 0; i < matches; i++) {
            write_string(c->entries[i].path, false);
            putchar('\n');
        }
    }
    return query && !matches ? 1 : 0;
}

int projects(int argc, char **argv)
{
    bool scanning = !strcmp(argv[0], "scan"), go = !strcmp(argv[0], "go");
    bool clear = false, json = false;
    char *arg = NULL;
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts(help);
        return 0;
    }
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--json") && !json && !go)
            json = true;
        else if (!strcmp(argv[i], "--clear") && scanning && !clear)
            clear = true;
        else if (!arg && *argv[i] && *argv[i] != '-')
            arg = argv[i];
        else
            goto usage;
    }
    if ((clear && (arg || json)) || (!arg && !clear && (scanning || go)))
        goto usage;
    if (arg && !scanning)
        trim_slashes(arg);
    struct catalog *c = calloc(1, sizeof *c);
    if (!c)
        return 2;
    c->bytes = malloc(MAX_BYTES);
    int result = 2;
    if (!c->bytes || (scanning && !clear ? scan(c, arg) : load(c, clear))) {
        fprintf(stderr, "%s\n", c->why ? c->why : "Cannot allocate memory for the project index.");
        if (json)
            printf("{\"schema\":1,\"error\":\"index unavailable\",\"error_code\":\"%s\"}\n",
                   c->code ? c->code : CODE_OTHER);
    } else if (clear) {
        puts("Project index cleared.");
        result = 0;
    } else
        result = display(c, scanning ? NULL : arg, json, go);
    free(c->bytes);
    free(c);
    return result;
usage:
    fputs(help, stderr);
    fputc('\n', stderr);
    return 64;
}
