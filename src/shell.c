#include "shell.h"

#include <stdio.h>
#include <string.h>

/* All output is static. No path, argument or repository data enters these scripts. */
static const char sh_init[] =
    "function j {\n"
    "  if [[ $# == 2 && $1 == go && $2 != -h && $2 != --help ]]; then\n"
    "    local jarvis_dir\n"
    "    jarvis_dir=$(command j go \"$2\") || return $?\n"
    "    [[ $jarvis_dir == /* && $jarvis_dir != *$'\\n'* ]] || return 1\n"
    "    builtin cd -- \"$jarvis_dir\"\n"
    "  else\n"
    "    command j \"$@\"\n"
    "  fi\n"
    "}";

static const char fish_init[] =
    "function j --description 'Jalonne workspace'\n"
    "    if test (count $argv) -eq 2; and test \"$argv[1]\" = go; "
    "and test \"$argv[2]\" != -h; and test \"$argv[2]\" != --help\n"
    "        set -l jarvis_dir (command j go \"$argv[2]\")\n"
    "        or return $status\n"
    "        test (count $jarvis_dir) -eq 1; and string match -q -- '/*' \"$jarvis_dir\"\n"
    "        or return 1\n"
    /* Fish's cd records the history behind cd - and prevd. A user's cd may
       call j again or end elsewhere, so it runs once and arrival is checked.
       The exported local reaches that call and vanishes with this one. */
    "        if not set -q __jalonne_cd\n"
    "            set -lx __jalonne_cd 1\n"
    "            cd \"$jarvis_dir\"\n"
    "        end\n"
    "        test \"$PWD\" = \"$jarvis_dir\"; or builtin cd \"$jarvis_dir\"\n"
    "    else\n"
    "        command j $argv\n"
    "    end\n"
    "end";

/* An argument command expects something other than a flag, so its flags are
   offered only once a dash is typed. */
static const struct {
    const char *name;
    const char *words;
    int argument;
} commands[] = {
    {"dashboard", "-i --interactive --plain --json --help", 0},
    {"pause", "--stdin --keep-note --json --help", 1},
    {"resume", "--project --path --changes --json --help", 1},
    {"recent", "--json --help", 0},
    {"forget", "--project --all --help", 1},
    {"departure", "--project --json --help", 0},
    {"spec", "template validate check --commit --json --show-paths --help", 0},
    {"receipt", "--remote --branch --tag --expect --require --spec --offline --json --help", 0},
    {"scan", "--json --clear --help", 1},
    {"find", "--json --help", 1},
    {"go", "--help", 1},
    {"doctor", "--json --help", 0},
    {"sweep", "--alerts --json --help", 0},
    {"init", "bash zsh fish --help", 0},
    {"completion", "bash zsh fish --help", 0},
    {NULL, NULL, 0}
};

/* Options whose next word is a value that is not a file. */
#define VALUE_OPTIONS "--remote --branch --tag --expect --commit --project"

static void top_level(void)
{
    for (size_t i = 0; commands[i].name; i++)
        printf("%s ", commands[i].name);
    fputs("help -h --help --version --plain --json -i --interactive", stdout);
}

static void completion(const char *shell)
{
    if (!strcmp(shell, "fish")) {
        /* Fish ships an autojump completion for j. Erasing first stops Fish
           from loading that file later and dropping these completions. */
        puts("complete -c j -e");
        fputs("complete -c j -f -n 'test (count (commandline -opc)) -eq 1' -a '", stdout);
        top_level();
        puts("'");
        /* On an empty word, an argument command or a value option gets no flags. */
        for (size_t i = 0; commands[i].name; i++)
            printf("complete -c j -n 'test (count (commandline -opc)) -ge 2; and test (commandline -opc)[2] = %s; and %s' -a '%s -h'\n",
                   commands[i].name,
                   commands[i].argument ? "string length -q -- (commandline -ct)" :
                   "begin; string length -q -- (commandline -ct); or not contains -- (commandline -opc)[-1] "
                   VALUE_OPTIONS " --spec --require; end",
                   commands[i].words);
        /* Project names, notes and refs are not files. */
        puts("complete -c j -f -n 'not string length -q -- (commandline -ct); "
             "and begin; contains -- (commandline -opc)[2] go find pause resume forget; "
             "or contains -- (commandline -opc)[-1] " VALUE_OPTIONS "; end'");
        return;
    }
    int bash = !strcmp(shell, "bash");
    puts("_jarvis_complete() {");
    if (bash)
        puts("  local jarvis_word prefix=\"${COMP_WORDS[COMP_CWORD]-}\"\n"
             "  local -a choices\n  COMPREPLY=()\n  if (( COMP_CWORD == 1 )); then");
    else
        puts("  local -a choices\n  if (( CURRENT == 2 )); then");
    fputs("    choices=(", stdout);
    top_level();
    puts(")\n  else");
    puts(bash ? "    case ${COMP_WORDS[1]} in" : "    case ${words[2]} in");
    for (size_t i = 0; commands[i].name; i++)
        printf("      %s) choices=(%s -h) ;;\n", commands[i].name, commands[i].words);
    puts("    esac\n  fi");
    if (bash)
        /* In file positions leave COMPREPLY empty so Bash completes and quotes
           paths through -o default. A dash still asks for flags. For non-file
           values, compopt disables the fallback on Bash 4 and later. */
        puts("  if (( COMP_CWORD > 1 )) && [[ $prefix != -* ]]; then\n"
             "    case ${COMP_WORDS[1]} in\n"
             "      spec)\n"
             "        if (( COMP_CWORD == 3 )); then\n"
             "          case ${COMP_WORDS[2]} in check|validate) return 0 ;; esac\n"
             "        fi ;;\n"
             "      receipt)\n"
             "        case ${COMP_WORDS[COMP_CWORD-1]} in --spec|--require) return 0 ;; esac ;;\n"
             "    esac\n"
             "  fi\n"
             "  if (( COMP_CWORD > 1 )) && [[ -z $prefix ]]; then\n"
             "    case ${COMP_WORDS[COMP_CWORD-1]} in\n"
             "      --require) return 0 ;;\n"
             "      --remote|--branch|--tag|--expect|--commit|--project)\n"
             "        compopt +o default 2>/dev/null\n"
             "        return 0 ;;\n"
             "    esac\n"
             "    case ${COMP_WORDS[1]} in\n"
             "      scan) return 0 ;;\n"
             "      go|find|pause|resume|forget)\n"
             "        compopt +o default 2>/dev/null\n"
             "        return 0 ;;\n"
             "    esac\n"
             "  fi\n"
             "  for jarvis_word in \"${choices[@]}\"; do\n"
             "    if (( COMP_CWORD > 2 )) && [[ ${COMP_WORDS[1]} == spec && $jarvis_word != -* ]]; then\n"
             "      continue\n"
             "    fi\n"
             "    if [[ $jarvis_word == \"$prefix\"* ]]; then\n"
             "      COMPREPLY+=(\"$jarvis_word\")\n"
             "    fi\n"
             "  done\n"
             "}\ncomplete -o default -F _jarvis_complete j");
    else
        /* Option values take only files; path operands also keep the flags. */
        puts("  local ret=1\n"
             "  if [[ ${words[2]} == receipt && $PREFIX == --require=* ]]; then\n"
             "    IPREFIX+=--require=\n"
             "    PREFIX=${PREFIX#--require=}\n"
             "    _files && ret=0\n"
             "  elif [[ ${words[2]} == receipt &&\n"
             "        (${words[CURRENT-1]} == --spec || ${words[CURRENT-1]} == --require) ]]; then\n"
             "    _files && ret=0\n"
             "  else\n"
             "    if [[ -n ${words[CURRENT]} ||\n"
             "          (${words[2]} != (go|find|pause|resume|forget|scan) &&\n"
             "           ${words[CURRENT-1]} != (--remote|--branch|--tag|--expect|--commit|--project)) ]]; then\n"
             "      compadd -- \"${choices[@]}\" && ret=0\n"
             "    fi\n"
             "    if [[ ${words[2]} == scan ]]; then\n"
             "      _files -/ && ret=0\n"
             "    elif [[ ${words[2]} == spec && ${words[3]} == validate && CURRENT -eq 4 ]]; then\n"
             "      _files && ret=0\n"
             "    elif [[ ${words[2]} == spec && ${words[3]} == check && CURRENT -ge 4 &&\n"
             "            ${words[CURRENT-1]} != --commit ]]; then\n"
             "      _files && ret=0\n"
             "    fi\n"
             "  fi\n"
             "  return $ret\n"
             "}\ncompdef _jarvis_complete j");
}

int shell_command(int argc, char **argv)
{
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "--help"))) {
        puts("j init bash|zsh|fish         Print a shell function that lets j go change directory\n"
             "j completion bash|zsh|fish   Print static completions for the chosen shell\n"
             "Review the output before sourcing. No startup files are modified.\n"
             "Bash:\n"
             "    mkdir -p ~/.config/jalonne\n"
             "    command j init bash > ~/.config/jalonne/init.bash\n"
             "    command j completion bash > ~/.config/jalonne/completion.bash\n"
             "    source ~/.config/jalonne/init.bash\n"
             "    source ~/.config/jalonne/completion.bash\n"
             "Zsh:  source <(command j init zsh)\n"
             "      Run autoload -Uz compinit && compinit before loading Zsh completions.\n"
             "Fish: command j init fish | source");
        return 0;
    }
    if (argc != 2 || (strcmp(argv[1], "bash") && strcmp(argv[1], "zsh") &&
                      strcmp(argv[1], "fish"))) {
        fputs("Choose bash, zsh or fish. See j init --help.\n", stderr);
        return 64;
    }
    if (!strcmp(argv[0], "init"))
        puts(!strcmp(argv[1], "fish") ? fish_init : sh_init);
    else
        completion(argv[1]);
    return 0;
}
