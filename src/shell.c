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

static const struct {
    const char *name;
    const char *words;
} commands[] = {
    {"dashboard", "-i --interactive --plain --json --help"},
    {"pause", "--stdin --keep-note --json --help"},
    {"resume", "--project --path --changes --json --help"},
    {"recent", "--json --help"},
    {"forget", "--project --all --help"},
    {"departure", "--project --json --help"},
    {"spec", "template validate check --commit --json --show-paths --help"},
    {"receipt", "--remote --branch --tag --expect --require --spec --offline --json --help"},
    {"scan", "--json --clear --help"},
    {"find", "--json --help"},
    {"go", "--help"},
    {"doctor", "--json --help"},
    {"sweep", "--json --help"},
    {"init", "bash zsh fish --help"},
    {"completion", "bash zsh fish --help"},
    {NULL, NULL}
};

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
        for (size_t i = 0; commands[i].name; i++)
            printf("complete -c j -n 'test (count (commandline -opc)) -ge 2; and test (commandline -opc)[2] = %s' -a '%s -h'\n",
                   commands[i].name, commands[i].words);
        return;
    }
    int bash = !strcmp(shell, "bash");
    puts("_jarvis_complete() {");
    if (bash)
        puts("  local jarvis_word\n  local -a choices\n  COMPREPLY=()\n  if (( COMP_CWORD == 1 )); then");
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
        puts("  for jarvis_word in \"${choices[@]}\"; do\n"
             "    if [[ $jarvis_word == \"${COMP_WORDS[COMP_CWORD]}\"* ]]; then\n"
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
             "    compadd -- \"${choices[@]}\" && ret=0\n"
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
