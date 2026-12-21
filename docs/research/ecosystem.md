# What developers need before leaving a worktree

Research snapshot, 21 December 2026. The recommendations below are product hypotheses. See the [command reference](../commands.md) for implemented behavior.

**Lead with one decision. Can I leave this machine and still recover my work?** A directory picker helps people get back to a project. A Git status summary helps them find unfinished work. Jalonne can connect both with a saved next step and evidence about the exact revision visible on an intended remote. A student can use the same flow to check a hand-in.

## Evidence behind the decision

Public posts identify failure modes. They do not measure their prevalence.

| Reported problem | Consequence for design and testing |
| --- | --- |
| A developer switching between laptop and desktop described retrieving forgotten work over SSH in [this Hacker News discussion](https://news.ycombinator.com/item?id=35234246). Someone preparing an OS reinstall needed to check thousands of repositories on [Stack Overflow](https://stackoverflow.com/questions/22735679/list-git-repositories-with-unpushed-changes). | Offer an explicit sweep before leaving. Show which projects were checked and which were inaccessible. Keep file transfers separate. |
| A [Reddit project author](https://www.reddit.com/r/opensource/comments/1luixnf) built a scanner after losing track of work across client projects. [Gita](https://github.com/nosarthur/gita) already combines status with batch operations. | A scan alone is a weak reason to switch tools. Link a flagged project to its session and one safe inspection command. |
| A contributor [sent a PR to the wrong fork target](https://github.com/cli/cli/issues/4923). A [second report](https://github.com/cli/cli/issues/9261) concerns which repository a command displays. | Name the remote and exact ref. Surface conflicting push and fetch destinations. Test fork-like remotes that point at different commits. |
| A [lazygit report](https://github.com/jesseduffield/lazygit/issues/5455) links a slow staging experience on 275,000 files to untracked-file inspection. | Keep multi-project Git scans off the startup path. Bound output and runtime. Label failed scans as incomplete. |
| [zoxide users](https://github.com/ajeetdsouza/zoxide/issues/740) encountered different casing for the same directory. [Atuin users on HN](https://news.ycombinator.com/item?id=39460148) disagree on fuzzy search defaults. | Preserve original path bytes. Prefer an exact name, show enough of the parent path to disambiguate and refuse an ambiguous automatic jump. Test a case-sensitive filesystem and a case-insensitive one. |

## Patterns worth adopting

| Reference | Mechanism and route to adoption | Implication for Jalonne |
| --- | --- | --- |
| [lazygit](https://github.com/jesseduffield/lazygit) | Key-driven Git UI with visible bindings, binary releases and multiple package managers. | Let people explore without memorizing commands. Include Escape, refresh and clean terminal restoration in regression tests. |
| [GitHub CLI](https://github.com/cli/cli) | A provider-specific CLI with a dedicated manual, packaged installs and [structured output](https://cli.github.com/manual/gh_help_formatting) for automation. | Provide a documented JSON contract. If a hosted forge needs special functionality, let an optional adapter reuse that forge's existing authentication. |
| [zoxide](https://github.com/ajeetdsouza/zoxide) and [fzf](https://github.com/junegunn/fzf) | A shell hook learns directory visits. A separate single-binary picker can refine matches. Multiple shells and editor integrations share the same selection mechanism. | Make the binary usable first. Have the shell change directory only after one successful lookup. Keep completion optional and make scripts consume unstyled results. |
| [ghq](https://github.com/x-motemen/ghq) and [gr](https://github.com/mixu/gr) | ghq organizes clones under configured roots and exposes queries. gr combines discovery and tags with command delegation. | Let a cohort keep its existing semester layout. Scan only named roots. Avoid rewriting paths and batch execution. |
| [Worktrunk](https://worktrunk.dev/) and [its FAQ](https://worktrunk.dev/faq/) | Branch-oriented worktree management with shell integration, hooks and explicit commands for moving work. | Distinguish separate worktrees of one repository, including Git files in place of Git directories. Show other checkouts that need inspection. Leave creation and removal to Git. |
| [Gita](https://github.com/nosarthur/gita) and [gitsync](https://github.com/osteele/gitsync) | Gita distributes a multi-repo CLI via Python tooling. gitsync discovers Git and Jujutsu repositories and reports sync status. | Keep the daily executable independent of Python. Compare with existing tools on time to identify missing work and false reassurance. |
| [mise](https://github.com/jdx/mise) | Combines toolchains, tasks and environments with a separate [read-only doctor](https://mise.jdx.dev/cli/doctor.html) supporting JSON. | Make diagnostics useful in a clean shell. Explain missing prerequisites without installing tools or printing the environment. |
| [Atuin](https://github.com/atuinsh/atuin) | Local SQLite history, optional sync and [workspace filters](https://docs.atuin.sh/main/guide/advanced-usage/) make past actions searchable. | Start with deliberate checkpoints. A private note can answer what comes next without retaining commands or source. Measure lookup costs before adding a database. |
| [Starship](https://starship.rs/config/) and [delta](https://github.com/dandavison/delta) | Starship separates scan and command time budgets. Delta plugs into Git as a pager and explains the package name versus executable name. | Keep network checks explicit. Document how to find the correct binary when another tool already owns the short command. Respect narrow terminals and unstyled pipes. |
| [git-cliff](https://github.com/orhun/git-cliff) | Generates configurable release notes from commits and supports [Homebrew installation](https://git-cliff.org/docs/installation/homebrew/). | Keep release tooling outside the runtime. Review generated notes for migrations, breaking changes and corrected behavior before publication. |

### Students and shared lab machines

[CS50's submit50](https://cs50.readthedocs.io/submit50/) sends files through a course-specific Git workflow. A local checklist can complement such a workflow only when the intended revision is known. A receipt should never stand in for official grading. [GitHub's Classroom documentation](https://docs.github.com/en/education/manage-coursework-with-github-classroom) records the service's closure in August 2026. Keep reviewed rules portable across forges. A student should be able to check required paths, modes and exclusions without installing a school-specific client or exposing the assignment.

### Distribution signals

Homebrew provides install data for [fzf](https://formulae.brew.sh/formula/fzf) and [zoxide](https://formulae.brew.sh/formula/zoxide). Package installs, downloads, unique developers and retention measure different things. Test a package manager alongside verified archives and ask pilots where installation failed.

## Choosing the next work

Each dimension runs from 1 to 5. Higher always favors delivery. Complexity and maintenance are scored as ease and low burden. Performance means low expected resource cost. Privacy means minimal exposure. Savings are estimates of avoided manual steps, with no measured minutes implied. Totals have equal weights. A safety or privacy blocker overrides the score.

| Candidate | Utility | Frequency | Savings | Novelty | Adoption ease | Build ease | Low upkeep | Performance | Privacy | Contributor opportunities | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Reviewed rules and synthetic examples | 5 | 4 | 4 | 4 | 4 | 5 | 4 | 5 | 5 | 5 | 45 |
| Explicit discovery and shell jump | 5 | 5 | 5 | 2 | 5 | 4 | 4 | 5 | 4 | 5 | 44 |
| Pre-departure sweep of trusted projects | 5 | 4 | 5 | 4 | 5 | 4 | 4 | 3 | 4 | 5 | 43 |
| Offline diagnostics and installation help | 5 | 2 | 4 | 2 | 5 | 5 | 5 | 5 | 5 | 5 | 43 |
| Dated receipt comparison | 5 | 3 | 4 | 5 | 4 | 3 | 3 | 5 | 4 | 4 | 40 |
| Versioned JSON examples for editors and agents | 4 | 4 | 4 | 3 | 4 | 4 | 4 | 5 | 4 | 4 | 40 |
| Metadata handoff between machines | 4 | 3 | 4 | 4 | 3 | 3 | 3 | 5 | 3 | 4 | 36 |
| Public C library and stable ABI | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 5 | 4 | 3 | 26 |
| Executable plugin system | 3 | 2 | 3 | 2 | 2 | 1 | 1 | 3 | 1 | 5 | 23 |
| Hosted AI summaries | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 1 | 3 | 20 |

**Prioritize a single loop.** Find the right checkout, recover the next step, identify local-only work and verify the submitted revision. Improve existing rules with shareable synthetic examples. Give contributors small, independent areas such as another shell's quoting tests, ambiguous names, stale roots, Git modes and platform-specific diagnostics. Use documented CLI JSON as the first editor and agent interface. An integration must request permission before accessing additional repositories or sending content externally. Wait for multiple concrete consumers before promising an ABI or exposing plugins.

**First experiment.** Receipt now accepts an explicit earlier commit with `--expect` to detect a changed revision. Evaluate demand for comparing targets and checklists separately before adding stored history. Label the observation time. Keep previous evidence separate from current results. Retain neither remote URLs nor source. Test a metadata-only device handoff only after explaining that exported context cannot move uncommitted changes.

## How to challenge the recommendation

Run voluntary walkthroughs using disposable clones. Compare participants' usual tools and Jalonne, alternating task order. Seed duplicate project names, an inaccessible checkout, an untracked required file, an unpushed commit on another branch and a tag moved on the remote. Ask participants to switch projects, decide whether they can leave, then identify the advertised revision. Record time to first correct action, missed risks, false alarms and commands requiring help. A false assurance about a missing submission blocks release of the affected check.

After a week ask which command people repeated unprompted and which they replaced with their own aliases. Accept anonymous counts and optional comments. Avoid collecting paths, screenshots with real assignments, shell histories or private project data. Retire low-value experiments.
