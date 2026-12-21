# Optional shell navigation

Use [project discovery](projects.md) to index a trusted workspace. The executable normally prints an absolute path for `j go QUERY`. A process cannot change its parent's working directory, so an optional function performs the final directory change in your current shell.

Make sure the trusted Jalonne executable is on your PATH as `j`. Check for conflicts first with `type -a j`. If another project uses the name, skip the integration or choose which function to load. Keep the current directory and untrusted folders out of your PATH.

## Try it for one session

Run `command j init bash` and `command j completion bash` to inspect the generated scripts. Substitute your shell name as appropriate. These outputs are static. Neither command modifies startup files or queries your project index. Load only the parts you want.

### Bash

    source <(command j init bash)
    source <(command j completion bash)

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

Completions suggest command names and common flags. They do not read project names, notes or refs. To keep the integration, add the chosen lines to your own shell startup file after review. Remove them and start a fresh shell to undo the change. The project index is separate. Use `j scan --clear` to clear it.
