#define _POSIX_C_SOURCE 200809L
#include "rules.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static bool valid_operand(const struct rule *rule)
{
    const char *s = rule->path;
    if (!rule->len || rule->len > 4095 || *s == ' ' || s[rule->len - 1] == ' ')
        return false;
    if (*s == '*' && rule->kind == FORBID)
        return s[1] == '.' && s[2] && !strpbrk(s + 2, "/*?[]\\");
    if (strpbrk(s, "*?[]\\"))
        return false;
    for (;;) {
        size_t n = strcspn(s, "/");
        if (!n || (n == 1 && *s == '.') || (n == 2 && !strncmp(s, "..", 2)))
            return false;
        if (!s[n])
            return true;
        s += n + 1;
    }
}

static bool matches(const struct rule *rule, const char *name, size_t len)
{
    if (*rule->path == '*') {
        size_t suffix = rule->len - 1;
        return len >= suffix && !memcmp(name + len - suffix, rule->path + 1, suffix);
    }
    return rule->len == len && !memcmp(name, rule->path, len);
}

/* Length of the space or zero-width character starting at s, or 0. This is the
 * Unicode White_Space set without ASCII controls, plus U+00AD, U+061C, U+180E,
 * U+FEFF and the format characters of U+2000..U+206F, whatever the locale. */
static size_t blank_at(const char *s)
{
    const unsigned char *u = (const unsigned char *)s;
    if (*u == ' ')
        return 1;
    if (*u == 0xc2)
        return u[1] == 0x85 || u[1] == 0xa0 || u[1] == 0xad ? 2 : 0;
    if (*u == 0xd8)
        return u[1] == 0x9c ? 2 : 0;
    /* The terminating NUL is not a continuation byte, so this never overreads. */
    if (*u < 0xe1 || *u > 0xef || (u[1] & 0xc0) != 0x80 || (u[2] & 0xc0) != 0x80)
        return 0;
    unsigned c = (*u & 0x0fu) << 12 | (u[1] & 0x3fu) << 6 | (u[2] & 0x3fu);
    return (c >= 0x2000 && c <= 0x200f) || (c >= 0x2028 && c <= 0x202f) ||
           (c >= 0x205f && c <= 0x206f) || c == 0x1680 || c == 0x180e ||
           c == 0x3000 || c == 0xfeff ? 3 : 0;
}

static bool blank_before(const char *start, const char *end)
{
    for (size_t n = 1; n <= 3 && n <= (size_t)(end - start); n++)
        if (blank_at(end - n) == n)
            return true;
    return false;
}

/* A trailing comment would silently join the name and an exclusion that matches
 * nothing passes. Requirements fail in that case, so they keep such names. */
static bool inline_comment(const struct rule *rule)
{
    const char *s = rule->path;
    if (rule->kind != FORBID)
        return false;
    for (const char *p = strchr(s, '#'); p; p = strchr(p + 1, '#'))
        if (p == s ? blank_at(p + 1) > 0 : blank_before(s, p))
            return true;
    return false;
}

/* An unseen character at either end has the same effect as a trailing comment. */
static bool blank_edge(const struct rule *rule)
{
    return rule->kind == FORBID &&
           (blank_at(rule->path) || blank_before(rule->path, rule->path + rule->len));
}

/* Every ancestor of a required file must be a permitted directory. */
static bool conflicts(const struct rule *required, const struct rule *other)
{
    if (required->kind == FORBID)
        return false;
    for (const char *p = required->path; *p; p++)
        if (*p == '/' && matches(other, required->path, (size_t)(p - required->path)))
            return true;
    return other->kind == FORBID && matches(other, required->path, required->len);
}

static const char *add_rule(struct rules *rules, char *line)
{
    if (rules->count == RULE_LIMIT)
        return "too many rules";
    struct rule *item = &rules->entries[rules->count];
    char *space = strchr(line, ' ');
    if (!space)
        return "missing operand";
    *space = 0;
    item->path = space + 1;
    item->len = strlen(item->path);
    if (!strcmp(line, "require"))
        item->kind = REQUIRE;
    else if (!strcmp(line, "executable"))
        item->kind = EXECUTABLE;
    else if (!strcmp(line, "forbid"))
        item->kind = FORBID;
    else
        return "unknown rule";
    if (inline_comment(item))
        return "inline comment in forbid rule";
    if (blank_edge(item))
        return "space or invisible character at edge of forbid rule";
    if (!valid_operand(item))
        return "invalid path or pattern";
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *other = &rules->entries[i];
        if (!strcmp(item->path, other->path))
            return item->kind == other->kind ? "duplicate path" : "conflicting rules";
        if (conflicts(item, other) || conflicts(other, item))
            return "conflicting rules";
    }
    rules->count++;
    return NULL;
}

static int read_spec(struct rules *rules, const char *path, size_t *size)
{
    rules->count = 0;
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_NOFOLLOW);
    if (fd < 0)
        return -1;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size > RULE_BYTES) {
        close(fd);
        return -1;
    }
    FILE *stream = fdopen(fd, "r");
    if (!stream) {
        close(fd);
        return -1;
    }
    size_t n = fread(rules->text, 1, sizeof rules->text, stream);
    bool complete = feof(stream) && !ferror(stream);
    if (fclose(stream) || !complete || n > RULE_BYTES || (off_t)n != st.st_size)
        return -1;
    rules->text[n] = 0;
    *size = n;
    return 0;
}

static int line_error(size_t line, const char *reason)
{
    fprintf(stderr, "Invalid spec at line %zu: %s. See j spec template.\n", line, reason);
    return -1;
}

int rules_load(struct rules *rules, const char *path)
{
    size_t size;
    if (read_spec(rules, path, &size)) {
        fputs("Invalid or unreadable spec. See j spec template.\n", stderr);
        return -1;
    }
    bool header = false;
    size_t number = 0;
    /* Split only at LF. The final unterminated line uses the sentinel from read_spec. */
    for (size_t start = 0; start < size;) {
        number++;
        size_t end = start;
        while (end < size && rules->text[end] != '\n') {
            unsigned char c = (unsigned char)rules->text[end];
            if (c == '\r' && rules->text[end + 1] == '\n')
                rules->text[end] = 0;
            else if (c < 32 || c == 127)
                return line_error(number, "invalid control byte");
            end++;
        }
        rules->text[end] = 0;
        char *line = rules->text + start;
        start = end + 1;
        if (!*line || *line == '#')
            continue;
        if (!header) {
            if (strcmp(line, "jarvis-spec 1"))
                return line_error(number, "expected jarvis-spec 1");
            header = true;
            continue;
        }
        const char *error = add_rule(rules, line);
        if (error)
            return line_error(number, error);
        rules->entries[rules->count - 1].line = number;
    }
    if (!rules->count) {
        const char *reason = header ? "missing rules" : "missing jarvis-spec 1 header";
        fprintf(stderr, "Invalid spec: %s. See j spec template.\n", reason);
        return -1;
    }
    return 0;
}

/* The listing stops at a gitlink, so it cannot show that a path below is absent. */
static bool below(const struct rule *rule, const char *name, size_t len)
{
    return rule->len > len && rule->path[len] == '/' && !memcmp(rule->path, name, len);
}

/* Reject partial records before inferring that a forbidden path is absent. */
static bool tree_header(const char *entry, const char *tab, size_t width)
{
    static const char *const prefixes[] = {
        "100644 blob ", "100755 blob ", "120000 blob ", "040000 tree ", "160000 commit "
    };
    for (size_t i = 0; i < sizeof prefixes / sizeof *prefixes; i++) {
        size_t n = strlen(prefixes[i]);
        if ((size_t)(tab - entry) == n + width && !memcmp(entry, prefixes[i], n) &&
            strspn(entry + n, "0123456789abcdef") == width)
            return true;
    }
    return false;
}

/* Include trees so forbidden directory names cannot pass as missing. */
static bool inspect_tree(const struct rules *rules, struct output *o, char *commit,
                         enum state *results, bool *gitlink)
{
    if (!commit || GIT(o, "ls-tree", "-r", "-t", "-z", "--full-tree", commit))
        return false;
    for (size_t i = 0; i < rules->count; i++)
        results[i] = rules->entries[i].kind == FORBID ? PASS : FAIL;
    size_t width = strlen(commit);
    for (size_t pos = 0; pos < o->len;) {
        const char *record = o->data + pos;
        size_t n = strlen(record);
        const char *tab = strchr(record, '\t');
        if (pos + n >= o->len || !tab || !tab[1] || !tree_header(record, tab, width))
            return false;
        const char *name = tab + 1;
        size_t len = n - (size_t)(name - record);
        bool executable = !strncmp(record, "100755 blob ", 12);
        bool regular = executable || !strncmp(record, "100644 blob ", 12);
        bool link = !strncmp(record, "160000 commit ", 14);
        *gitlink |= link;
        for (size_t i = 0; i < rules->count; i++) {
            const struct rule *rule = &rules->entries[i];
            if (link && rule->kind == FORBID && below(rule, name, len))
                results[i] = UNKNOWN;
            if (!matches(rule, name, len))
                continue;
            if (rule->kind == FORBID)
                results[i] = FAIL;
            else if (rule->kind == REQUIRE ? regular : executable)
                results[i] = PASS;
        }
        pos += n + 1;
    }
    return true;
}

bool rules_check(const struct rules *rules, struct report *r, struct output *o,
                 char *commit, bool show_lines)
{
    static const char *const ids[] = {"required_file", "executable_file", "forbidden_path"};
    enum state results[RULE_LIMIT];
    bool gitlink = false;
    bool complete = inspect_tree(rules, o, commit, results, &gitlink);
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *item = &rules->entries[i];
        check_at(r, ids[item->kind], complete ? results[i] : UNKNOWN, item->path,
                 show_lines ? item->line : 0);
    }
    /* An unresolved commit is already explained by the caller's rows. */
    if (commit && !complete)
        check(r, "tree_listing", UNKNOWN,
              o->over_limit ? "Git tree listing incomplete: over the 1 MiB limit"
                            : "Git tree listing incomplete");
    return complete && gitlink;
}

int rules_command(int argc, char **argv)
{
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "--help"))) {
        puts("j spec template          Print an example to stdout\n"
             "j spec validate FILE     Check syntax without Git or network access\n"
             "j spec check FILE [--commit OID] [--json]\n"
             "                         Check HEAD or an exact local commit offline\n"
             "j receipt --spec FILE    Check the advertised revision\n"
             "Use one rule per line. Paths start at the repository root.\n"
             "Use forbid *.ext for a suffix at any depth.");
    } else if (argc == 3 && !strcmp(argv[2], "--help") &&
               !strcmp(argv[1], "template")) {
        puts("j spec template\nPrint an example checklist to stdout.");
    } else if (argc == 3 && !strcmp(argv[2], "--help") &&
               !strcmp(argv[1], "validate")) {
        puts("j spec validate FILE\nCheck syntax without Git or network access.\n"
             "Use ./--help to validate a file named --help.");
    } else if (argc == 2 && !strcmp(argv[1], "template")) {
        puts("jarvis-spec 1\nrequire Makefile\nexecutable tests/run.sh\nforbid *.o");
    } else if (!strcmp(argv[1], "check")) {
        return local_check(argc - 2, argv + 2);
    } else if (argc == 3 && !strcmp(argv[1], "validate")) {
        struct rules *rules = malloc(sizeof *rules);
        if (!rules)
            return 2;
        if (rules_load(rules, argv[2])) {
            free(rules);
            return 64;
        }
        printf("Valid spec v1 (%zu rules)\n", rules->count);
        free(rules);
    } else {
        fputs("Invalid arguments. See j spec --help.\n", stderr);
        return 64;
    }
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : 0;
}
