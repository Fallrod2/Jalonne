# Jarvis

Open `j` to see your current Git worktree, recently paused projects and a suggested next step. Use `j -i` to browse with the arrow keys, Enter to view a note and q to leave. Both views work offline.

    JARVIS   /   OFFLINE                                       2026-12-21 17:20
    ---------------------------------------------------------------------------
    NOW       compiler  /  main
              a62b842c3   1 staged   2 modified   0 new
    CACHED    1 ahead   0 behind

    RECENT    1-2 of 2   saved locally
       1   compiler             main                 edits    12-21 17:02
       2   allocator            alignment            clean    12-20 11:15

    NEXT      git status --short
    ---------------------------------------------------------------------------

The example uses synthetic projects. Cached counts can be stale. Check a submission before leaving the lab. Jarvis compares the current commit with the branch or tag advertised by a configured Git remote. It also checks local work and required files. The school alone can confirm acceptance.

## Build and try

Use a C17 compiler, POSIX, Make, and Git 2.45 or newer. Tests require Python 3.9+. Run `make` and `make test` in the Jarvis checkout. Use the resulting executable by absolute path or add its directory to your PATH.

    make
    ./j
    ./j -i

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

## Before switching machines

Run `j departure` or press **d** in the interactive dashboard. This checks the current repository, including other branches, stashes and linked worktrees. It cannot transfer files or confirm what is on another machine. [Departure guide](docs/departure.md)

## Before submitting

Use `j spec template` to preview a checklist. Save a reviewed copy outside your repository and replace the example rules with your assignment requirements.

    j spec validate ~/handin.rules
    j receipt --branch main --spec ~/handin.rules

Required files, executable bits and forbidden paths are checked in the advertised revision without running any assignment code. [Rule format and limits](docs/rules.md)
