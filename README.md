# Jarvis

Check a submission before leaving the lab. Jarvis compares the current commit with the branch or tag advertised by a configured Git remote. It also checks local work and required files. The school alone can confirm acceptance.

## Build and try

Use a C17 compiler, POSIX, Make, and Git 2.45 or newer. Tests require Python 3.9+. Run `make` and `make test` in the Jarvis checkout. Use the resulting executable by absolute path or add its directory to your PATH.

Inside a trusted assignment clone, try these commands.

    j receipt --remote origin --branch main --require Makefile
    j receipt --tag submission --require src/main.c --json
    j receipt --offline

Check the remote and target with your assignment instructions. An unpushed commit fails the comparison. A disconnected server leaves it unknown. If objects are missing locally, fetch the correct target yourself only after checking its address, then run another receipt. No automatic fetch, build, checkout or upload occurs.

## Reading a receipt

A clean result returns 0. A mismatch or warning returns 1. Incomplete evidence returns 2, even if a separate check failed. Invalid arguments return 64. Use `--json` in scripts and inspect each check. An offline receipt still checks local work, leaving remote state unknown.

Read [commands](docs/commands.md), [configuration](docs/configuration.md), [privacy](docs/privacy.md), [tests](docs/testing.md) and [roadmap](ROADMAP.md). No release, installer or license has been selected.

## Return to a project

Run `j pause "Check invalid inputs"` in a trusted clone. Later use `j recent` and `j resume` to see the last note and whether the branch or commit has changed. [Workspace guide](docs/workspace.md)
