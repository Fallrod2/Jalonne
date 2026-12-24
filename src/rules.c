#define _POSIX_C_SOURCE 200809L
#include "rules.h"
#include "missing.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *const ids[] = {"required_file", "executable_file", "forbidden_path"};

/* NULL for a valid operand, else one fixed reason that never repeats it. */
static const char *operand_error(const struct rule *rule)
{
    static const char wildcard[] = "unsupported wildcard, only forbid *.SUFFIX is accepted";
    const char *s = rule->path;
    if (!rule->len)
        return "missing operand";
    if (rule->len > 4095)
        return "path longer than 4095 bytes";
    if (*s == ' ' || s[rule->len - 1] == ' ')
        return "space at edge of path";
    if (strchr(s, '\\'))
        return "backslash in path";
    if (*s == '*' && rule->kind == FORBID)
        return s[1] == '.' && s[2] && !strpbrk(s + 2, "/*?[]") ? NULL : wildcard;
    if (strpbrk(s, "*?[]"))
        return wildcard;
    if (*s == '/')
        return "leading slash in path";
    for (;;) {
        size_t n = strcspn(s, "/");
        if (!*s)
            return "trailing slash in path";
        if (!n || (n == 1 && *s == '.') || (n == 2 && !strncmp(s, "..", 2)))
            return "empty, . or .. component in path";
        if (!s[n])
            return NULL;
        s += n + 1;
    }
}

/* Characters that cannot be told apart, or seen at all, in a pasted name. */
enum glyph { PLAIN, SPACE, HIDDEN, JOINER, SELECTOR };

/* Unicode White_Space without ASCII controls, Default_Ignorable_Code_Point, and
 * a few more blanks, in order. Fixed here so a checklist means the same in every locale.
 * Joiners and selectors are part of correct names in some scripts and in emoji. */
static enum glyph glyph_at(const char *s, size_t *len)
{
    static const struct {
        unsigned first, last;
        enum glyph kind;
    } table[] = {
        {0x85, 0x85, SPACE}, {0xa0, 0xa0, SPACE}, {0xad, 0xad, HIDDEN},
        {0x34f, 0x34f, HIDDEN}, {0x61c, 0x61c, HIDDEN}, {0x115f, 0x1160, HIDDEN},
        {0x1680, 0x1680, SPACE}, {0x17b4, 0x17b5, HIDDEN}, {0x180b, 0x180d, SELECTOR},
        {0x180e, 0x180e, HIDDEN}, {0x180f, 0x180f, SELECTOR}, {0x2000, 0x200a, SPACE},
        {0x200b, 0x200b, HIDDEN}, {0x200c, 0x200d, JOINER}, {0x200e, 0x200f, HIDDEN},
        {0x2028, 0x2029, SPACE}, {0x202a, 0x202e, HIDDEN}, {0x202f, 0x202f, SPACE},
        {0x205f, 0x205f, SPACE}, {0x2060, 0x206f, HIDDEN}, {0x2800, 0x2800, HIDDEN},
        {0x3000, 0x3000, SPACE}, {0x3164, 0x3164, HIDDEN}, {0xfe00, 0xfe0f, SELECTOR},
        {0xfeff, 0xfeff, HIDDEN}, {0xffa0, 0xffa0, HIDDEN}, {0xfff0, 0xfffb, HIDDEN},
        {0x1bca0, 0x1bca3, HIDDEN}, {0x1d173, 0x1d17a, HIDDEN}, {0xe0000, 0xe0fff, SELECTOR},
    };
    const unsigned char *u = (const unsigned char *)s;
    *len = 1;
    if (*u < 0xc2 || *u > 0xf4)
        return *u == ' ' ? SPACE : PLAIN;
    size_t n = *u < 0xe0 ? 2 : *u < 0xf0 ? 3 : 4;
    unsigned c = *u & (0xffu >> (n + 1));
    /* The terminating NUL is not a continuation byte, so this never overreads. */
    for (size_t i = 1; i < n; i++) {
        if ((u[i] & 0xc0) != 0x80)
            return PLAIN;
        c = c << 6 | (u[i] & 0x3fu);
    }
    for (size_t i = 0; i < sizeof table / sizeof *table && c >= table[i].first; i++)
        if (c <= table[i].last) {
            *len = n;
            return table[i].kind;
        }
    return PLAIN;
}

/* The glyph ending at s + end. An ordinary one counts as its last byte only. */
static enum glyph glyph_before(const char *s, size_t end, size_t *len)
{
    size_t n = 1;
    while (n < 4 && n < end && ((unsigned char)s[end - n] & 0xc0) == 0x80)
        n++;
    enum glyph kind = glyph_at(s + end - n, len);
    if (kind != PLAIN && *len == n)
        return kind;
    *len = 1;
    return PLAIN;
}

/* Remove the last byte, skipping joiners and selectors. Any space is ' '. */
static int pop(const char *s, size_t *end)
{
    while (*end) {
        size_t n;
        enum glyph kind = glyph_before(s, *end, &n);
        if (kind == HIDDEN)
            n = 1;
        *end -= n;
        if (kind == SPACE)
            return ' ';
        if (kind != JOINER && kind != SELECTOR)
            return (unsigned char)s[*end];
    }
    return -1;
}

/* ASCII letters only, as for a missing file. */
static int lower(int c)
{
    return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c;
}

/* Compare what a reader sees, from the end so that a suffix works the same way. */
static bool looks_like(const char *a, size_t alen, const char *b, size_t blen, bool suffix,
                       bool any_case)
{
    for (;;) {
        int x = pop(a, &alen), y = pop(b, &blen);
        if (x < 0)
            return suffix || y < 0;
        if (any_case) {
            x = lower(x);
            y = lower(y);
        }
        if (x != y)
            return false;
    }
}

static bool matches(const struct rule *rule, const char *name, size_t len)
{
    bool suffix = *rule->path == '*';
    const char *text = rule->path + suffix;
    size_t n = rule->len - suffix;
    if (rule->loose)
        return looks_like(text, n, name, len, suffix, false);
    return (suffix ? len >= n : len == n) && !memcmp(name + len - n, text, n);
}

/* The same comparison when the case of ASCII letters is ignored. */
static bool matches_any_case(const struct rule *rule, const char *name, size_t len)
{
    bool suffix = *rule->path == '*';
    const char *text = rule->path + suffix;
    size_t n = rule->len - suffix;
    if (rule->loose)
        return looks_like(text, n, name, len, suffix, true);
    if (suffix ? len < n : len != n)
        return false;
    for (name += len - n; n && lower(*name) == lower(*text); n--) {
        name++;
        text++;
    }
    return !n;
}

/* Selectors can end a visible emoji name, so they do not count as blank. */
static bool blank(enum glyph kind)
{
    return kind != PLAIN && kind != SELECTOR;
}

static bool blank_at(const char *s)
{
    size_t n;
    return blank(glyph_at(s, &n));
}

static bool blank_before(const char *s, size_t end)
{
    size_t n;
    return blank(glyph_before(s, end, &n));
}

/* A trailing comment would silently join the name and an exclusion that matches
 * nothing passes. Requirements fail in that case, so they keep such names. */
static bool inline_comment(const struct rule *rule)
{
    const char *s = rule->path;
    if (rule->kind != FORBID)
        return false;
    for (const char *p = strchr(s, '#'); p; p = strchr(p + 1, '#'))
        if (p == s ? blank_at(p + 1) : blank_before(s, (size_t)(p - s)))
            return true;
    return false;
}

/* An unseen character at either end has the same effect as a trailing comment. */
static bool blank_edge(const struct rule *rule)
{
    return rule->kind == FORBID &&
           (blank_at(rule->path) || blank_before(rule->path, rule->len));
}

/* Refuse what is never needed in a name. Joiners, selectors and Unicode spaces
 * are kept but matched loosely, so they cannot make an exclusion pass unnoticed.
 * A joiner or selector with nothing visible to modify is a mistake too. */
static bool hidden_inside(struct rule *rule)
{
    const char *s = rule->path;
    rule->loose = false;
    if (rule->kind != FORBID)
        return false;
    for (size_t i = 0, n; i < rule->len; i += n) {
        enum glyph kind = glyph_at(s + i, &n);
        if (kind == HIDDEN)
            return true;
        if (kind == JOINER || kind == SELECTOR) {
            if (!i || s[i - 1] == '/' || s[i - 1] == '.' || blank_before(s, i))
                return true;
            rule->loose = true;
        } else if (n > 1) {
            rule->loose = true;
        }
    }
    return false;
}

/* Names are literal, so a quoted exclusion would pass while its file is committed. */
static bool quoted(const struct rule *rule)
{
    char first = *rule->path;
    return rule->kind == FORBID && rule->len > 1 && (first == '"' || first == '\'') &&
           rule->path[rule->len - 1] == first;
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

/* For a duplicate or a conflict, earlier receives the line of the other rule. */
static const char *add_rule(struct rules *rules, char *line, size_t *earlier)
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
    if (quoted(item))
        return "quoted name in forbid rule";
    if (inline_comment(item))
        return "inline comment in forbid rule";
    if (blank_edge(item))
        return "space or invisible character at edge of forbid rule";
    if (hidden_inside(item))
        return "invisible character in forbid rule";
    const char *error = operand_error(item);
    if (error)
        return error;
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *other = &rules->entries[i];
        *earlier = other->line;
        if (!strcmp(item->path, other->path))
            return item->kind == other->kind ? "duplicate path" : "conflicting rules";
        if (conflicts(item, other) || conflicts(other, item))
            return "conflicting rules";
    }
    *earlier = 0;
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

static int line_error(size_t line, const char *reason, size_t earlier)
{
    fprintf(stderr, "Invalid spec at line %zu: %s", line, reason);
    if (earlier)
        fprintf(stderr, ", see line %zu", earlier);
    fputs(". See j spec template.\n", stderr);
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
    /* Some editors that write CRLF also start the file with a byte order mark. */
    size_t start = strncmp(rules->text, "\xEF\xBB\xBF", 3) ? 0 : 3;
    /* Split only at LF. The final unterminated line uses the sentinel from read_spec. */
    while (start < size) {
        number++;
        size_t end = start;
        while (end < size && rules->text[end] != '\n') {
            unsigned char c = (unsigned char)rules->text[end];
            if (c == '\r' && rules->text[end + 1] == '\n')
                rules->text[end] = 0;
            else if (c < 32 || c == 127)
                return line_error(number, "invalid control byte", 0);
            end++;
        }
        rules->text[end] = 0;
        char *line = rules->text + start;
        start = end + 1;
        if (!*line || *line == '#')
            continue;
        if (!header) {
            if (strcmp(line, "jarvis-spec 1"))
                return line_error(number, "expected jarvis-spec 1", 0);
            header = true;
            continue;
        }
        size_t earlier = 0;
        const char *error = add_rule(rules, line, &earlier);
        if (error)
            return line_error(number, error, earlier);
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
    if (!rule->loose)
        return rule->len > len && rule->path[len] == '/' && !memcmp(rule->path, name, len);
    for (const char *p = strchr(rule->path, '/'); p; p = strchr(p + 1, '/'))
        if (looks_like(rule->path, (size_t)(p - rule->path), name, len, false, false))
            return true;
    return false;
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

size_t tree_record(const struct output *o, size_t pos, size_t width, const char **path)
{
    const char *record = o->data + pos;
    size_t n = strlen(record);
    const char *tab = strchr(record, '\t');
    if (pos + n >= o->len || !tab || !tab[1] || !tree_header(record, tab, width))
        return 0;
    *path = tab + 1;
    return n;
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
        const char *name;
        size_t n = tree_record(o, pos, width, &name);
        if (!n)
            return false;
        size_t len = n - (size_t)(name - record);
        bool executable = !strncmp(record, "100755 blob ", 12);
        bool regular = executable || !strncmp(record, "100644 blob ", 12);
        bool link = !strncmp(record, "160000 commit ", 14);
        *gitlink |= link;
        for (size_t i = 0; i < rules->count; i++) {
            const struct rule *rule = &rules->entries[i];
            if (link && rule->kind == FORBID && results[i] == PASS && below(rule, name, len))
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

/* --show-paths bounds: entries per rule and bytes per listed name. */
enum { SHOWN_PATHS = 10, SHOWN_BYTES = 4095 };

struct evidence {
    const struct rule *rule;
    const struct output *listing;
};

/* Only entries that cannot satisfy a requirement reach this function. */
static const char *entry_kind(const char *record)
{
    if (!strncmp(record, "100644 ", 7))
        return "mode 100644";
    if (!strncmp(record, "120000 ", 7))
        return "symlink";
    return strncmp(record, "040000 ", 7) ? "submodule" : "directory";
}

/* Explain one failure from the listing that inspect_tree already validated.
 * Scanning again keeps default checks from collecting any committed name. */
static void show_evidence(const void *data, bool json)
{
    const struct evidence *e = data;
    bool forbid = e->rule->kind == FORBID;
    const char *kind = "absent";
    size_t shown = 0, total = 0;
    if (json && forbid)
        fputs(",\"matches\":[", stdout);
    for (size_t pos = 0; pos < e->listing->len;) {
        const char *record = e->listing->data + pos;
        const char *name = strchr(record, '\t') + 1;
        size_t len = strlen(name);
        pos += (size_t)(name - record) + len + 1;
        if (!matches(e->rule, name, len))
            continue;
        if (!forbid) {
            kind = entry_kind(record);
            break;
        }
        total++;
        if (shown == SHOWN_PATHS || len > SHOWN_BYTES)
            continue;
        if (json && shown)
            putchar(',');
        else if (!json)
            fputs("  match ", stdout);
        report_bytes(name, json);
        if (!json)
            putchar('\n');
        shown++;
    }
    if (!forbid)
        printf(json ? ",\"observed\":\"%s\"" : "  found %s\n", kind);
    else if (json)
        printf("],\"match_count\":%zu", total);
    else if (total > shown)
        printf("  %zu more not shown\n", total - shown);
}

/* True when an exclusion that passed has an entry in different letter case only.
 * inspect_tree already validated the listing. */
static bool other_case(const struct rule *rule, const struct output *listing)
{
    for (size_t pos = 0; pos < listing->len; pos += strlen(listing->data + pos) + 1) {
        const char *name = strchr(listing->data + pos, '\t') + 1;
        if (matches_any_case(rule, name, strlen(name)))
            return true;
    }
    return false;
}

bool rules_check(const struct rules *rules, struct report *r, struct output *o,
                 char *commit, bool show_lines)
{
    enum state results[RULE_LIMIT];
    _Static_assert((int)RULE_LIMIT <= (int)MISSING_LIMIT, "hints cover every rule");
    const char *missing[RULE_LIMIT], *hints[RULE_LIMIT] = {NULL};
    for (size_t i = 0; i < RULE_LIMIT; i++)
        results[i] = UNKNOWN;
    bool gitlink = false;
    bool complete = inspect_tree(rules, o, commit, results, &gitlink);
    for (size_t i = 0; i < rules->count; i++)
        missing[i] = complete && results[i] == FAIL && rules->entries[i].kind != FORBID ?
                     rules->entries[i].path : NULL;
    if (complete)
        missing_hints(o, strlen(commit), missing, hints, rules->count);
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *item = &rules->entries[i];
        struct evidence evidence = {item, o};
        if (r->show_paths && complete && results[i] == FAIL) {
            r->extra = show_evidence;
            r->extra_data = &evidence;
        }
        r->hint = hints[i];
        if (complete && item->kind == FORBID && results[i] == PASS && other_case(item, o))
            r->hint = "this revision has a match in different letter case";
        check_at(r, ids[item->kind], complete ? results[i] : UNKNOWN, item->path,
                 show_lines ? item->line : 0);
        r->extra = NULL;
    }
    /* An unresolved commit is already explained by the caller's rows. */
    if (commit && !complete)
        check(r, "tree_listing", UNKNOWN,
              git_last_failure() == GIT_OUTPUT_LIMIT ?
                            "Git tree listing incomplete: over the 1 MiB limit" :
                            "Git tree listing incomplete");
    return complete && gitlink;
}

void rules_skip(const struct rules *rules, struct report *r)
{
    for (size_t i = 0; i < rules->count; i++)
        check(r, ids[rules->entries[i].kind], SKIPPED, rules->entries[i].path);
}

int rules_command(int argc, char **argv)
{
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "--help"))) {
        puts("j spec template          Print an example to stdout\n"
             "j spec validate FILE     Check syntax without Git or network access\n"
             "j spec check FILE [--commit OID] [--json] [--show-paths]\n"
             "                         Check HEAD or an exact local commit offline\n"
             "j receipt --spec FILE    Check the advertised revision\n"
             "For command help, use j spec check --help or j help spec check.\n"
             "Use one rule per line. Paths start at the repository root.\n"
             "Use forbid *.ext for a suffix at any depth.");
    } else if (argc >= 2 && !strcmp(argv[1], "--help") &&
               !strcmp(argv[0], "template")) {
        puts("j spec template\nPrint an example checklist to stdout.");
        return 0;
    } else if (argc >= 2 && !strcmp(argv[1], "--help") &&
               !strcmp(argv[0], "validate")) {
        puts("j spec validate FILE\nCheck syntax without Git or network access.");
        return 0;ss.\n"
             "Use ./-h or ./--help to validate a file named -h or --help.");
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
