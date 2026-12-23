# Development

Build with make. Use make unit for the scripted adapter and make test for all tests. make clean removes the two generated executables. No global installation is needed. Check git status before and after each change.

For a diagnostic build, run make clean followed by make CFLAGS="-O1 -g -Werror -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer" LDFLAGS=tests/sanitizer_options.c test. Both additions make findings fail the suite, as described in [CI](ci.md#checks). Run make clean again before an ordinary build. Test on Debian and macOS before releasing. Avoid machine-specific assumptions about Git hash length and file names.

## Work on one behavior

1. Read [module ownership](architecture.md) and [command contracts](commands.md). Pick a small regression or a [first contribution](community/first-contribution.md).
2. Run `make -B CC=cc CFLAGS="-O2 -g -Werror" test` from the root. Use -B after changing compilers or flags. Run one suite with `python3 -B tests/projects.py ./j` while iterating.
3. For a new command, update the command table, usage text, shell completions, tests and English command guide together. Keep terminal formatting and JSON evidence separate. Check every allocation and subprocess result.
4. Run `make check-format`, the full [test suite](testing.md) and `git diff --check`. Recheck output redaction, offline behavior and failure paths. Explain compatibility decisions in a short document under decisions/.
5. Rebuild the [demo](demo/README.md) for visible changes. Review every generated file. Test [distribution](distribution.md) after committing because archives are intentionally built from HEAD.

## Versioning

VERSION is the single source for the three-part release number and the compiled CLI. Follow [Semantic Versioning](https://semver.org/) with an initial 0.x development series. Use patch increments for fixes and minor increments for new capabilities during this series. Discuss breaking changes, document migrations, and version incompatible JSON schemas independently. Use a reviewed vMAJOR.MINOR.PATCH tag only after the release decision.
