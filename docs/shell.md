# Optional shell navigation

Use [project discovery](projects.md) to index a trusted workspace. The executable normally prints an absolute path for `j go QUERY`. A process cannot change its parent's working directory, so an optional function performs the final directory change in your current shell.

Make sure the trusted Jalonne executable is on your PATH as `j`. Check for conflicts first with `type -a j`. If another project uses the name, skip the integration or choose which function to load. Keep the current directory and untrusted folders out of your PATH.

## Try it for one session

Run `command j init bash` and `command j completion bash` to inspect the generated scripts. Substitute your shell name as appropriate. These outputs are static. Neither command modifies startup files or queries your project index. Load only the parts you want.

### Bash

Write the output to files you can review, then source them. This avoids `source <(...)`, which the system Bash 3.2 on macOS is reported to accept without defining anything.

    mkdir -p ~/.config/jalonne
    command j init bash > ~/.config/jalonne/init.bash
    command j completion bash > ~/.config/jalonne/completion.bash
    source ~/.config/jalonne/init.bash
    source ~/.config/jalonne/completion.bash

Run `type j` to confirm that it reports a function. The files are copies, so write them again after upgrading Jalonne.

### Zsh

Initialize the completion system first if your framework does not already do so.

    autoload -Uz compinit
    compinit
    source <(command j init zsh)
    source <(command j completion zsh)

### Fish

    command j init fish | source
    command j completion fish | source

## Jump to a project

    j scan ~/dev
    j find parser
    j go "team/parser"
    command j go "team/parser"

After loading the function, a successful unambiguous jump changes directories. A missing, unsafe or ambiguous result leaves the directory alone. The final example bypasses the wrapper and prints the path. Paths are passed as quoted data. Your usual shell hooks may run on directory changes.

In Bash and Zsh, use `$(command j go "team/parser")` to capture the path. With `$(j go "team/parser")`, the function changes directory only in the subshell and prints no path.

In Fish the function changes directory with `cd`, so `cd -` and `prevd` return to where you jumped from. If you define your own `cd`, it runs once for the jump. If it leaves you anywhere but the project, or calls `j go` itself, `builtin cd` finishes the move. Bash and Zsh use `builtin cd`.

Completions suggest command names and common flags. After `j go`, `j find`, `j pause`, `j resume`, `j forget` and `j scan`, and after an option that takes a value, type a dash before Tab to list the flags. Tab on an empty word there does not insert one. In Bash, Tab completes file names after `j spec check`, `j spec validate`, `j receipt --spec` and `j receipt --require`; type a dash first for flags. The three `spec` subcommands are only suggested directly after `j spec`. Bash 3.2, the system Bash on macOS, also falls back to file names for non-file values when the current folder has matches. Fish can fall back to its default file completion, and Zsh offers directories for `j scan` and files for `j spec validate`, `j spec check`, `--spec` and `--require`. Zsh completes both `j receipt --require FILE` and `j receipt --require=FILE`. `--require` names are relative to the repository root, so file suggestions match only from that directory. Completions do not read project names, notes or refs. To keep the integration, add the chosen lines to your own shell startup file after review (for Bash, only the `source` lines). Remove them, delete any generated Bash files and start a fresh shell to undo the change. The project index is separate. Use `j scan --clear` to clear it.
