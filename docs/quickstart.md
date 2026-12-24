# From checkout to first receipt

Use a trusted checkout. On Linux or macOS, check for a C17 compiler, [GNU Make](distribution.md#install-from-source), Python 3.9+ for tests and Git 2.45+. This walkthrough uses a POSIX shell and a throwaway Git project. It needs no network.

    git --version
    make
    make test
    ./j doctor
    ./j spec validate examples/c.rules

See [Git on Ubuntu LTS and Debian stable](distribution.md#git-on-ubuntu-lts-and-debian-stable) if your Git is older than 2.45.

Doctor may flag missing tracking or an existing Git filter. Read [its checks](doctor.md) before changing any settings. For a permanent install, check `command -v j`, then follow [installation](distribution.md).

## One command, two revisions

Run `make demo-receipt` from the development source tree with Python 3.9+. The target builds `j`, then creates and removes two temporary repositories. It pushes a tag to a local bare repository, adds a Makefile in the next commit and pushes `main`. The working tree is clean.

| Remote target | Revision compared with local HEAD | Required Makefile | Receipt exit |
| --- | --- | --- | --- |
| `submission` tag | Local HEAD is ahead | FAIL | 1 |
| `main` branch | Synchronized | PASS | 0 |

The demo checks both JSON reports and succeeds when it observes this difference. Check the exact ref your recipient expects. Ask about resubmission rules before replacing a published tag. A Git receipt cannot confirm acceptance by another system.

## Try a safe hand-in

Run this block from the Jalonne root. It creates a private temporary directory and runs in a subshell. Use an ordinary shell without Git path overrides. Keep the printed path for manual cleanup.

```sh
(
    set -eu
    J="$PWD/j"
    demo=$(mktemp -d)
    cd "$demo"
    export HOME="$(pwd -P)" XDG_STATE_HOME="$(pwd -P)/state"
    export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
    printf 'Temporary demo directory %s\n' "$HOME"
    git init -q -b main work
    cd work
    touch Makefile
    git add Makefile
    git -c user.name=Demo -c user.email=demo@example.invalid commit -qm start
    git clone -q --bare . ../remote.git
    git remote add origin ../remote.git
    git fetch -q origin
    git branch --set-upstream-to=origin/main
    previous=$(git rev-parse HEAD)
    "$J" receipt --branch main --require Makefile --expect "$previous"
    "$J" pause "Review the new file"
    touch pending
    "$J" sweep || test "$?" -eq 1
    "$J" resume
)
```

The first receipt should match the remote and find Makefile. Sweep should flag one new file and return 1. Resume should show the saved note. You can now remove the printed temporary directory after checking it contains only this fixture.

## Bring the workflow to your projects

With the installed j on PATH, [scan one trusted directory](projects.md), select a checkout and try `j pause`. Go back with [the optional shell function](shell.md). Use `j recent` for session numbers. Review `j sweep` before leaving, then run `j departure` in every project you intend to leave, even if its row says CLEAN. Sweep does not look at stashes, other branches or linked worktrees. In the 0.6.0 development build, `j departure --project NAME` checks a paused project from any directory. These commands do not copy files.

For a live receipt, confirm the destination independently and use the exact branch or tag. Receipt never asks for a password or a new SSH host key, so [prepare your credentials](privacy.md#credentials-for-a-live-receipt) before a deadline. Supply a privately retained full commit ID with `--expect` to detect a changed revision. A different ID tells you what changed, without proving why. If `revision` says ahead, behind or divergent, see the [next step for each case](commands.md#next-step-after-a-failed-comparison). The [command reference](commands.md) explains incomplete reports and exit codes.
