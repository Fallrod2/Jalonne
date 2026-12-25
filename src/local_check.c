#include "rules.h"
#include "snapshot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char help[] =
    "j spec check FILE [--commit OID] [--json] [--show-paths]\n"
    "Check the last local commit (HEAD) against a reviewed checklist offline.\n"
    "Use a full lowercase commit ID to inspect a specific local revision.\n"
    "Staged and working files are excluded. Use j receipt for a live target.\n"
    "--show-paths explains failed rules and may print private committed names.\n"
    "A hint may explain a failed file, or a forbidden name in other letter case, with\n"
    "accented letters stored in another form or in a subfolder. It changes no result.\n"
    "Exit 0 all rules pass, 1 mismatch, 2 incomplete, 64 invalid usage or file.";

/* Probe only after a failure so that successful checks run no extra command. */
static const char *unresolved(struct report *r, struct output *o)
{
    const char *cause = git_unfinished(o);
    if (cause)
        return cause;
    int probe = GIT(o, "version");
    if (probe) {
        cause = git_unfinished(o);
        return cause ? cause : git_probe_failure(probe);
    }
    /* A bare repository has no worktree but can still be checked. */
    int rc = GIT(o, "rev-parse", "--git-dir");
    if (rc) {
        cause = git_unfinished(o);
        if (cause)
            return cause;
        /* Plain output only, so that JSON members stay as they are. */
        if (!r->json && rc == 128) {
            if (bare_layout_here())
                r->hint = BARE_HINT;
            else if (repository_possible())
                r->hint = folder_gone() ? GONE_HINT : REFUSED_HINT;
        }
        return "Git worktree unavailable";
    }
    return "local commit unavailable";
}

static int inspect_local(struct report *r, const struct rules *rules, const char *id)
{
    char commit[65], after[65];
    struct output *out = malloc(sizeof *out);
    if (r->json)
        printf("{\"schema\":1,\"scope\":\"local_commit\",\"source\":\"%s\",\"checks\":[",
               id ? "explicit" : "HEAD");
    else
        printf("Jalonne | Local checklist (%s, offline)\n", id ? "explicit commit" : "HEAD");

    /* Look for a damaged .git after the commit, so that one damaged meanwhile is
     * noticed. With HEAD, the second lookup below notices one repaired since. */
    bool known = out && resolve_commit(out, id, commit) && !unusable_marker(out, ".");
    int outer = known ? started_in_unusable_submodule(out) : 0;
    known = known && !outer;
    const char *cause = outer < 0 ? git_unfinished(out) : NULL;
    const char *detail = known ? commit : outer > 0 ? OUTER_PROJECT_ONLY :
                         cause ? cause : outer ? "submodule folders unavailable" :
                         out ? unresolved(r, out) : "local commit unavailable";
    check(r, "commit", known ? PASS : UNKNOWN, detail);
    /* An unresolved commit leaves every rule unknown, including exclusions. */
    int gitlink = rules_check(rules, r, out, known ? commit : NULL, true);
    /* The listing already used up one time limit. Do not wait for a second one. */
    if (known && !id && gitlink < 0 && git_last_failure() == GIT_TIMEOUT)
        check(r, "snapshot", UNKNOWN, "HEAD not checked again after a Git timeout");
    else if (known && !id && !resolve_commit(out, NULL, after)) {
        cause = git_unfinished(out);
        check(r, "snapshot", UNKNOWN, cause ? cause : "HEAD changed during inspection");
    } else if (known && !id && strcmp(commit, after))
        check(r, "snapshot", UNKNOWN, "HEAD changed during inspection");
    /* Added after the original rows so that their positions do not move. */
    if (gitlink > 0)
        check(r, "submodules", SKIPPED, "not inspected");
    free(out);

    if (r->json)
        printf("],\"exit_code\":%d}\n", r->code);
    else
        puts("Committed files only. Use j receipt to verify the remote target.");
    return r->code;
}

/* The problem is fixed text. Never repeat input, which can hold a private path. */
static int usage(const char *problem)
{
    fprintf(stderr, "Invalid arguments: %s. See j spec check --help.\n", problem);
    return 64;
}

int local_check(int argc, char **argv)
{
    struct report r = {0};
    const char *file = NULL, *id = NULL;
    if (argc == 1 && !strcmp(argv[0], "--help")) {
        puts(help);
        return 0;
    }
    for (int i = 0; i < argc; i++) {
        const char *arg = argv[i];
        if (!strcmp(arg, "--json")) {
            if (r.json)
                return usage("--json can be used only once");
            r.json = true;
        } else if (!strcmp(arg, "--show-paths")) {
            if (r.show_paths)
                return usage("--show-paths can be used only once");
            r.show_paths = true;
        } else if (!strcmp(arg, "--commit")) {
            if (id)
                return usage("--commit can be used only once");
            if (++i >= argc || !valid_oid(argv[i]))
                return usage("--commit needs a full lowercase commit ID of 40 or 64 "
                             "hexadecimal digits");
            id = argv[i];
        } else if (!strcmp(arg, "--help"))
            return usage("use --help alone");
        else if (!strncmp(arg, "--commit=", sizeof "--commit=" - 1))
            return usage("--commit needs a space before its value, not =");
        else if (*arg == '-')
            return usage("unknown option; write ./NAME for a FILE that starts with -");
        else if (!*arg)
            return usage("FILE is empty");
        else if (file)
            return usage("use only one FILE");
        else
            file = arg;
    }
    if (!file)
        return usage("FILE is missing");
    struct rules *rules = malloc(sizeof *rules);
    if (!rules)
        return 2;
    int code = rules_load(rules, file) ? 64 : inspect_local(&r, rules, id);
    free(rules);
    return code;
}
