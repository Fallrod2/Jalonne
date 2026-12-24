# Contributing to Jalonne

A short report of a confusing receipt, a test on a different terminal, or a correction to the setup guide can prevent someone from losing work. You can help without knowing C.

- **New here?** Try the [first contribution walkthrough](docs/community/first-contribution.md), including small tasks with acceptance checks.
- **Need help?** Read the [command guide](docs/commands.md) and search existing issues. For a new issue, describe your goal and a minimal example in English or French.
- **Sensitive concern?** Follow [security reporting](SECURITY.md) or the [code of conduct](CODE_OF_CONDUCT.md). Keep sensitive details out of issues and pull requests.

## Reproduce the problem

Use a disposable local repository and a synthetic identity. Report the Jalonne version or checkout commit, OS, Git and compiler versions, exact flags, expected result and observed exit code. For a terminal bug, add the screen dimensions, shell and whether SSH or a multiplexer was involved.

Share only the relevant check IDs and statuses. Remove names, real paths, URLs, credentials, notes, commit IDs from private projects and assignment materials. Never upload an actual worktree, session file, complete JSON report or environment dump.

## Prepare a patch

1. Read [AGENTS.md](AGENTS.md) and the [development guide](docs/development.md). Check the roadmap and open discussions before proposing a new command or an incompatible change.
2. Start a focused branch from a clean checkout. Use a C17 compiler, POSIX tools, Make, Git 2.45+ and Python 3.9+. No global installation is needed.
3. For a bug, reproduce it first. Add the smallest test that fails for the right reason. For prose changes, run the commands you describe.
4. Keep ownership and cleanup explicit. Pass Git arguments as arrays. Preserve exit codes, JSON versions, offline operation and private data boundaries. Never run project code in a passive check.
5. Update the relevant English help, tests, documentation and changelog. Include the trade-offs in a decision note if a change affects storage, security or compatibility.

Run these from the project root.

```sh
make
make test
make check-format
git diff --check
git status --short
```

`make -j3 test` runs the test scripts [in parallel](docs/testing.md). A new script gets one line in `TEST_SCRIPTS` in the Makefile.

See the [test guide](docs/testing.md) for diagnostic builds. Note any checks you could not run. Review your staged diff for generated files and sensitive data.

## Ask for review

Open a focused pull request from your fork. Explain who benefits, how to reproduce the change, and what remains uncertain. A draft is welcome for early design questions. Submit only material you can share under the project's license. Leave private course content and solutions out of examples, tests and screenshots.

Reviewers should try the reproduction, check for unwanted writes or network calls and explain which comments block merging. A contributor can ask for clarification or offer an alternative with a test. Keep feedback about the patch. A maintainer can defer changes that add long-term complexity without a demonstrated use case.
