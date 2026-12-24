#define _XOPEN_SOURCE 700
#include "dashboard.h"
#include "departure.h"
#include "doctor.h"
#include "projects.h"
#include "receipt.h"
#include "rules.h"
#include "shell.h"
#include "sweep.h"
#include "workspace.h"
#include <locale.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>

#ifndef JARVIS_VERSION
#define JARVIS_VERSION "development"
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

static int dispatch(int argc, char **argv)
{
    /* Only expand a lone help option. Leave data such as "pause -- -h" intact. */
    if ((argc == 1 || argc == 2 || (argc == 3 && !strcmp(argv[0], "spec"))) &&
        !strcmp(argv[argc - 1], "-h"))
        argv[argc - 1] = "--help";

    size_t count = sizeof commands / sizeof *commands;
    if (!argc || !strcmp(argv[0], "-i") || !strcmp(argv[0], "--interactive") ||
        !strcmp(argv[0], "--plain") || !strcmp(argv[0], "--json"))
        return dashboard(argc, argv);
    if (argc == 1 && !strcmp(argv[0], "--version")) {
        puts("Jalonne " JARVIS_VERSION);
        return 0;
    }
    if (argc == 1 && (!strcmp(argv[0], "--help") || !strcmp(argv[0], "help"))) {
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
        if (argc == 2 && !strcmp(argv[0], "help") && !strcmp(argv[1], "spec")) {
            char *help[] = {"spec", "--help", NULL};
            return c->run(2, help);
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
    if (!setlocale(LC_CTYPE, "C.UTF-8") && !setlocale(LC_CTYPE, "en_US.UTF-8"))
        setlocale(LC_CTYPE, "");
    int result = dispatch(argc - 1, argv + 1);
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : result;
}
