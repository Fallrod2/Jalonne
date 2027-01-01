#define _XOPEN_SOURCE 700
#include <sys/types.h>
#include "dashboard.h"
#include "departure.h"
#include "doctor.h"
#include "git.h"
#include "projects.h"
#include "receipt.h"
#include "rules.h"
#include "shell.h"
#include "sweep.h"
#include "workspace.h"
#include <langinfo.h>
#include <locale.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#ifndef JARVIS_VERSION
#define JARVIS_VERSION "development"
#endif

// The Makefile defines _FILE_OFFSET_BITS=64 before any system header. On
// platforms with 64-bit offsets and inode numbers, 32-bit builds need that
// flag: stat() and its variants return EOVERFLOW when an inode does not fit
// in 32 bits. Saved files use fixed-width fields, so their format is unchanged.
#if defined(__linux__) || defined(__APPLE__) || defined(__FreeBSD__) || defined(__OpenBSD__) || \
    defined(__NetBSD__) || defined(__DragonFly__)
_Static_assert(sizeof(off_t) == 8, "off_t must hold 64 bits; build with the Makefile flag _FILE_OFFSET_BITS=64");
_Static_assert(sizeof(ino_t) == 8, "ino_t must hold 64 bits; build with the Makefile flag _FILE_OFFSET_BITS=64");
#endif

struct command {
    const char *name;
    int (*run)(int, char **);
    const char *usage;
    const char *description;
};

static const struct command commands[] = {
    {"dashboard", dashboard, "dashboard", "Current worktree and paused projects (--plain or --json)"},
    {"scan", projects, "scan ROOT", "Index checkouts under one trusted directory"},
    {"find", projects, "find [QUERY]", "Search project names and paths offline"},
    {"go", projects, "go QUERY", "Resolve one path or jump with shell integration"},
    {"pause", workspace, "pause [NOTE]", "Save a next step, read --stdin or reuse --keep-note"},
    {"recent", workspace, "recent", "List paused projects, newest first"},
    {"resume", workspace, "resume [N]", "Review a saved session or list committed paths with --changes"},
    {"forget", workspace, "forget", "Remove a saved session by number, --project NAME or --all"},
    {"sweep", sweep, "sweep", "Review all paused worktrees offline"},
    {"departure", departure, "departure", "Check local work here or in a paused project"},
    {"receipt", receipt, "receipt", "Verify a remote revision (--offline skips network)"},
    {"spec", rules_command, "spec", "Create, validate or check rules on a local commit"},
    {"doctor", doctor, "doctor", "Diagnose local Git and storage issues"},
    {"init", shell_command, "init SHELL", "Print a shell function for directory changes"},
    {"completion", shell_command, "completion SHELL", "Print Bash, Zsh or Fish completions"}
};

/* Help, version and shell startup output never run Git. Leave them usable. */
static int configure(int argc, char **argv)
{
    static const char *const offline[] = {"--version", "--help", "help", "init", "completion"};
    for (size_t i = 0; argc && i < sizeof offline / sizeof *offline; i++)
        if (!strcmp(argv[0], offline[i]))
            return 0;
    /* After --, as in j pause -- --help, the last argument is data. */
    bool help = argc && !strcmp(argv[argc - 1], "--help") &&
                (argc == 1 || strcmp(argv[argc - 2], "--"));
    if (help || !git_set_limit(getenv("JALONNE_GIT_TIMEOUT")))
        return 0;
    fputs("JALONNE_GIT_TIMEOUT must be a whole number of seconds from 1 to 600.\n", stderr);
    return 64;
}

static int dispatch(int argc, char **argv)
{
    /* Only expand a lone help option. Leave data such as "pause -- -h" intact. */
    if ((argc == 1 || argc == 2 || (argc == 3 && !strcmp(argv[0], "spec"))) &&
        !strcmp(argv[argc - 1], "-h"))
        argv[argc - 1] = "--help";
    int invalid = configure(argc, argv);
    if (invalid)
        return invalid;

    size_t count = sizeof commands / sizeof *commands;
    if (!argc || !strcmp(argv[0], "-i") || !strcmp(argv[0], "--interactive") ||
        !strcmp(argv[0], "--plain") || !strcmp(argv[0], "--json"))
        return dashboard(argc, argv);
    if (argc == 1 && !strcmp(argv[0], "--version")) {
        puts("Jalonne " JARVIS_VERSION);
        return 0;
    }
    if (argc == 1 && (!strcmp(argv[0], "--help") || !strcmp(argv[0], "help"))) {
        /* scripts/local-install.sh looks for the start of this line in the program. */
        puts("Jalonne " JARVIS_VERSION "   /   local developer workspace\n"
             "\n  j                   Show the dashboard"
             "\n  j -i                Browse saved sessions interactively");
        for (size_t i = 0; i < count; i++)
            printf("  j %-17s %s\n", commands[i].usage, commands[i].description);
        puts("\nUse j COMMAND -h or j COMMAND --help for options and examples.");
        return 0;
    }
    for (size_t i = 0; i < count; i++) {
        const struct command *c = &commands[i];
        if (!strcmp(c->name, argv[0])) {
            int skip = c->run == dashboard;
            return c->run(argc - skip, argv + skip);
        }
        if (argc == 3 && !strcmp(argv[0], "help") && !strcmp(argv[1], "spec") &&
            c->run == rules_command) {
            char *help[] = {argv[1], argv[2], "--help", NULL};
            return c->run(3, help);
        }
        if (argc == 2 && !strcmp(argv[0], "help") && !strcmp(c->name, argv[1])) {
            char *help[] = {argv[1], "--help", NULL};
            int skip = c->run == dashboard;
            return c->run(2 - skip, help + skip);
        }
    }
    fputs("Unknown command or invalid arguments. See j --help.\n", stderr);
    return 64;
}

int main(int argc, char **argv)
{
    struct sigaction action = {.sa_handler = SIG_IGN};
    if (sigemptyset(&action.sa_mask) ||
        sigaction(SIGPIPE, &action, NULL) ||
        sigaction(SIGXFSZ, &action, NULL))
        return 2;
    /* Decorative glyphs follow the requested terminal codeset. Keep UTF-8
     * internally for inspecting path names, even in an ASCII locale. */
    const char *locale = getenv("LC_ALL");
    if (!locale || !*locale)
        locale = getenv("LC_CTYPE");
    if (!locale || !*locale)
        locale = getenv("LANG");
    if (locale && *locale && setlocale(LC_CTYPE, "")) {
        const char *codeset = nl_langinfo(CODESET);
        dashboard_set_utf8(!strcasecmp(codeset, "UTF-8") || !strcasecmp(codeset, "UTF8"));
    }
    if (!setlocale(LC_CTYPE, "C.UTF-8") && !setlocale(LC_CTYPE, "en_US.UTF-8"))
        setlocale(LC_CTYPE, "");
    int result = argc < 1 ? dispatch(0, argv) : dispatch(argc - 1, argv + 1);
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : result;
}
