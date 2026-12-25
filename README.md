# Jalonne

**Before you close your laptop, see what is still local. When you return, pick up where you left off.**

Jalonne is a small C17 terminal tool for developers and students who move between Git projects and machines. Find the right checkout, recover your next step and spot local changes before you leave. When a deadline matters, check the exact revision a Git server advertises.

[Homebrew](docs/distribution.md#homebrew) · [Download v0.9.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.9.0) · [Quickstart](docs/quickstart.md) · [Français](docs/fr/README.md) · [Commands](docs/commands.md) · [Replay the demo](docs/demo/README.md) · [Contribute](CONTRIBUTING.md)

![Review three paused projects with local edits, a matching cached upstream and missing tracking](docs/demo/sweep.svg)

## Try it locally

From a trusted checkout on Linux or macOS, use [GNU Make](docs/distribution.md#install-from-source), a C17 compiler and Git 2.45+. The test suite also needs Python 3.9+.

```sh
make
./j
./j -i
```

**A clean checkout, a successful push and a missing Makefile?** Run `make demo-receipt` with Python 3.9+ in a source checkout. Compare a submission tag with the newer `main` branch in a disposable local remote. [See the expected results](docs/quickstart.md#one-command-two-revisions).

**Try it with sample projects.** Run `make demo` in a terminal, press **c** to see [what changed since the pause](docs/demo/changes.svg), then **Esc** to return. Press **s** to review three disposable worktrees, then **f** to show only alerts. Open a note with **Enter**. Press **q** to quit and discard the demo. This works without an install or a network.

In your own trusted worktrees, use the arrow keys to browse, **Enter** for a note, **d** to inspect the current repository and **q** to quit. Use `./j --plain` over a small SSH terminal. Run `make test` before installing. Check for an existing `j` command, then run `make install` for `~/.local/bin/j` without sudo. See [verified archives, updates and removal](docs/distribution.md). On an Intel Mac, build from source: there is no native archive for it.

## One day with Jalonne

| When | Run | What you learn |
| --- | --- | --- |
| Starting on a new machine | `j doctor` | Which local prerequisites need attention |
| Finding a checkout | `j scan ~/dev` then `j find api` | Matching projects in one private index |
| Switching tasks | `j go team/api` | The path to use, or a directory jump with [shell integration](docs/shell.md) |
| Taking a break | `j pause "Test an empty response"` | A saved branch, commit and next action |
| Returning | `j resume` | What changed since the pause |
| Packing up | `j sweep` | Which paused projects have edits, changed revisions or uncertain tracking |
| Checking this repository | `j departure` | Local branches, stashes, conflicts and linked worktrees that deserve a look |

These commands work offline. No daemon, account, AI service or telemetry. Cached upstreams can be stale. Notes and paths stay in [unencrypted private files](docs/privacy.md). Only use Git checks in trusted clones.

### What’s new in 0.9.0

`j receipt` says when your [tag stayed behind](docs/commands.md) your last commits, and when a script that your rules require as `executable` was saved on Windows and [may not start](docs/rules.md#scripts-with-windows-line-ends) on Linux or macOS. `j departure` tells how to end the alert for [tags already on the server](docs/departure.md#tags-that-are-already-on-the-server) and for a [pull request that you only reviewed](docs/departure.md#branches-that-follow-a-pull-or-merge-request), also in JSON. An unused Git LFS setup no longer makes `j doctor` warn.

Read the [changes and upgrade notes](CHANGELOG.md) before you update a script. The Homebrew formula moves to a new release in a separate step after publication, so check `j --version`.

### Work on a paused project from any folder

Check or remove one project saved with `j pause`. Here its folder is named `api`.

```sh
j departure --project api
j forget --project api
```

The first command [checks that project](docs/departure.md) without changing directory. The second [removes its saved session and note](docs/workspace.md#forget-one-saved-session). Your files stay in place. If the name starts with a dash, write `--project=-lab`. In `j -i`, press **c** to see the paths changed in commits since the pause.

### Compare committed paths

See which paths differ between the commit saved by `j pause` and the current local HEAD. After making or pulling commits, run either command from any directory.

```sh
j resume --changes
j resume --project api --changes --json
```

The [comparison](docs/workspace.md#compare-committed-paths) stays offline and omits the note and file contents. A rename appears as a deletion and an addition. Uncommitted edits stay out of this list. Use plain `j resume` to see the current counts and your note.

### Check a local commit

Check the last commit against a [reviewed checklist](docs/rules.md#check-a-local-commit) before you push. A pass covers [only the listed rules](docs/rules.md#what-a-pass-does-not-tell). Try this offline in a trusted Git checkout of Jalonne after running `make`.

```sh
./j spec check examples/jalonne.rules
```

Each result points to a line in the checklist. A newly staged file stays missing until you commit it. Use `--commit OID` for a specific local commit or `--json` for [structured results](docs/specifications/local-check.md). Use a live receipt to check what reached the server.

## Verify a hand-in or release

Confirm the remote and target with the project owner. In that checkout, run one of the following.

```sh
j receipt --remote origin --branch main --require Makefile
j receipt --remote origin --tag submission --spec "$HOME/handin.rules" --json
j receipt --remote origin --tag submission --expect "$PREVIOUS_COMMIT"
```

A live receipt queries the advertised ref and tests [reviewed rules](docs/rules.md) against that revision using local Git objects. Supply a previous full commit ID to catch a changed target, even after updating your checkout. Jalonne never builds the inspected project or pushes changes. Only the receiving service can confirm acceptance.

For a receipt, **0** means no reported issue, **1** means a warning or failure, **2** means incomplete evidence or an output error and **64** means invalid use. Read every check. An incomplete result can include failures. Use `j receipt --offline` to skip the live query.

## Explore or contribute

- [Configuration](docs/configuration.md), [JSON receipt contract](docs/specifications/receipt.md) and [example rules](examples/c.rules)
- [Open starter issues](https://github.com/Fallrod2/Jalonne/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) · [First contribution](docs/community/first-contribution.md), [development](docs/development.md), [architecture](docs/architecture.md) and [tests](docs/testing.md)
- [Roadmap](ROADMAP.md), [research](docs/research/ecosystem.md), [measurements](docs/audit/performance.md) and [changelog](CHANGELOG.md)
- [Security](SECURITY.md), [conduct](CODE_OF_CONDUCT.md) and [MIT license](LICENSE)

Jalonne is an independent project. The terminal recording uses disposable Git repositories and synthetic data.
