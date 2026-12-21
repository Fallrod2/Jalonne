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

static bool add_rule(struct rules *rules, char *line)
{
    if (rules->count == RULE_LIMIT)
        return false;
    struct rule *item = &rules->entries[rules->count];
    char *space = strchr(line, ' ');
    if (!space)
        return false;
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
        return false;
    if (!valid_operand(item))
        return false;
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *other = &rules->entries[i];
        if (!strcmp(item->path, other->path))
            return false;
        if (conflicts(item, other) || conflicts(other, item))
            return false;
    }
    rules->count++;
    return true;
}

int rules_load(struct rules *rules, const char *path)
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
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)rules->text[i];
        if (c == '\r' && rules->text[i + 1] == '\n')
            rules->text[i] = '\n';
        else if ((c < 32 && c != '\n') || c == 127)
            return -1;
    }
    bool header = false;
    char *save = NULL;
    for (char *line = strtok_r(rules->text, "\n", &save); line;
         line = strtok_r(NULL, "\n", &save)) {
        if (*line == '#')
            continue;
        if (!header && !strcmp(line, "jarvis-spec 1"))
            header = true;
        else if (!header || !add_rule(rules, line))
            return -1;
    }
    return rules->count ? 0 : -1;
}

/* Include trees so forbidden directory names cannot pass as missing. */
static bool inspect_tree(const struct rules *rules, struct output *o, char *live,
                         enum state *results)
{
    if (!live || GIT(o, "ls-tree", "-r", "-t", "-z", "--full-tree", live))
        return false;
    for (size_t i = 0; i < rules->count; i++)
        results[i] = rules->entries[i].kind == FORBID ? PASS : FAIL;
    for (size_t pos = 0; pos < o->len;) {
        const char *record = o->data + pos;
        size_t n = strlen(record);
        const char *tab = strchr(record, '\t');
        if (pos + n >= o->len || !tab || tab - record < 12 || !tab[1])
            return false;
        const char *name = tab + 1;
        size_t len = n - (size_t)(name - record);
        bool executable = !strncmp(record, "100755 blob ", 12);
        bool regular = executable || !strncmp(record, "100644 blob ", 12);
        for (size_t i = 0; i < rules->count; i++) {
            const struct rule *rule = &rules->entries[i];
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

void rules_check(const struct rules *rules, struct report *r, struct output *o, char *live)
{
    static const char *const ids[] = {"required_file", "executable_file", "forbidden_path"};
    enum state results[RULE_LIMIT];
    bool complete = inspect_tree(rules, o, live, results);
    for (size_t i = 0; i < rules->count; i++) {
        const struct rule *item = &rules->entries[i];
        check(r, ids[item->kind], complete ? results[i] : UNKNOWN, item->path);
    }
}

int rules_command(int argc, char **argv)
{
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "--help"))) {
        puts("j spec template          Print an example to stdout\n"
             "j spec validate FILE     Check syntax without Git or network access\n"
             "j receipt --spec FILE    Check the advertised revision\n"
             "Use one rule per line. Paths start at the repository root.\n"
             "Use forbid *.ext for a suffix at any depth.");
    } else if (argc == 2 && !strcmp(argv[1], "template")) {
        puts("jarvis-spec 1\nrequire Makefile\nexecutable tests/run.sh\nforbid *.o");
    } else if (argc == 3 && !strcmp(argv[1], "validate")) {
        struct rules *rules = malloc(sizeof *rules);
        if (!rules)
            return 2;
        if (rules_load(rules, argv[2])) {
            free(rules);
            fputs("Invalid or unreadable spec. See j spec template.\n", stderr);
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
