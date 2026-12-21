# A local session in 24 seconds

Run `make demo` from a trusted checkout in an interactive terminal with Python 3.9+, Make, a C17 compiler and Git 2.45+. The demo uses an isolated home, creates three local projects and removes them on normal exit. Press **s** to inspect them, then **f** to focus on alerts. Press **q** to leave. No changes are made to your own project list.

![Jalonne shows three synthetic projects and a local commit ahead of the cached upstream](terminal.svg)

Play the [recording](jalonne.cast) with an asciicast v2 player. With asciinema installed, run this from the checkout root.

    asciinema play docs/demo/jalonne.cast

| Time | Input | What to look for |
| --- | --- | --- |
| 0 s | `j -i` | Three paused worktrees. The current branch is one commit ahead of its cached upstream. |
| 3 s | Enter | The saved note asks for a test covering an empty redirect. |
| 6 s | Enter | The summary hides the note again. |
| 7 s | d | Departure flags staged, modified and untracked work as well as the local commit. |
| 12 s | Enter | Return to the dashboard. |
| 13 s | s | Sweep three paused projects. Shell has edits, lexer matches its cached upstream and allocator has no tracking. |
| 17 s | f | Hide the clean entry. |
| 19 s | j | Select allocator and see why its state is unknown. |
| 21 s | Enter | Reveal its saved next step. |
| 24 s | q | Restore the previous terminal screen. |

![Three local results with a selected worktree and a suggested follow-up](sweep.svg)

The branch comparison uses a local tracking ref. Only a separate live receipt can check the remote revision.

## Record it again

Use a trusted checkout, Python 3.9+, Git 2.45+ and a POSIX host with pseudo-terminal support. The following commands build the executable, record the demo and independently check the generated files.

    make
    python3 -B scripts/demo.py
    python3 -B scripts/demo.py --check

The generator creates three temporary Git repositories and two bare remotes on disk. It isolates Git configuration, state and home directories and allows only local file transport. The projects, commits and note are synthetic. All dashboard screens come from the compiled executable running in a 78×20 pseudo-terminal.

The recording groups terminal output by keypress and uses fixed viewing intervals. It replaces the temporary directory with `/demo` and fixes displayed dates to the fixture clock. Timings are for reading, never benchmarking. The two SVGs render the initial dashboard and sweep with a custom terminal frame and color palette. The script works without a player, network, user account or external Python packages.
