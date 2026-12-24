# 007. Recognize help only in the help position

Treat a lone `-h` like `--help` at the top level, after a command or after a `spec` subcommand. Reuse the existing help handlers so both spellings have the same output and exit status. Replacing every occurrence of `-h` would change data such as the note in `j pause -- -h`.

Previously, `j spec validate -h` tried to open a file named `-h`. It now prints help and returns 0 even if that file is invalid. Scripts validating a checklist with that name must pass `./-h`, just as they use `./--help` for a file named `--help`.
