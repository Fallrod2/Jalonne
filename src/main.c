#include "departure.h"
#include "rules.h"
#include "dashboard.h"
#include "receipt.h"
#include "workspace.h"
#include <locale.h>
#include <stdio.h>
#include <string.h>

static void help(void)
{
    puts("Jarvis   /   local developer workspace\n"
         "\n  j                   Show this worktree and saved projects"
         "\n  j -i                Browse recent sessions interactively"
         "\n  j dashboard         Offline dashboard (--plain or --json)"
         "\n  j pause [NOTE]      Save this project and a next step"
         "\n  j resume [N]        Compare a saved session with its worktree"
         "\n  j recent            List saved projects"
         "\n  j forget N|--all    Remove local session metadata"
         "\n  j departure         Review local work before switching devices"
         "\n  j spec              Create or validate a submission checklist"
         "\n  j receipt           Verify a submission (--offline skips network)"
         "\n\nUse j COMMAND --help for options and examples.");
}

static int dispatch(int argc, char **argv)
{
    if (!argc || !strcmp(argv[0], "-i") || !strcmp(argv[0], "--interactive") ||
        !strcmp(argv[0], "--plain") || !strcmp(argv[0], "--json"))
        return dashboard(argc, argv);
    if (!strcmp(argv[0], "dashboard"))
        return dashboard(argc - 1, argv + 1);
    if (!strcmp(argv[0], "--help") || !strcmp(argv[0], "help")) {
        help();
        return 0;
    }
    if (!strcmp(argv[0], "departure"))
        return departure(argc, argv);
    if (!strcmp(argv[0], "spec"))
        return rules_command(argc, argv);
    if (!strcmp(argv[0], "receipt"))
        return receipt(argc, argv);
    if (!strcmp(argv[0], "pause") || !strcmp(argv[0], "resume") ||
        !strcmp(argv[0], "recent") || !strcmp(argv[0], "forget"))
        return workspace(argc, argv);
    fputs("Unknown command. See j --help.\n", stderr);
    return 64;
}

int main(int argc, char **argv)
{
    if (!setlocale(LC_CTYPE, "C.UTF-8"))
        setlocale(LC_CTYPE, "");
    int result = dispatch(argc - 1, argv + 1);
    return fflush(stdout) == EOF || ferror(stdout) ? 2 : result;
}
