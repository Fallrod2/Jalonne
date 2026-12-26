/* Seeded mutation harness for the parsers of stored and Git-supplied bytes.
 * Usage: j-fuzz [SEED] [INPUTS_PER_TARGET]. A given build and pair of values
 * always produces the same inputs. Git is scripted below and never runs. */
#define _XOPEN_SOURCE 700
#include "../src/git.h"
#include "../src/lfs.h"
#include "../src/links.h"
#include "../src/modules.h"
#include "../src/projects.h"
#include "../src/receipt.h"
#include "../src/rules.h"
#include "../src/snapshot.h"
#include "../src/store.h"

#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

/* The poisoning macros do nothing in a build without AddressSanitizer. */
#include <sanitizer/asan_interface.h>

/* Abort on any report so that the failing input can be named. */
const char *__asan_default_options(void);
const char *__asan_default_options(void)
{
    return "abort_on_error=1";
}
const char *__ubsan_default_options(void);
const char *__ubsan_default_options(void)
{
    return "halt_on_error=1:abort_on_error=1:print_stacktrace=1";
}

#define A "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
#define B "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
#define A64 "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

enum { INPUT_CAP = 16384 };

struct input {
    size_t len;
    unsigned char data[INPUT_CAP];
};

struct seed {
    const char *data;
    size_t len;
};
/* The literal's own terminator is not part of the input. */
#define SEED(text) {text, sizeof text - 1}
#define COUNT(array) (sizeof array / sizeof *array)

static char base[4096], work[4160], state[4224], spec_path[4160];
static uint64_t rng;
static char where[160];

static void stop(int sig)
{
    static const char hint[] = "fuzz: failed, rerun with the same seed and count at ";
    if (write(STDERR_FILENO, hint, sizeof hint - 1) < 0 ||
        write(STDERR_FILENO, where, strlen(where)) < 0)
        _exit(1);
    signal(sig, SIG_DFL);
    raise(sig);
}

#define REQUIRE_THAT(condition) \
    do { \
        if (!(condition)) { \
            dprintf(STDERR_FILENO, "fuzz: line %d: %s\n", __LINE__, #condition); \
            abort(); \
        } \
    } while (0)

static unsigned pick(size_t limit)
{
    rng ^= rng << 13;
    rng ^= rng >> 7;
    rng ^= rng << 17;
    return (unsigned)(rng % limit);
}

static void mutate(struct input *in)
{
    static const unsigned char bytes[] = {0, 0, '\n', '\n', '\r', '\t', ' ', '/', '.',
                                          '*', '#', '?', '\\', '0', 'a', 'g', 127, 255};
    static const char *const tokens[] = {
        "..", "/", "//", "^{}", "refs/tags/", "refs/heads/", "100644 blob ",
        "160000 commit ", "require ", "forbid *.", "allow ", "executable ", "jarvis-spec 1\n",
        "?? ", "MM ", A, A64, "\xff\xff\xff\xff", "\nrequire z\n"
    };
    for (unsigned edits = 1 + pick(4); edits; edits--) {
        size_t at = in->len ? pick(in->len + 1) : 0;
        if (pick(2)) /* Move to the next line or NUL record boundary. */
            while (at && at < in->len && in->data[at - 1] != '\n' && in->data[at - 1])
                at++;
        size_t tail = in->len - at;
        switch (pick(8)) {
        case 0:
            if (tail)
                in->data[at] ^= (unsigned char)(1u << pick(8));
            break;
        case 1:
            if (tail)
                in->data[at] = bytes[pick(sizeof bytes)];
            break;
        case 2: /* Cut anywhere, or drop only the terminator. */
            in->len = pick(2) || !in->len ? at : in->len - 1;
            break;
        case 3:
            if (tail) {
                size_t n = 1 + pick(tail < 64 ? tail : 64);
                memmove(in->data + at, in->data + at + n, tail - n);
                in->len -= n;
            }
            break;
        case 4: /* Repeat a range: duplicate records, keys and paths. */
            if (tail) {
                size_t n = 1 + pick(tail);
                if (in->len + n <= INPUT_CAP) {
                    memmove(in->data + at + n, in->data + at, tail);
                    in->len += n;
                }
            }
            break;
        case 5: { /* Runs near the head, note and path limits. */
            static const size_t near[] = {60, 1020, 4090};
            size_t n = pick(4) ? 1 + pick(8) : near[pick(COUNT(near))] + pick(40);
            if (in->len + n <= INPUT_CAP) {
                memmove(in->data + at + n, in->data + at, tail);
                memset(in->data + at, bytes[pick(sizeof bytes)], n);
                in->len += n;
            }
            break;
        }
        case 6: {
            const char *token = tokens[pick(COUNT(tokens))];
            size_t n = strlen(token);
            if (in->len + n <= INPUT_CAP) {
                memmove(in->data + at + n, in->data + at, tail);
                memcpy(in->data + at, token, n);
                in->len += n;
            }
            break;
        }
        default:
            if (tail)
                in->data[at] = (unsigned char)pick(256);
        }
    }
}

static void load_seed(struct input *in, const struct seed *seed)
{
    REQUIRE_THAT(seed->len <= INPUT_CAP);
    memcpy(in->data, seed->data, seed->len);
    in->len = seed->len;
}

static void write_file(const char *path, const struct input *in)
{
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    REQUIRE_THAT(fd >= 0 && write(fd, in->data, in->len) == (ssize_t)in->len && !close(fd));
}

/* Scripted Git. Only the replies under test vary. */
static const struct input *tree_reply, *advertisement_reply, *status_reply, *branch_reply,
                          *blob_reply;
/* Without configured filter keys, no attribute is queried. */
static const struct input *filter_reply, *attribute_reply, *unselected_reply;
static const struct input *links_reply, *raw_links_reply;
/* Without a reply under test, every link leads to Makefile beside it. */
static const struct input *batch_reply;
/* The combined rev-parse reply and the staged index listing of a scan. */
static const struct input *revision_reply, *entry_reply;

void git_set_cancel(int (*requested)(void))
{
    (void)requested;
}

void git_set_ssh_command(const char *command)
{
    (void)command;
}

void git_watch_packets(bool wanted)
{
    (void)wanted;
}

bool git_answered(void)
{
    return true;
}

int git_set_limit(const char *seconds)
{
    (void)seconds;
    return 0;
}

int git_set_allowance(int calls)
{
    (void)calls;
    return calls;
}

enum git_failure git_last_failure(void)
{
    return GIT_COMPLETED;
}

void git_forget_failure(void) {}

int git_version(struct output *out)
{
    (void)out;
    return -1;
}

int git_run(struct output *o, char *const args[])
{
    for (;; args++) { /* Global options, two of them with a value. */
        REQUIRE_THAT(args[0]);
        if (!strcmp(args[0], "-C") || !strcmp(args[0], "-c"))
            args++;
        else if (!strncmp(args[0], "--git-dir=", 10)) /* Only after it was found usable. */
            REQUIRE_THAT(!strcmp(args[0] + 10, "links/usable/.git"));
        else if (strcmp(args[0], "--no-literal-pathspecs") && strcmp(args[0], "--work-tree=."))
            break;
    }
    /* An unknown option would hide the command and leave its reply unused. */
    REQUIRE_THAT(args[0] && args[0][0] != '-');
    static const struct input nothing = {0, ""}, path = {2, "a"}, flagged = {4, "H a"};
    const char *command = args[0], *text = "";
    const struct input *raw = NULL;
    size_t last = 0;
    while (args[last + 1])
        last++;
    int rc = 0;
    if (!strcmp(command, "ls-tree"))
        /* No commit declares a submodule. */
        raw = !strcmp(args[last], ".gitmodules") ? &nothing : tree_reply;
    else if (!strcmp(command, "ls-remote"))
        raw = advertisement_reply;
    else if (!filter_reply && !strcmp(command, "ls-files") && !strcmp(args[1], "-z"))
        raw = links_reply;
    else if (!strcmp(command, "diff") || !strcmp(command, "diff-files"))
        raw = raw_links_reply;
    else if (args[1] && !strcmp(args[1], "--resolve-git-dir"))
        for (size_t i = 1; !rc && args[i]; i += 2)
            rc = strcmp(args[i + 1], "links/usable/.git") ? 128 : 0;
    else if (!strcmp(command, "show"))
        raw = blob_reply ? blob_reply : &nothing;
    else if (!strcmp(command, "status"))
        raw = status_reply;
    else if (!strcmp(command, "config") && filter_reply)
        raw = filter_reply;
    else if (!strcmp(command, "config")) {
        /* Receipt reads the upstream of every branch before it lists them. */
        static const char upstreams[] =
            "branch.topic.remote\norigin\0branch.topic.merge\nrefs/heads/main";
        static struct input settings = {sizeof upstreams, {0}};
        bool tracking = branch_reply && !strcmp(args[1], "-z") &&
                        !strcmp(args[2], "--get-regexp") && !strstr(args[3], "clean|process");
        memcpy(settings.data, upstreams, sizeof upstreams);
        raw = tracking ? &settings : NULL;
        rc = !tracking;
    } else if (!strcmp(command, "check-ignore")) {
        text = "::\t.\n::\tany-name\n::\tnew.file\n";
        rc = 1; /* Nothing is ignored. */
    }
    else if (!strcmp(command, "for-each-ref") && !strcmp(args[1], "--format"))
        raw = branch_reply;
    else if (!strcmp(command, "ls-files") && filter_reply)
        raw = !strcmp(args[1], "-v") ? &flagged :
              !strcmp(args[1], "--unmerged") ? &nothing :
              /* The tracked paths without a configured filter end in pathspecs. */
              !strncmp(args[last], ":(top,exclude,attr:", 19) ? unselected_reply : &path;
    else if (!strcmp(command, "ls-files") && entry_reply)
        raw = entry_reply;
    else if (!strcmp(command, "check-attr"))
        raw = attribute_reply;
    else if (!strcmp(command, "rev-parse") && !strcmp(args[1], "--show-toplevel"))
        raw = &nothing;
    else if (!strcmp(command, "rev-parse") && revision_reply && args[2] && args[3] && args[4])
        raw = revision_reply; /* Every shorter question gets the replies below. */
    else if (!strcmp(command, "rev-parse"))
        text = !strcmp(args[1], "--is-inside-work-tree") ?
                   access(".git", F_OK) ? "true\n/example/demo\n.\n" :
                                          "true\n/example/demo\n.git\n" :
               !strcmp(args[1], "--show-ref-format") ? "files\n.\n" :
               !strcmp(args[1], "--is-shallow-repository") ? "false\n" : A "\n";
    else if (!strcmp(command, "symbolic-ref"))
        text = "refs/heads/main\n";
    else if (!strcmp(command, "remote"))
        text = "/synthetic.git\n";
    else if (!strcmp(command, "cat-file"))
        text = "commit\n";
    o->warned = false;
    ASAN_UNPOISON_MEMORY_REGION(o->data, sizeof o->data);
    o->len = raw ? raw->len : strlen(text);
    memcpy(o->data, raw ? (const void *)raw->data : (const void *)text, o->len);
    o->data[o->len] = 0;
    /* Make a read past the reply and its sentinel a sanitizer error. */
    ASAN_POISON_MEMORY_REGION(o->data + o->len + 1, sizeof o->data - o->len - 1);
    return rc;
}

int git_run_at(struct output *o, int dirfd, char *const args[])
{
    (void)dirfd;
    return git_run(o, args);
}

/* Split the reply at a random place, as a pipe can. */
int git_stream(struct output *o, int dirfd, char *const args[],
               git_consumer consume, void *context)
{
    int rc = git_run_at(o, dirfd, args);
    size_t first = o->len ? pick(o->len) : 0;
    if ((first && consume(context, o->data, first)) ||
        (o->len > first && consume(context, o->data + first, o->len - first)))
        return -1;
    return rc;
}

/* Take a random number of lines, as a small pipe can. */
int git_feed(struct output *o, int dirfd, char *const args[], const char *lines,
             size_t len, size_t *sent, git_consumer consume, void *context)
{
    REQUIRE_THAT(dirfd == -1 && !strcmp(args[0], "cat-file") && len && lines[len - 1] == '\n');
    size_t width = strcspn(lines, "\n") + 1, count = 1 + pick(len / width);
    *sent = count * width;
    o->warned = false;
    if (batch_reply) {
        size_t first = pick(batch_reply->len + 1);
        const char *data = (const char *)batch_reply->data;
        return consume(context, data, first) ||
               consume(context, data + first, batch_reply->len - first) ? -1 : 0;
    }
    for (size_t i = 0; i < count; i++)
        if (consume(context, lines + i * width, width - 1) ||
            consume(context, " blob 8\nMakefile\n", 17))
            return -1;
    return 0;
}

static bool contains(const struct input *in, const char *needle, size_t n)
{
    for (size_t i = 0; i + n <= in->len; i++)
        if (!memcmp(in->data + i, needle, n))
            return true;
    return false;
}
#define CONTAINS(in, text) contains(in, text, sizeof text - 1)

/* Session history. The checksum is usually repaired to reach the decoder. */
enum { HISTORY_HEADER = 9, COUNT_AT = 8 }; /* Magic, then a one-byte count. */
/* Two records, a full history and one record past the limit. */
static struct input history_seeds[3];
static struct history *history;

static void repair_checksum(struct input *in)
{
    if (in->len < 4)
        return;
    uint32_t hash = 2166136261u;
    for (size_t i = 0; i < in->len - 4; i++)
        hash = (hash ^ in->data[i]) * 16777619u;
    for (unsigned i = 0; i < 4; i++)
        in->data[in->len - 1 - i] = (unsigned char)(hash >> (8 * i));
}

/* Save through the store so that the seeds follow its format. */
static void save_history(struct input *seed, size_t first, size_t count)
{
    char path[4352], root[4224];
    snprintf(path, sizeof path, "%s/sessions.v1", state);
    for (size_t i = first; i < first + count; i++) {
        struct session session = {.saved = 1700000000, .staged = -1, .modified = 2};
        struct save_effect effect;
        snprintf(root, sizeof root, "%s/%zu", work, i);
        REQUIRE_THAT(!mkdir(root, 0700) || access(root, F_OK) == 0);
        strcpy(session.root, root);
        strcpy(session.branch, i ? "topic" : "main");
        strcpy(session.head, i ? A64 : A);
        strcpy(session.note, "synthetic note\nsecond line");
        REQUIRE_THAT(!history_save(&session, false, &effect));
    }
    FILE *file = fopen(path, "rb");
    REQUIRE_THAT(file);
    seed->len = fread(seed->data, 1, INPUT_CAP, file);
    REQUIRE_THAT(seed->len < INPUT_CAP && !fclose(file) && !unlink(path));
}

static void build_history_seeds(void)
{
    save_history(&history_seeds[0], 0, 2);
    save_history(&history_seeds[1], 0, SESSION_LIMIT);
    static struct input extra;
    save_history(&extra, SESSION_LIMIT, 1);
    struct input *over = &history_seeds[2];
    *over = history_seeds[1];
    size_t record = extra.len - HISTORY_HEADER - 4;
    REQUIRE_THAT(over->len + record <= INPUT_CAP);
    memcpy(over->data + over->len - 4, extra.data + HISTORY_HEADER, record);
    over->len += record;
    over->data[COUNT_AT] = SESSION_LIMIT + 1;
    repair_checksum(over);
}

static bool fuzz_history(struct input *in, bool mutated)
{
    char path[4352];
    snprintf(path, sizeof path, "%s/sessions.v1", state);
    unsigned draw = pick(8), which = draw > 1 ? 0 : draw + 1;
    *in = history_seeds[which];
    if (mutated)
        mutate(in);
    if (!mutated || pick(8))
        repair_checksum(in);
    write_file(path, in);
    memset(history, 0x5a, sizeof *history);
    bool loaded = !history_load(history);
    /* Decoding never writes past the records that the count declares. A field
     * overflow inside the array is invisible to the address sanitizer. */
    size_t declared = in->len > COUNT_AT ? in->data[COUNT_AT] : 0;
    if (declared < SESSION_LIMIT)
        for (size_t i = 0; i < 64; i++)
            REQUIRE_THAT(history->items[declared].root[i] == 0x5a);
    if (!mutated && which == 2) {
        REQUIRE_THAT(!loaded);
        return true;
    }
    if (!loaded)
        return false;
    REQUIRE_THAT(history->count <= SESSION_LIMIT);
    for (size_t i = 0; i < history->count; i++) {
        const struct session *s = &history->items[i];
        REQUIRE_THAT(s->root[0] == '/' && memchr(s->root, 0, sizeof s->root));
        REQUIRE_THAT(memchr(s->branch, 0, sizeof s->branch));
        REQUIRE_THAT(memchr(s->head, 0, sizeof s->head));
        REQUIRE_THAT(memchr(s->note, 0, sizeof s->note));
        REQUIRE_THAT(s->saved >= 0 && s->staged >= -1 && s->modified >= -1 &&
                     s->untracked >= -1);
        for (size_t j = 0; j < i; j++)
            REQUIRE_THAT(strcmp(s->root, history->items[j].root));
    }
    return true;
}

#define EIGHT(p) \
    "require " p "0\nrequire " p "1\nrequire " p "2\nrequire " p "3\n" \
    "require " p "4\nrequire " p "5\nrequire " p "6\nrequire " p "7\n"

static const struct seed spec_seeds[] = {
    SEED("jarvis-spec 1\nrequire Makefile\nexecutable tests/run.sh\nforbid *.o\n"),
    SEED("# comment\r\n\r\njarvis-spec 1\r\nrequire src/a b\r\nforbid build\r\n"
         "forbid *.class\r\nrequire last"),
    SEED("jarvis-spec 1\nrequire Makefile\nallow src/*.c\nallow *.h\nallow docs\nforbid *.o\n"),
    /* Exactly the rule limit: one more line must be refused. */
    SEED("jarvis-spec 1\n" EIGHT("a") EIGHT("b") EIGHT("c") EIGHT("d")
         EIGHT("e") EIGHT("f") EIGHT("g") EIGHT("h")),
};

static bool fuzz_spec(struct input *in, bool mutated)
{
    load_seed(in, &spec_seeds[pick(COUNT(spec_seeds))]);
    if (mutated)
        mutate(in);
    write_file(spec_path, in);
    struct rules *rules = malloc(sizeof *rules);
    REQUIRE_THAT(rules);
    bool accepted = !rules_load(rules, spec_path);
    if (accepted) {
        REQUIRE_THAT(rules->count && rules->count <= RULE_LIMIT);
        for (size_t i = 0; i < rules->count; i++) {
            const struct rule *r = &rules->entries[i];
            REQUIRE_THAT(r->path > rules->text && r->path < rules->text + RULE_BYTES);
            REQUIRE_THAT(r->len && r->len <= 4095 && strlen(r->path) == r->len);
            REQUIRE_THAT(*r->path != '/' && r->line && r->kind <= ALLOW);
        }
    }
    free(rules);
    return accepted;
}

/* Project index, read through j find. */
static const struct seed index_seeds[] = {
    SEED("JARVIS-PROJECTS-1\0/synthetic/root\0/synthetic/root/alpha\0"
         "/synthetic/root/group/beta\0\0"),
    SEED("JARVIS-PROJECTS-1\0/synthetic/root\0/synthetic/root\0\0"),
};

static bool fuzz_index(struct input *in, bool mutated)
{
    char path[4352];
    snprintf(path, sizeof path, "%s/projects.v1", state);
    load_seed(in, &index_seeds[pick(COUNT(index_seeds))]);
    if (mutated)
        mutate(in);
    write_file(path, in);
    char find[] = "find", json[] = "--json", query[] = "a";
    char *all[] = {find, json, NULL}, *some[] = {find, query, NULL};
    int rc = projects(2, pick(2) ? all : some);
    REQUIRE_THAT(rc >= 0 && rc <= 2);
    /* A truncated index is never read as a shorter one. */
    REQUIRE_THAT(rc == 2 || (in->len >= 2 && !in->data[in->len - 1] &&
                             !in->data[in->len - 2]));
    return rc != 2;
}

/* ls-tree records, read by the checklist and by receipt --require. */
static const struct seed tree_seeds[] = {
    SEED("040000 tree " B "\ttests\0"
         "100755 blob " B "\ttests/run.sh\0"
         "100644 blob " B "\tMakefile\0"
         "120000 blob " B "\tlink\0"
         "160000 commit " B "\tvendor/lib\0"),
    SEED("100644 blob " B "\tMakefile\0"),
};
static struct rules *checklist;

static bool fuzz_tree(struct input *in, bool mutated)
{
    load_seed(in, &tree_seeds[pick(COUNT(tree_seeds))]);
    if (mutated)
        mutate(in);
    bool unterminated = in->len && in->data[in->len - 1];
    tree_reply = in;
    struct output *out = malloc(sizeof *out);
    REQUIRE_THAT(out);
    struct report report = {.json = true};
    char commit[] = A;
    rules_check(checklist, &report, out, commit, true);
    free(out);
    REQUIRE_THAT(!unterminated || report.code == 2);

    char name[] = "receipt", json[] = "--json", require[] = "--require", path[] = "Makefile";
    char *args[] = {name, json, require, path, NULL};
    static struct input ref;
    static const struct seed advertised = SEED(A "\trefs/heads/main\n");
    load_seed(&ref, &advertised);
    advertisement_reply = &ref;
    int rc = receipt(4, args);
    /* An undeclared submodule is a warning. */
    REQUIRE_THAT(mutated || rc == CONTAINS(in, "160000 commit "));
    REQUIRE_THAT(!unterminated || rc == 2);
    REQUIRE_THAT(rc != 0 || CONTAINS(in, "\tMakefile\0"));
    return report.code != 2;
}

/* A sized listing and the small file that it names, read to find LFS pointers
 * and scripts with a Windows line end. */
static const struct seed pointer_seeds[] = {
    SEED("version https://git-lfs.github.com/spec/v1\noid sha256:" A64 "\nsize 5242880\n"),
    SEED("version https://git-lfs.github.com/spec/v1\next-0-x sha256:" A64 "\n"
         "oid sha256:" A64 "\nsize 0"),
};
static unsigned pointer_rows;

static void count_pointer(struct report *r, enum state state, const char *id, const char *detail)
{
    REQUIRE_THAT(state == SKIPPED && !strcmp(id, "lfs_content"));
    pointer_rows += r->hint && !strcmp(detail, "Makefile");
}

static bool fuzz_pointer(struct input *in, bool mutated)
{
    static struct input listing, blob;
    load_seed(&blob, &pointer_seeds[pick(COUNT(pointer_seeds))]);
    bool content = !mutated || pick(2);
    if (mutated && content)
        mutate(&blob);
    int n = snprintf((char *)listing.data, INPUT_CAP, "100644 blob " B " %7zu\tMakefile",
                     blob.len);
    REQUIRE_THAT(n > 0 && n < INPUT_CAP);
    listing.len = (size_t)n + 1;
    if (!content)
        mutate(&listing);
    *in = content ? blob : listing;
    tree_reply = &listing;
    blob_reply = &blob;
    struct output *out = malloc(sizeof *out);
    REQUIRE_THAT(out);
    struct report found = {.row = count_pointer};
    char commit[] = A, path[] = "Makefile", *paths[] = {path};
    pointer_rows = 0;
    lfs_pointers(&found, out, commit, paths, 1);
    const char *note = NULL;
    script_line_ends(out, commit, paths, &note, 1);
    REQUIRE_THAT(mutated || !note);
    REQUIRE_THAT(!note || strncmp(note, "first line ends", 15) || !memcmp(blob.data, "#!", 2));
    free(out);
    blob_reply = NULL;
    REQUIRE_THAT(!found.code && pointer_rows <= 1 && (mutated || pointer_rows));
    REQUIRE_THAT(!pointer_rows || (blob.len < 1024 && CONTAINS(&blob, "\noid sha256:")));
    return pointer_rows;
}

/* ls-remote records, read by receipt. */
static const struct seed advertisement_seeds[] = {
    SEED(A "\trefs/heads/main\n"),
    SEED(B "\trefs/tags/v1\n" A "\trefs/tags/v1^{}\n"),
    SEED(B "\tHEAD\n" A "\trefs/heads/main\n" B "\trefs/remotes/origin/HEAD\n"),
};

static bool fuzz_advertisement(struct input *in, bool mutated)
{
    unsigned which = pick(COUNT(advertisement_seeds));
    bool tag = which == 1;
    load_seed(in, &advertisement_seeds[which]);
    if (mutated)
        mutate(in);
    advertisement_reply = in;
    static struct input empty;
    tree_reply = &empty;
    char name[] = "receipt", json[] = "--json", option[] = "--tag", value[] = "v1";
    char *branch_args[] = {name, json, NULL}, *tag_args[] = {name, json, option, value, NULL};
    int rc = receipt(tag ? 4 : 2, tag ? tag_args : branch_args);
    REQUIRE_THAT(rc >= 0 && rc <= 2);
    if (rc == 0) {
        REQUIRE_THAT(in->len && in->data[in->len - 1] == '\n');
        REQUIRE_THAT(tag ? CONTAINS(in, "\trefs/tags/v1") :
                           CONTAINS(in, A "\trefs/heads/main\n"));
    }
    return rc != 2;
}

/* "AHEAD BEHIND NAME" records of local branches, read by receipt. */
static const struct seed branch_seeds[] = {
    SEED("0 0 main\n0 2 old\n3 0 other\n0 1 topic\n"),
    SEED("12 0 topic\n"),
    SEED("1 2 topic\n broken\n"),
};

static bool fuzz_branches(struct input *in, bool mutated)
{
    unsigned which = pick(COUNT(branch_seeds));
    load_seed(in, &branch_seeds[which]);
    if (mutated)
        mutate(in);
    static struct input ref, empty;
    static const struct seed advertised = SEED(A "\trefs/heads/main\n");
    load_seed(&ref, &advertised);
    advertisement_reply = &ref;
    tree_reply = &empty;
    branch_reply = in;
    char name[] = "receipt", json[] = "--json";
    char *args[] = {name, json, NULL};
    int rc = receipt(2, args);
    branch_reply = NULL;
    REQUIRE_THAT(rc >= 0 && rc <= 2);
    REQUIRE_THAT(mutated || rc == (which ? 1 : 0));
    REQUIRE_THAT(rc != 1 || CONTAINS(in, " topic"));
    return rc != 2;
}

/* git config -z --list of a .gitmodules file. The same bytes stand in for a
 * git remote -v reply, which has no use for most of them. */
static const struct seed module_seeds[] = {
    SEED("submodule.a.path\na\0submodule.a.url\n../a.git\0"
         "submodule.b.url\n/srv/b\0submodule.b.path\nb\0"),
    SEED("submodule.a.path\na\0submodule.a.url\n./a\0submodule.c.path\na\0core.bare\0"),
    SEED("origin\t/srv/a (fetch)\norigin\t/srv/a (push)\nweb\thost:a (fetch)\nnone\t\n"),
};

static bool fuzz_modules(struct input *in, bool mutated)
{
    unsigned which = pick(COUNT(module_seeds));
    load_seed(in, &module_seeds[which]);
    if (mutated)
        mutate(in);
    struct output *out = malloc(sizeof *out);
    REQUIRE_THAT(out);
    out->len = in->len;
    memcpy(out->data, in->data, in->len);
    out->data[out->len] = 0;
    ASAN_POISON_MEMORY_REGION(out->data + out->len + 1, sizeof out->data - out->len - 1);
    int listed = local_sources_listed(SOURCE_BESIDE, out);
    REQUIRE_THAT(listed >= -1 && listed <= 1);
    REQUIRE_THAT(mutated || listed == (which == 2 ? -1 : 1));
    memcpy(out->data, in->data, in->len);
    struct remotes remotes = {.list = out, .listed = true};
    int several = several_push_addresses(&remotes, "origin");
    REQUIRE_THAT(several == 0 || several == 1);
    REQUIRE_THAT(mutated || !several);
    size_t count;
    unsigned sources = 0;
    struct declaration *found = submodule_declarations(out, &count);
    /* Only a reply that lost its end is refused, like that of git remote -v here. */
    bool cut = in->len && in->data[in->len - 1];
    REQUIRE_THAT(!found == cut);
    for (size_t i = 0; found && i < count; i++) {
        REQUIRE_THAT(!i || strcmp(found[i - 1].path, found[i].path) <= 0);
        REQUIRE_THAT(!found[i].url || *found[i].url);
        sources |= found[i].url ? submodule_source(found[i].url) : 0;
    }
    REQUIRE_THAT(mutated || (which < 2 ? found && count == 2 : !found));
    REQUIRE_THAT(mutated || sources == (which == 0 ? SOURCE_BESIDE | SOURCE_LOCAL :
                                        which == 1 ? SOURCE_LOCAL : 0));
    free(found);
    ASAN_UNPOISON_MEMORY_REGION(out->data, sizeof out->data);
    free(out);
    return count || listed < 0;
}

/* cat-file --batch records for the only link, which is in the root folder. */
static const struct seed batch_seeds[] = {
    SEED(B " blob 8\nMakefile\n"),
    SEED(B " blob 6\na/../b\n"),
    SEED(B " blob 0\n\n"),
    SEED(B " blob 6\na\\..\\b\n"),
    SEED(B " blob 5\na/C:/\n"),
};

static bool fuzz_batch(struct input *in, bool mutated)
{
    static struct input tree;
    static const struct seed listed = SEED("120000 blob " B "\tlink\0");
    load_seed(&tree, &listed);
    load_seed(in, &batch_seeds[pick(COUNT(batch_seeds))]);
    if (mutated)
        mutate(in);
    tree_reply = &tree;
    batch_reply = in;
    struct output *out = malloc(sizeof *out);
    REQUIRE_THAT(out);
    unsigned found = outside_links(out, -1, A);
    free(out);
    batch_reply = NULL;
    REQUIRE_THAT(found <= (LINKS_OUTSIDE | LINKS_UNREAD | LINKS_UNFETCHED));
    REQUIRE_THAT(mutated || !found);
    if (found & LINKS_UNREAD)
        return false;
    /* A usable answer is one whole record for the requested object. */
    REQUIRE_THAT(in->len > 46 && !memcmp(in->data, B " blob ", 46) &&
                 in->data[in->len - 1] == '\n');
    REQUIRE_THAT(!found || CONTAINS(in, "..") || CONTAINS(in, "\n/") || CONTAINS(in, "\n\\") ||
                 CONTAINS(in, ":/") || CONTAINS(in, ":\\"));
    return true;
}

/* Porcelain status records. */
static const struct seed status_seeds[] = {
    SEED("?? new\0MM both\0 M work\0A  added\0"),
    SEED("?? a\nb\0"),
    SEED("UU both\0AA added\0DD gone\0UD theirs\0"),
};

static bool fuzz_status(struct input *in, bool mutated)
{
    load_seed(in, &status_seeds[pick(COUNT(status_seeds))]);
    if (mutated)
        mutate(in);
    status_reply = in;
    struct output *out = malloc(sizeof *out);
    REQUIRE_THAT(out);
    struct session session;
    int rc = scan_changes(&session, out, ".", ".");
    free(out);
    status_reply = NULL;
    if (rc) {
        REQUIRE_THAT(session.staged == -1 && session.modified == -1 &&
                     session.untracked == -1 && session.conflicts == -1);
        return false;
    }
    REQUIRE_THAT(!in->len || !in->data[in->len - 1]);
    for (size_t i = 0; i < in->len;) {
        const char *record = (const char *)in->data + i;
        size_t n = strlen(record);
        REQUIRE_THAT(n >= 4 && record[2] == ' ');
        i += n + 1;
    }
    REQUIRE_THAT(session.staged >= 0 && session.modified >= 0 && session.untracked >= 0);
    /* An unmerged path also counts as staged, modified or both. */
    REQUIRE_THAT(session.conflicts >= 0 &&
                 session.conflicts <= session.staged + session.modified);
    return true;
}

/* Configured filters and fetch refspecs, and the attribute of the only path. */
static const struct seed filter_seeds[] = {
    SEED("filter.lfs.clean\ncat\0remote.origin.fetch\n+refs/heads/*:refs/remotes/origin/*\0"
         "remote.origin.fetch\n^refs/heads/wip\0filter.lfs.process\0filter.my.tool.clean\n\0"),
    SEED("a\0filter\0unspecified\0"),
    SEED("a\0"),
    /* Only plain names are asked for in one query. */
    SEED("filter.lfs.clean\ncat\0"),
};

static bool fuzz_filters(struct input *in, bool mutated)
{
    static struct input config, attribute, unselected;
    struct input *replies[] = {&config, &attribute, &unselected};
    unsigned which = pick(COUNT(replies));
    load_seed(&config, &filter_seeds[which == 2 ? 3 : 0]);
    load_seed(&attribute, &filter_seeds[1]);
    load_seed(&unselected, &filter_seeds[2]);
    load_seed(in, &filter_seeds[which == 2 && pick(2) ? 2 : which]);
    if (mutated)
        mutate(in);
    replies[which] = in;
    filter_reply = replies[0];
    attribute_reply = replies[1];
    unselected_reply = replies[2];
    struct output *out = malloc(sizeof *out);
    REQUIRE_THAT(out);
    struct session session;
    int rc = scan_changes(&session, out, ".", ".");
    free(out);
    filter_reply = attribute_reply = unselected_reply = NULL;
    REQUIRE_THAT(rc == 0 || ((rc == 1 || rc == -1) && session.staged == -1));
    if (rc)
        return false;
    /* An accepted reply is complete and selects no configured filter. */
    static const char start[] = "a\0filter\0";
    size_t n = sizeof start - 1;
    if (which == 2)
        REQUIRE_THAT(in->len == 2 && !memcmp(in->data, "a", 2));
    else if (!which)
        REQUIRE_THAT(in->len && !in->data[in->len - 1]);
    else {
        REQUIRE_THAT(in->len > n && !memcmp(in->data, start, n));
        const char *value = (const char *)in->data + n;
        REQUIRE_THAT(memchr(value, 0, in->len - n) == in->data + in->len - 1);
        REQUIRE_THAT(strcmp(value, "lfs") && strcmp(value, "my.tool") && !strchr(value, '\n'));
    }
    return true;
}

/* Index links, from both listings. Their folders are then examined on disk. */
#define LISTED(path) "160000 " A " 0 " path "\0"
#define RAW(path) ":000000 160000 " B " " A " A\0" path "\0"
static const struct seed link_seeds[] = {
    SEED("100644 " B " 0 .gitmodules\0" LISTED("links/usable") LISTED("links/empty")
         LISTED("absent/link")),
    SEED(LISTED("links/usable") LISTED("links/loose")),
    SEED(RAW("links/usable") ":000000 100644 " B " " A " A\0links/loose\0" RAW("links/loose")
         ":160000 000000 " A " " B " D\0gone\0"),
};

static bool fuzz_links(struct input *in, bool mutated)
{
    static const struct seed folder = SEED("040000 " A " 0 links/\0");
    static struct input collapsed;
    unsigned which = pick(COUNT(link_seeds));
    load_seed(in, &link_seeds[which]);
    load_seed(&collapsed, &folder);
    if (mutated)
        mutate(in);
    links_reply = which == 2 ? &collapsed : in;
    raw_links_reply = in;
    struct output *out = malloc(sizeof *out);
    int fd = open(work, O_RDONLY | O_DIRECTORY);
    REQUIRE_THAT(out && fd >= 0);
    enum submodule_folders result = unusable_submodules(out, pick(2) ? fd : -1, work,
                                                        pick(2));
    /* The same records as unstaged changes. Only a link in the index counts. */
    struct session scanned = {.settings.fold = "core.ignoreCase=false"};
    int changed = modified_submodules(out, fd, work, &scanned);
    REQUIRE_THAT(changed >= -1 && (!in->len || !in->data[in->len - 1] || changed < 0));
    REQUIRE_THAT(mutated || changed == (which == 2 ? 1 : -1));
    close(fd);
    free(out);
    links_reply = raw_links_reply = NULL;
    REQUIRE_THAT(mutated || result == (which ? SUBMODULE_UNUSABLE : SUBMODULES_USABLE));
    REQUIRE_THAT(!in->len || !in->data[in->len - 1] || result == SUBMODULES_UNKNOWN);
    for (size_t i = 0; which < 2 && i < in->len;) {
        const char *record = (const char *)in->data + i;
        size_t n = strnlen(record, in->len - i);
        if (n == sizeof LISTED("links/loose") - 2 && !memcmp(record, LISTED("links/loose"), n))
            REQUIRE_THAT(result != SUBMODULES_USABLE);
        i += n + 1;
    }
    return result != SUBMODULES_UNKNOWN;
}

/* One saved worktree at base, as every scan first reads it. */
static bool fuzz_inspection(struct input *in, bool mutated)
{
    static const struct seed entries = SEED(
        "H 100644 " A " 0\ta\tb\0S 100755 " A " 0\tc\0M 160000 " B " 2\tlib\0");
    static struct input fixed;
    static struct output out;
    static struct inspection found;
    struct session session;
    bool listing = pick(2);
    struct input *revision = listing ? &fixed : in;
    int n = snprintf((char *)revision->data, INPUT_CAP,
                     "true\n%s\n%s/.git\n\n.git/objects\nfiles\n.git\n.git\nfalse\n" A
                     "\nrefs/heads/main\nrefs/remotes/origin/main\n", base, base);
    REQUIRE_THAT(n > 0 && n < INPUT_CAP);
    revision->len = (size_t)n;
    load_seed(listing ? in : &fixed, &entries);
    if (mutated)
        mutate(in);
    revision_reply = revision;
    entry_reply = listing ? in : &fixed;
    int fd = open(base, O_RDONLY | O_DIRECTORY);
    REQUIRE_THAT(fd >= 0);
    int rc = inspect_at_fd(&session, &out, fd, base, &found);
    bool known = found.known, listed = found.listed;
    inspection_close(&found);
    close(fd);
    revision_reply = entry_reply = NULL;
    REQUIRE_THAT(!rc == known);
    if (listing) {
        REQUIRE_THAT(known);
        /* Links are used only from a complete listing. */
        REQUIRE_THAT(!listed || !in->len || !in->data[in->len - 1]);
        return listed;
    }
    if (!known)
        return false;
    size_t lines = 0;
    for (size_t i = 0; i < in->len; i++)
        lines += in->data[i] == '\n';
    REQUIRE_THAT(lines == 12 && in->data[in->len - 1] == '\n' &&
                 !memchr(in->data, 0, in->len) && !memcmp(in->data, "true\n", 5) &&
                 !memcmp(in->data + 5, base, strlen(base)));
    REQUIRE_THAT(valid_oid(session.head) && !strcmp(session.root, base));
    return true;
}

static const struct target {
    const char *name;
    bool (*run)(struct input *in, bool mutated);
} targets[] = {
    {"sessions", fuzz_history},   {"checklist", fuzz_spec},
    {"project-index", fuzz_index}, {"ls-tree", fuzz_tree},
    {"lfs-pointer", fuzz_pointer},
    {"ls-remote", fuzz_advertisement}, {"branches", fuzz_branches},
    {"modules", fuzz_modules}, {"status", fuzz_status},
    {"filters", fuzz_filters},
    {"index-links", fuzz_links}, {"link-targets", fuzz_batch},
    {"inspection", fuzz_inspection},
};

static bool number(const char *text, unsigned long long *value)
{
    char *end;
    *value = strtoull(text, &end, 10);
    return *text >= '0' && *text <= '9' && !*end;
}

static const char *const link_folders[] = {
    "links", "links/empty", "links/loose", "links/usable", "links/usable/.git"
};
static const char *const link_files[] = {"links/loose/file", "links/usable/.git/HEAD"};

static void setup(void)
{
    const char *tmp = getenv("TMPDIR");
    char pattern[4096];
    int n = snprintf(pattern, sizeof pattern, "%s/j-fuzz.XXXXXX", tmp && *tmp ? tmp : "/tmp");
    REQUIRE_THAT(n > 0 && (size_t)n < sizeof pattern && mkdtemp(pattern));
    /* The state walk refuses symbolic links, such as macOS /var. */
    char *real = realpath(pattern, NULL);
    REQUIRE_THAT(real && strlen(real) < sizeof base);
    strcpy(base, real);
    free(real);
    snprintf(work, sizeof work, "%s/work", base);
    snprintf(state, sizeof state, "%s/jarvis", base);
    snprintf(spec_path, sizeof spec_path, "%s/spec", base);
    char marker[4160];
    snprintf(marker, sizeof marker, "%s/.git", base);
    REQUIRE_THAT(!mkdir(marker, 0700) && !mkdir(work, 0700) && !setenv("XDG_STATE_HOME", base, 1));
    char path[4352];
    static const struct input file = {0};
    for (size_t i = 0; i < COUNT(link_folders); i++) {
        snprintf(path, sizeof path, "%s/%s", work, link_folders[i]);
        REQUIRE_THAT(!mkdir(path, 0700));
    }
    for (size_t i = 0; i < COUNT(link_files); i++) {
        snprintf(path, sizeof path, "%s/%s", work, link_files[i]);
        write_file(path, &file);
    }
}

/* Remove only the names this program creates. */
static void teardown(void)
{
    static const char *const files[] = {"sessions.v1", "projects.v1", ".lock"};
    char path[4352];
    for (size_t i = 0; i < COUNT(files); i++) {
        snprintf(path, sizeof path, "%s/%s", state, files[i]);
        unlink(path);
    }
    for (size_t i = 0; i <= SESSION_LIMIT; i++) {
        snprintf(path, sizeof path, "%s/%zu", work, i);
        rmdir(path);
    }
    for (size_t i = 0; i < COUNT(link_files); i++) {
        snprintf(path, sizeof path, "%s/%s", work, link_files[i]);
        unlink(path);
    }
    for (size_t i = COUNT(link_folders); i--;) {
        snprintf(path, sizeof path, "%s/%s", work, link_folders[i]);
        rmdir(path);
    }
    unlink(spec_path);
    rmdir(state);
    rmdir(work);
    snprintf(path, sizeof path, "%s/.git", base);
    rmdir(path);
    rmdir(base);
}

int main(int argc, char **argv)
{
    unsigned long long seed = 1, count = 3000;
    if (argc > 3 || (argc > 1 && !number(argv[1], &seed)) ||
        (argc > 2 && !number(argv[2], &count))) {
        fputs("Usage: j-fuzz [SEED] [INPUTS_PER_TARGET]\n", stderr);
        return 64;
    }
    /* Parsers print reports and errors. Discard both streams and report on
     * descriptor 2, which sanitizers also use. */
    stdout = fopen("/dev/null", "w");
    stderr = fopen("/dev/null", "w");
    if (!stdout || !stderr)
        return 1;
    static const int signals[] = {SIGABRT, SIGALRM};
    for (size_t i = 0; i < COUNT(signals); i++)
        signal(signals[i], stop);
    umask(077);
    setup();
    history = malloc(sizeof *history);
    checklist = malloc(sizeof *checklist);
    REQUIRE_THAT(history && checklist);
    build_history_seeds();
    static const char rules[] =
        "jarvis-spec 1\nrequire Makefile\nexecutable tests/run.sh\n"
        "forbid *.o\nforbid build\nallow src/*.c\nallow *.h\nallow docs\n";
    static struct input in;
    in.len = sizeof rules - 1;
    memcpy(in.data, rules, in.len);
    write_file(spec_path, &in);
    REQUIRE_THAT(!rules_load(checklist, spec_path));

    for (size_t t = 0; t < COUNT(targets); t++) {
        /* Seeds must be accepted, or the mutations test nothing. Enough
         * draws to select each of them. */
        for (unsigned i = 0; i < 64; i++) {
            rng = (i + 1) * 0x9e3779b97f4a7c15u;
            snprintf(where, sizeof where, "%s unmodified seed\n", targets[t].name);
            REQUIRE_THAT(targets[t].run(&in, false));
        }
        unsigned long long accepted = 0;
        for (unsigned long long i = 0; i < count; i++) {
            rng = (seed + 1) * 0x9e3779b97f4a7c15u ^ (i + 1) * 0xbf58476d1ce4e5b9u ^
                  (t + 1) * 0x94d049bb133111ebu;
            rng |= 1;
            snprintf(where, sizeof where, "%s seed %llu input %llu\n",
                     targets[t].name, seed, i);
            alarm(20);
            accepted += targets[t].run(&in, true);
        }
        alarm(0);
        dprintf(STDERR_FILENO, "ok %s: %llu inputs, %llu accepted\n",
                targets[t].name, count, accepted);
    }
    free(history);
    free(checklist);
    teardown();
    return 0;
}
