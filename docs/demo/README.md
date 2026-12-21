# A local session in 30 seconds

Run `make demo` from a trusted checkout in an interactive terminal with Python 3.9+, Make, a C17 compiler and Git 2.45+. The demo uses an isolated home, creates three local projects and removes them on normal exit. With **shell** selected, press **c** to see what changed since the pause. Press **Esc** to return, **s** to inspect all three projects and **f** to focus on alerts. Press **q** to leave. No changes are made to your own project list.

![Jalonne shows three synthetic projects and a local commit ahead of the cached upstream](terminal.svg)

The **RECENT** row shows that shell was clean at pause. The **NOW** row shows work in progress. Between those two snapshots, a local commit added an empty test case, removed the old case and updated the test list. Pressing **c** shows those three paths. The staged, modified and untracked work stays out of that comparison.

![Committed paths since pause in shell, with one addition, one deletion and one modification](changes.svg)

Play the [recording](jalonne.cast) with an asciicast v2 player. With asciinema installed, run this from the checkout root.

    asciinema play docs/demo/jalonne.cast

| Time | Input | What to look for |
| --- | --- | --- |
| 0 s | `j -i` | Three paused worktrees. The current branch is one commit ahead of its cached upstream. |
| 3 s | Enter | The saved note asks for a test covering an empty redirect. |
| 6 s | Enter | The summary hides the note again. |
| 7 s | c | Compare the saved commit with the current local HEAD. Look for A, D and M under `tests/`. |
| 12 s | Esc | Return to the same selection. |
| 13 s | d | Departure flags staged, modified and untracked work as well as the local commit. |
| 18 s | Enter | Return to the dashboard. |
| 19 s | s | Sweep three paused projects. Shell has edits, lexer matches its cached upstream and allocator has no tracking. |
| 23 s | f | Hide the clean entry. |
| 25 s | j | Select allocator and see why its state is unknown. |
| 27 s | Enter | Reveal its saved next step. |
| 30 s | q | Restore the previous terminal screen. |

![Three local results with a selected worktree and a suggested follow-up](sweep.svg)

The sweep uses a local tracking ref for the upstream comparison. Only a separate live receipt can check the remote revision.

## Record it again

Use a trusted checkout, Python 3.9+, Git 2.45+ and a POSIX host with pseudo-terminal support. The following commands build the executable, record the demo and independently check the generated files.

    make
    python3 -B scripts/demo.py
    python3 -B scripts/demo.py --check

The generator creates three temporary Git repositories and two bare remotes on disk. It isolates Git configuration, state and home directories and allows only local file transport. The projects, commits and note are synthetic. All dashboard screens come from the compiled executable running in a 78×20 pseudo-terminal.

The recording groups terminal output by keypress and uses fixed viewing intervals. It replaces the temporary directory with `/demo` and fixes displayed dates to the fixture clock. Timings are for reading, never benchmarking. The three SVGs render the initial dashboard, committed paths and sweep with a custom terminal frame and color palette. The script works without a player, network, user account or external Python packages.
