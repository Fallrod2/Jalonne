#define _POSIX_C_SOURCE 200809L
#include "rules.h"
#include "lfs.h"
#include "missing.h"
#include "names.h"
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *const ids[] = {"required_file", "executable_file", "forbidden_path"};

/* Whether star starts the last component of an allow operand and only a suffix follows. */
static bool suffix_pattern(const char *path, const char *star)
{
    return *star == '*' && (star == path || star[-1] == '/') && star[1] == '.' && star[2] &&
           !strpbrk(star + 2, "/*?[]");
}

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
    const char *special = strpbrk(s, "*?[]");
    if (special && rule->kind != ALLOW)
        return rule->kind == FORBID ? wildcard :
               "unsupported wildcard, require and executable name one file each";
    if (special && !suffix_pattern(s, special))
        return "unsupported wildcard, only allow *.SUFFIX and allow DIR/*.SUFFIX are accepted";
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

/* The same comparison when both spellings of an accented letter are equal. They hold
 * the same dots, so a suffix can only start at one dot of the name: the one with as
 * many dots after it. Trying each dot would take minutes for a name full of them. */
static bool matches_any_accent(const struct rule *rule, const char *name, size_t len)
{
    if (*rule->path != '*')
        return same_name(name, rule->path, true);
    size_t dots = 0;
    for (const char *p = rule->path; *p; p++)
        dots += *p == '.';
    for (const char *p = name + len; dots && p > name;)
        if (*--p == '.' && !--dots)
            return same_name(p, rule->path + 1, true);
    return false;
}

/* Whether an entry below the root ends with the whole literal operand. It can only
 * start after one slash of the name: the one with as many slashes after it. */
static bool matches_deeper(const struct rule *rule, const char *name, size_t len)
{
    if (*rule->path == '*')
        return false; /* A suffix already applies at any depth. */
    size_t slashes = 1;
    for (const char *p = rule->path; *p; p++)
        slashes += *p == '/';
    for (const char *p = name + len; p > name;)
        if (*--p == '/' && !--slashes)
            return matches(rule, p + 1, len - (size_t)(p + 1 - name));
    return false;
}

/* Whether a name ends with an operand such as .o, which covers only that exact path. */
static bool has_ending(const struct rule *rule, const char *name, size_t len)
{
    if (*rule->path != '.' || strchr(rule->path, '/'))
        return false;
    if (rule->loose)
        return looks_like(rule->path, rule->len, name, len, true, false);
    return len >= rule->len && !memcmp(name + len - rule->len, rule->path, rule->len);
}

enum likeness { EXACT, ANY_CASE, ANY_ACCENT, LIKENESSES };

/* Compare a literal path with the first len bytes of a name, which end a component. */
static bool same_path(const struct rule *path, const char *name, size_t len, enum likeness how)
{
    if (how != ANY_ACCENT)
        return how == EXACT ? matches(path, name, len) : matches_any_case(path, name, len);
    const char *a = path->path, *a_end = a + path->len, *b = name, *b_end = b + len;
    while (a < a_end && b < b_end)
        if (name_unit(&a, true) != name_unit(&b, true))
            return false;
    return a == a_end && b == b_end;
}

/* Whether a require, executable or allow rule lists an entry that is not a folder. A
 * suffix says nothing about the unread files of a submodule, so it never lists one. */
static bool lists(const struct rule *rule, const char *name, size_t len, bool submodule,
                  enum likeness how)
{
    const char *star = rule->kind == ALLOW ? strchr(rule->path, '*') : NULL;
    if (star) {
        const char *slash = strrchr(name, '/'), *base = slash ? slash + 1 : name;
        struct rule folder = {.path = rule->path, .len = (size_t)(star - rule->path)};
        struct rule suffix = {.path = star, .len = rule->len - folder.len};
        size_t above = (size_t)(base - name);
        if (submodule || (folder.len && !same_path(&folder, name, above, how)))
            return false;
        return how == EXACT ? matches(&suffix, base, len - above) :
               how == ANY_CASE ? matches_any_case(&suffix, base, len - above) :
               matches_any_accent(&suffix, base, len - above);
    }
    if (rule->kind == ALLOW) {
        /* Compare the entry or the folder above it with as many components. */
        const char *end = strchr(name, '/');
        for (const char *p = rule->path; end && (p = strchr(p, '/')); p++)
            end = strchr(end + 1, '/');
        len = end ? (size_t)(end - name) : len;
    }
    return same_path(rule, name, len, how);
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

/* The length of one end of a brace range: an integer, or else one letter if allowed. */
static size_t range_end(const char *s, bool letter)
{
    size_t sign = *s == '-' || *s == '+', digits = strspn(s + sign, "0123456789");
    if (digits)
        return sign + digits;
    return letter && ((*s >= 'a' && *s <= 'z') || (*s >= 'A' && *s <= 'Z'));
}

/* Whether the text holds {1..3} or {a..c}, with an optional step. */
static bool brace_range(const char *s)
{
    for (s = strchr(s, '{'); s; s = strchr(s + 1, '{')) {
        const char *p = s + 1;
        bool number = range_end(p, false);
        size_t n = range_end(p, true);
        if (!n || strncmp(p + n, "..", 2))
            continue;
        p += n + 2;
        n = range_end(p, !number);
        if (!n || (range_end(p, false) != 0) != number)
            continue;
        p += n;
        if (!strncmp(p, "..", 2) && (n = range_end(p + 2, false)))
            p += n + 2;
        if (*p == '}')
            return true;
    }
    return false;
}

/* A shell reads {a,b} or {1..3} as several names. Here it is one literal name. */
static bool brace_list(const struct rule *rule)
{
    bool pattern = rule->kind == FORBID || rule->kind == ALLOW;
    const char *s = pattern ? strchr(rule->path, '{') : NULL;
    s = s ? strchr(s, ',') : NULL;
    return (s && strchr(s, '}')) || (pattern && brace_range(rule->path));
}

/* Every ancestor of a required file must be a permitted directory. */
static bool conflicts(const struct rule *required, const struct rule *other)
{
    if (required->kind == FORBID || required->kind == ALLOW)
        return false;
    for (const char *p = required->path; *p; p++)
        if (*p == '/' && matches(other, required->path, (size_t)(p - required->path)))
            return true;
    return other->kind == FORBID && matches(other, required->path, required->len);
}

/* For a duplicate or a conflict, earlier receives the line of the other rule. */
static const char *add_rule(struct rules *rules, char *line, size_t *earlier)
{
    _Static_assert(RULE_LIMIT == 64, "the message names the limit");
    if (rules->count == RULE_LIMIT)
        return "more than 64 rules, split the file";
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
    else if (!strcmp(line, "allow"))
        item->kind = ALLOW;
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
    if (brace_list(item))
        return item->kind == ALLOW ?
               "brace list in allow rule, write one rule per name or suffix" :
               "brace list in forbid rule, write one rule per name or suffix";
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *other = &rules->entries[i];
        /* Permission contradicts no other rule: a forbidden name fails anyway. */
        if (item->kind != other->kind && (item->kind == ALLOW || other->kind == ALLOW))
            continue;
        *earlier = other->line;
        if (!strcmp(item->path, other->path)) {
            if (item->kind == other->kind)
                return "duplicate path";
            if (item->kind != FORBID && other->kind != FORBID)
                return "executable already includes require; keep only executable";
            return "conflicting rules";
        }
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

bool tree_header(const char *entry, const char *tab, size_t width)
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

/* The start of a record whose end is in a later read. */
struct tree_reader {
    char *text;
    size_t used, capacity, width;
    tree_visitor visit;
    void *context;
};

static int keep_text(struct tree_reader *t, const char *data, size_t len)
{
    if (len > CAP - t->used)
        return -1; /* Longer than any name that a system can check out. */
    if (t->used + len > t->capacity) {
        size_t capacity = 2 * (t->used + len);
        char *text = realloc(t->text, capacity);
        if (!text)
            return -1;
        t->text = text;
        t->capacity = capacity;
    }
    memcpy(t->text + t->used, data, len);
    t->used += len;
    return 0;
}

/* Reject a malformed record before inferring that a forbidden path is absent. */
static int read_records(void *context, const char *data, size_t len)
{
    struct tree_reader *t = context;
    while (len) {
        const char *end = memchr(data, 0, len), *record = data;
        size_t n = end ? (size_t)(end - data) + 1 : len;
        if ((!end || t->used) && keep_text(t, data, n))
            return -1;
        if (!end)
            return 0;
        size_t size = n;
        if (t->used) {
            record = t->text;
            size = t->used;
            t->used = 0;
        }
        const char *tab = memchr(record, '\t', size);
        if (!tab || !tab[1] || !tree_header(record, tab, t->width) ||
            t->visit(t->context, record, tab + 1, size - (size_t)(tab - record) - 2))
            return -1;
        data += n;
        len -= n;
    }
    return 0;
}

bool tree_walk(struct output *o, const char *commit, tree_visitor visit, void *context)
{
    struct tree_reader t = {.width = strlen(commit), .visit = visit, .context = context};
    /* Include trees so forbidden directory names cannot pass as missing. */
    int rc = git_stream(o, -1, (char *const[]){"ls-tree", "-r", "-t", "-z", "--full-tree",
                        (char *)commit, NULL}, read_records, &t);
    free(t.text);
    return !rc && !t.used;
}

/* --show-paths bounds: entries per rule and bytes per listed name. */
enum { SHOWN_PATHS = 10, SHOWN_BYTES = 4095 };

/* What the entries read so far show about one rule. */
struct finding {
    const struct rule *rule;
    enum state result;
    struct near_name near; /* For a requirement. */
    bool other_case;       /* An exclusion has an entry in different letter case, */
    bool other_accents;    /* or with accented letters stored in another form, */
    bool deeper;           /* or the same name in a subfolder, */
    bool ending;           /* or a file name that ends with its .SUFFIX. */
    const char *observed;  /* The entry at the exact path of a requirement. */
    size_t shown, total;   /* Matches of an exclusion. */
    char *names[SHOWN_PATHS]; /* Owned. Only for --show-paths. */
};

struct inspection_state {
    struct finding found[RULE_LIMIT];
    size_t count;
    bool show_paths, gitlink;
    bool closed;             /* At least one allow rule: every entry must be listed. */
    struct finding unlisted; /* The entries that no rule lists. */
};

/* Count one entry of a failure and keep its name if the user asked for it. */
static int keep_match(struct finding *f, bool show_paths, const char *name, size_t len)
{
    f->total++;
    if (!show_paths || f->shown == SHOWN_PATHS || len > SHOWN_BYTES)
        return 0;
    if (!(f->names[f->shown] = strdup(name)))
        return -1;
    f->shown++;
    return 0;
}

static bool any_lists(const struct inspection_state *state, const char *name, size_t len,
                      bool submodule, enum likeness how)
{
    for (size_t i = 0; i < state->count; i++) {
        const struct rule *rule = state->found[i].rule;
        if (rule->kind != FORBID && lists(rule, name, len, submodule, how))
            return true;
    }
    return false;
}

static int inspect_unlisted(struct inspection_state *state, const char *name, size_t len,
                            bool submodule)
{
    struct finding *f = &state->unlisted;
    if (any_lists(state, name, len, submodule, EXACT))
        return 0;
    f->other_case = f->other_case || any_lists(state, name, len, submodule, ANY_CASE);
    f->other_accents = f->other_accents || any_lists(state, name, len, submodule, ANY_ACCENT);
    return keep_match(f, state->show_paths, name, len);
}

/* Only entries that cannot satisfy a requirement need a name. */
static const char *entry_kind(const char *record)
{
    if (!strncmp(record, "100644 ", 7))
        return "mode 100644";
    if (!strncmp(record, "120000 ", 7))
        return "symlink";
    return strncmp(record, "040000 ", 7) ? "submodule" : "directory";
}

static int inspect_entry(void *context, const char *record, const char *name, size_t len)
{
    struct inspection_state *state = context;
    bool executable = !strncmp(record, "100755 ", 7);
    bool regular = executable || !strncmp(record, "100644 ", 7);
    bool link = !strncmp(record, "160000 ", 7);
    bool folder = !strncmp(record, "040000 ", 7);
    state->gitlink |= link;
    for (size_t i = 0; i < state->count; i++) {
        struct finding *f = &state->found[i];
        const struct rule *rule = f->rule;
        if (rule->kind == ALLOW)
            continue;
        bool forbid = rule->kind == FORBID, match = matches(rule, name, len);
        if (!forbid) {
            compare_name(&f->near, record, name, rule->path);
            if (match && (rule->kind == REQUIRE ? regular : executable))
                f->result = PASS;
            else if (match)
                f->observed = entry_kind(record);
            continue;
        }
        if (link && f->result == PASS && below(rule, name, len))
            f->result = UNKNOWN;
        if (!match) {
            f->other_case = f->other_case || matches_any_case(rule, name, len);
            f->other_accents = f->other_accents || matches_any_accent(rule, name, len);
            f->deeper = f->deeper || matches_deeper(rule, name, len);
            f->ending = f->ending || (!folder && !link && has_ending(rule, name, len));
            continue;
        }
        f->result = FAIL;
        if (keep_match(f, state->show_paths, name, len))
            return -1;
    }
    return state->closed && !folder ? inspect_unlisted(state, name, len, link) : 0;
}

/* Default checks keep no committed name. */
static void show_evidence(const void *data, bool json)
{
    const struct finding *f = data;
    if (f->rule && f->rule->kind != FORBID) {
        printf(json ? ",\"observed\":\"%s\"" : "  found %s\n", f->observed);
        return;
    }
    if (json)
        fputs(",\"matches\":[", stdout);
    for (size_t i = 0; i < f->shown; i++) {
        if (json && i)
            putchar(',');
        else if (!json)
            fputs(f->rule ? "  match " : "  unlisted ", stdout);
        report_bytes(f->names[i], json);
        if (!json)
            putchar('\n');
    }
    if (json)
        printf("],\"match_count\":%zu", f->total);
    else if (f->total > f->shown)
        printf("  %zu more not shown\n", f->total - f->shown);
}

/* A passing executable rule can still name a script that does not start. */
static void script_hints(const struct inspection_state *state, struct output *o, char *commit,
                         const char *hints[])
{
    char *paths[RULE_LIMIT];
    const char *notes[RULE_LIMIT];
    size_t rules[RULE_LIMIT], count = 0;
    for (size_t i = 0; i < state->count; i++)
        if (state->found[i].rule->kind == EXECUTABLE && state->found[i].result == PASS) {
            rules[count] = i;
            paths[count++] = (char *)state->found[i].rule->path;
        }
    script_line_ends(o, commit, paths, notes, count);
    for (size_t i = 0; i < count; i++)
        hints[rules[i]] = notes[i];
}

#define LISTED_CASE "this revision has a listed name in different letter case"
#define LISTED_ACCENTS "this revision has a listed name with its accented letters stored " \
                       "in another form"
#define SHOW_LOCAL "add --show-paths to list these names"
#define SHOW_RECEIPT "run j spec check FILE --show-paths to list these names; " \
                     "add --commit with the remote_commit ID if it is not HEAD"

/* One row for all allow rules together, so it has no line number. */
static void report_unlisted(struct report *r, struct finding *f, bool complete, bool local)
{
    static const char *const hints[LIKENESSES][3] = {
        {NULL, SHOW_LOCAL, SHOW_RECEIPT},
        {LISTED_CASE, LISTED_CASE "; " SHOW_LOCAL, LISTED_CASE "; " SHOW_RECEIPT},
        {LISTED_ACCENTS, LISTED_ACCENTS "; " SHOW_LOCAL, LISTED_ACCENTS "; " SHOW_RECEIPT},
    };
    char detail[80] = "not verified";
    enum state listed = UNKNOWN;
    if (complete && !f->total) {
        listed = PASS;
        snprintf(detail, sizeof detail, "every committed file is listed");
    } else if (complete) {
        listed = FAIL;
        snprintf(detail, sizeof detail, "%zu committed %s not listed", f->total,
                 f->total == 1 ? "file" : "files");
        enum likeness how = f->other_case ? ANY_CASE : f->other_accents ? ANY_ACCENT : EXACT;
        r->hint = hints[how][r->show_paths ? 0 : local ? 1 : 2];
        if (r->show_paths) {
            r->extra = show_evidence;
            r->extra_data = f;
        }
    }
    check(r, "unlisted_files", listed, detail);
    r->extra = NULL;
    while (f->shown)
        free(f->names[--f->shown]);
}

int rules_check(const struct rules *rules, struct report *r, struct output *o,
                char *commit, bool local)
{
    _Static_assert((int)RULE_LIMIT <= (int)MISSING_LIMIT, "hints cover every rule");
    struct inspection_state state = {.count = rules->count, .show_paths = r->show_paths};
    const char *missing[RULE_LIMIT], *hints[RULE_LIMIT];
    for (size_t i = 0; i < rules->count; i++) {
        struct finding *f = &state.found[i];
        f->rule = &rules->entries[i];
        f->result = f->rule->kind == FORBID || f->rule->kind == ALLOW ? PASS : FAIL;
        state.closed |= f->rule->kind == ALLOW;
        f->observed = "absent";
    }
    bool complete = commit && tree_walk(o, commit, inspect_entry, &state);
    for (size_t i = 0; i < rules->count; i++) {
        const struct finding *f = &state.found[i];
        bool failed = complete && f->result == FAIL && f->rule->kind != FORBID;
        hints[i] = failed ? f->near.hint : NULL;
        missing[i] = failed ? f->rule->path : NULL;
    }
    if (complete)
        missing_hints(missing, hints, rules->count);
    for (size_t i = 0; i < rules->count; i++)
        if (missing[i] && !hints[i])
            hints[i] = state.found[i].near.parent ? state.found[i].near.parent :
                       state.found[i].near.deeper ? state.found[i].near.deeper :
                       state.found[i].near.extension;
    if (complete)
        script_hints(&state, o, commit, hints);
    for (size_t i = 0; i < rules->count; i++) {
        struct finding *f = &state.found[i];
        if (f->rule->kind == ALLOW)
            continue;
        if (r->show_paths && complete && f->result == FAIL) {
            r->extra = show_evidence;
            r->extra_data = f;
        }
        r->hint = hints[i];
        if (complete && f->rule->kind == FORBID && f->result == FAIL && !r->show_paths)
            r->hint = local ? "add --show-paths to list the matching names" :
                      "run j spec check FILE --show-paths to list the matching names; "
                      "add --commit with the remote_commit ID if it is not HEAD";
        if (complete && f->rule->kind == FORBID && f->result == PASS)
            r->hint = f->other_case ? "this revision has a match in different letter case" :
                      f->other_accents ? "this revision has a match with its accented letters "
                                         "stored in another form" :
                      f->deeper ? "this revision has this name in a subfolder; "
                                  "paths start at the repository root" :
                      f->ending ? "write *.SUFFIX to cover every file with this ending" : NULL;
        check_at(r, ids[f->rule->kind], complete ? f->result : UNKNOWN, f->rule->path,
                 local ? f->rule->line : 0);
        r->extra = NULL;
        while (f->shown)
            free(f->names[--f->shown]);
    }
    if (state.closed)
        report_unlisted(r, &state.unlisted, complete, local);
    /* An unresolved commit is already explained by the caller's rows. */
    if (commit && !complete) {
        enum git_failure failure = git_last_failure();
        check(r, "tree_listing", UNKNOWN, failure == GIT_TIMEOUT ?
              "Git tree listing incomplete: timed out, see JALONNE_GIT_TIMEOUT" :
              failure == GIT_KILLED ? "Git tree listing incomplete: Git was killed" :
              failure == GIT_NOT_STARTED ? "Git tree listing incomplete: Git could not start" :
              "Git tree listing incomplete");
    }
    return complete ? state.gitlink : -1;
}

void rules_skip(const struct rules *rules, struct report *r)
{
    bool closed = false;
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *rule = &rules->entries[i];
        closed |= rule->kind == ALLOW;
        if (rule->kind != ALLOW)
            check(r, ids[rule->kind], SKIPPED, rule->path);
    }
    if (closed)
        check(r, "unlisted_files", SKIPPED, "not inspected");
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
             "Use forbid *.ext for a suffix at any depth.\n"
             "Use allow PATH, allow *.ext or allow DIR/*.ext to refuse every file that no\n"
             "allow, require or executable rule lists.");
    } else if (argc == 3 && !strcmp(argv[2], "--help") &&
               !strcmp(argv[1], "template")) {
        puts("j spec template\nPrint an example checklist to stdout.");
    } else if (argc == 3 && !strcmp(argv[2], "--help") &&
               !strcmp(argv[1], "validate")) {
        puts("j spec validate FILE\nCheck syntax without Git or network access.\n"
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
