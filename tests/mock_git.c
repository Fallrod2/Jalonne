#include "../src/git.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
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

bool git_missing(void)
{
    return false;
}

#define A "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
#define B "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
#define SAME(x) (!strcmp(scenario,x))
int git_version(struct output *out)
{
    (void)out;
    return -1;
}

/* Name the missing reply: an abort alone does not lead back to this file. */
static _Noreturn void unscripted(char *const args[])
{
    const char *scenario = getenv("SCENARIO");
    fputs("tests/mock_git.c: no scripted reply for: git", stderr);
    for (size_t i = 0; args[i]; i++)
        fprintf(stderr, " %s", args[i]);
    fprintf(stderr, "\nscenario: %s\n", scenario ? scenario : "SCENARIO is not set");
    abort();
}

int git_run(struct output *o, char *const args[])
{
    const char *scenario = getenv("SCENARIO");
    if (!scenario) unscripted(args);
    o->warned = false;
    while (*args[0] == '-')
        args += !strncmp(args[0], "--", 2) ? 1 : 2;
    const char *cmd = args[0];
    const char *v = "";
    if (!strncmp(scenario, "local-", 6) && strcmp(cmd, "rev-parse") && strcmp(cmd, "ls-tree"))
        unscripted(args);
    if (!strcmp(cmd,"version")) return 0;
    if (!strcmp(cmd,"rev-parse")) {
        static int heads;
        if (!strcmp(args[1],"--absolute-git-dir")) v=access(".git",F_OK)?".\n":".git\n";
        else if (!strcmp(args[1],"--show-ref-format")) v="files\n.\n";
        else if (args[2] && !strcmp(args[2],"--show-cdup")) v="true\n\n";
        else if (SAME("local-moved") && heads++) v=B "\n";
        else if (!strcmp(args[1],"--is-inside-work-tree")) /* The directory must exist. */
            v=access(".git",F_OK) ? "true\n/example/demo\n.\n" : "true\n/example/demo\n.git\n";
        else if (!strcmp(args[1],"--is-shallow-repository")) v=SAME("shallow")?"true\n":"false\n";
        else if (SAME("unborn")) return 128;
        else v=A "\n";
    } else if (!strcmp(cmd,"config")) {
        if (strncmp(scenario,"filter",6) || strcmp(args[1],"-z") || !strstr(args[3],"clean|process"))
            return 1;
        static const char keys[] = "remote.origin.fetch\n+a:b\0filter.fixture.clean\nx";
        memcpy(o->data,keys,sizeof keys);
        o->len=sizeof keys;
        return 0;
    } else if (!strcmp(cmd,"check-attr")) {
        static const char selected[] = "a\0filter\0fixture";
        memcpy(o->data,selected,sizeof selected);
        o->len=sizeof selected;
        return 0;
    } else if (!strcmp(cmd,"ls-files") && !strcmp(args[1],"--unmerged")) {
        if (SAME("filter-conflict")) {
            const char records[] = "100644 " A " 2\tg\0" "100644 " B " 3\tg\0";
            memcpy(o->data,records,sizeof records);
            o->len=sizeof records-1;
            return 0;
        }
    } else if (!strcmp(cmd,"status")) {
        /* Each bad record follows a valid one, so partial counts would show. */
        static const struct { const char *name, *data; size_t len; } bad[] = {
#define BAD(name, data) {name, "?? ok\0" data, sizeof("?? ok\0" data) - 1}
            BAD("status-unterminated", "?? a"),
            BAD("status-short", "?? \0?? b\0"),
            BAD("status-separator", "??xa\0"),
#undef BAD
        };
        for (size_t i = 0; i < sizeof bad / sizeof *bad; i++)
            if (SAME(bad[i].name)) {
                memcpy(o->data, bad[i].data, bad[i].len);
                o->data[bad[i].len] = 0;
                o->len = bad[i].len;
                return 0;
            }
        if (SAME("dirty")) {
            const char records[] = "?? a\nb\0MM c\0";
            memcpy(o->data,records,sizeof records);
            o->len=sizeof records-1;
            return 0;
        }
    } else if (!strcmp(cmd,"ls-files")) {
        if (SAME("no-flags")) return -1; /* For example, a timeout. */
        if (!strcmp(args[1],"-z") && !strcmp(args[2],"--sparse")) v=""; /* No submodule. */
        else if (!strncmp(scenario,"filter",6)) {
            /* Its only path selects the filter, so none is left without it. */
            v="a";
            for (size_t i = 1; args[i]; i++)
                if (strstr(args[i], "attr:filter=")) v="";
        }
        else if (SAME("assumed")) v="h a";
        else if (SAME("absent-flag")) v="S a";
        else if (SAME("bad-flags")) v="H";
        else if (SAME("cut-flags")) {
            /* Exit 0 without the final NUL. */
            memcpy(o->data,"H a",3);
            o->len=3;
            return 0;
        }
    } else if (!strcmp(cmd,"diff-files")) v=""; /* No submodule changed. */
    else if (!strcmp(cmd,"symbolic-ref")) {
        static int calls;
        if (SAME("detach")) return 1;
        v = SAME("switched") && calls++ ? "refs/heads/other\n" : "refs/heads/main\n";
    } else if (!strcmp(cmd,"check-ref-format") || !strcmp(cmd,"show-ref")) return 0;
    else if (!strcmp(cmd,"check-ignore")) {
        if (SAME("ignore-unknown")) return 128;
        strcpy(o->data,SAME("ignore-cut") ? "::\t.\n" :
               "::\t.\n::\tany-name\n::\tnew.file\n");
        o->len=strlen(o->data);
        return 1;
    }
    else if (!strcmp(cmd,"for-each-ref") || !strcmp(cmd,"log") || !strcmp(cmd,"rev-list")) v="";
    else if (!strcmp(cmd,"remote")) {
        if (SAME("none")) return 2;
        v = !strcmp(args[1], "-v") ? "origin\t/synthetic.git (fetch)\norigin\t/synthetic.git (push)\n" :
                                    "/synthetic.git\n";
    } else if (!strcmp(cmd,"ls-remote")) {
        if (SAME("unavailable")) return 128;
        if (SAME("missing")) return 2;
        if (SAME("tag")) v=B "\trefs/tags/v1\n" A "\trefs/tags/v1^{}\n";
        else if (SAME("ahead")||SAME("behind")||SAME("diverge")||SAME("shallow")||SAME("absent"))
            v=B "\trefs/heads/main\n";
        else v=A "\tHEAD\n" A "\trefs/heads/main\n";
    } else if (!strcmp(cmd,"cat-file")) {
        if (SAME("absent")) return 128;
        v="commit\n";
    } else if (!strcmp(cmd,"merge-base")) {
        if ((SAME("ahead")&&!strcmp(args[2],B))||(SAME("behind")&&!strcmp(args[2],A))) return 0;
        return 1;
    } else if (!strcmp(cmd,"ls-tree")) {
        if (!strncmp(scenario, "local-", 6)) {
            if (strcmp(args[5], A)) unscripted(args);
            if (SAME("local-corrupt")) v="100644 blob bad\tMakefile";
            else v="100644 blob " B "\tMakefile";
        } else if (args[5] && !strcmp(args[5],"Makefile")) v="100644 blob " B "\tMakefile";
    } else unscripted(args);
    strcpy(o->data,v);
    o->len = strlen(v) + ((!strcmp(cmd, "ls-tree") || !strcmp(cmd, "ls-files")) && *v);
    return 0;
}

int git_run_at(struct output *o, int dirfd, char *const args[])
{
    (void)dirfd;
    return git_run(o, args);
}

/* Deliver one byte at a time so that every record is split across reads. */
int git_stream(struct output *o, int dirfd, char *const args[],
               git_consumer consume, void *context)
{
    int rc = git_run_at(o, dirfd, args);
    for (size_t i = 0; i < o->len; i++)
        if (consume(context, o->data + i, 1))
            return -1;
    return rc;
}

/* No scenario lists a symbolic link, so nothing is ever fed to Git. */
int git_feed(struct output *o, int dirfd, char *const args[], const char *lines,
             size_t len, size_t *sent, git_consumer consume, void *context)
{
    (void)o, (void)dirfd, (void)lines, (void)len, (void)sent;
    (void)consume, (void)context;
    unscripted(args);
}
