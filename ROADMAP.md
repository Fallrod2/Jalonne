# Jalonne roadmap

Help someone return to work and decide what needs attention before leaving a machine. A misleading success near a deadline blocks the affected feature. The [research and prioritization matrix](docs/research/ecosystem.md) explains the choices and what could change them.

## Shipped in [0.9.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.9.0)

- Notice a tag left behind and a script with Windows line ends before the hand-in.
- Give the next step in receipt and in the JSON of departure.
- Keep a check consistent when branches, tags or commits change while it runs.

## Shipped in [0.8.1](https://github.com/Fallrod2/Jalonne/releases/tag/v0.8.1)

- Take the remote of a named branch or tag from your settings, or ask when several could apply.
- Warn when a surrounding repository hides a whole project.
- Cover submodule commits recorded by other local branches.

## Shipped in [0.8.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.8.0)

- Stop trusting cached branches that the fetch settings no longer update.
- Name the command that ends an alert in shallow, single-branch, partial and mirror clones.
- Explain each cause in the interactive sweep.

## Shipped in [0.7.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.7.0)

- Warn when the project records a submodule commit that is on no cached remote branch.
- Name a Git call that timed out or was killed instead of guessing a cause.

## Shipped in [0.6.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.6.0)

- Check one paused project from any folder, and remove its saved session by name without reopening the worktree.
- Page through the paths changed in commits since a pause from the dashboard.
- Warn about more hand-in mistakes, and report unreadable or damaged Git data as incomplete instead of clean.
- Give scripts stable JSON error codes and causes for incomplete sweep rows.

## Shipped in [0.5.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.5.0)

- Show the paths that differ between the paused commit and the current local commit.
- Keep the comparison separate from saved notes, working changes and live server checks.

## Shipped in [0.4.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.4.0)

- Check a local commit against the same reviewed rules used for a live receipt.
- Locate each result by line and let scripts distinguish local evidence from server verification.

## Shipped in [0.3.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.3.0)

- Reopen a paused project by exact name or path suffix and refuse ambiguous choices.
- Refresh a snapshot while keeping its note, or read a bounded note from a pipe.
- Locate malformed checklist rules by physical line without printing user input.

## Shipped in [0.2.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.2.0)

- Find a checkout with one local scan, fuzzy search and optional shell navigation.
- Save the next action, resume work and browse sessions in the offline dashboard.
- Sweep paused projects and inspect branches, stashes, conflicts and linked worktrees in one repository.
- Compare a live Git target against the local commit, a prior expected revision and reviewed file rules.
- Diagnose the setup, install without elevated privileges and reproduce the terminal demo.

## Before each release

1. Recheck ownership, history, private reporting and hosting controls. Review [security boundaries](docs/audit/security.md) and [distribution](docs/distribution.md).
2. Run the [CI matrix](docs/ci.md), verify native installations and disclose precisely which targets passed. Publish with the [release sequence](docs/distribution.md#release-sequence), which records the selected checksums in a commit signed by GitHub. Verify the formula after the exact source archive is available.
3. Rehearse the [quickstart](docs/quickstart.md) in a clean environment. Check screen restoration, small SSH terminals and ambiguous project names. Resolve any false indications of safe work before wider use.

## First four weeks after launch

| Week | Experiment | Evidence to keep with permission |
| --- | --- | --- |
| 1 | Student walkthrough with a changed tag, an untracked file and an unpushed commit | Correct decisions, false assurances, commands needing explanation |
| 2 | Second school, Linux and remote-shell setup | Installation success by platform, name collisions, narrow terminal issues |
| 3 | Independent Git and C review, plus a few [starter tasks](docs/community/first-contribution.md) with reviewers | Reproducible regressions, time to useful review, contributor feedback |
| 4 | Ask what people repeated a week later | Voluntary aggregate counts and the reasons people returned or stopped |

See the [launch playbook](docs/community/launch.md). Keep real course material, repository identities and shell histories private.

## Decide from observed needs

- Test multiple named scan roots if replacing the single index repeatedly interrupts daily use. Keep discovery separate from trust.
- Explore manual deadlines with explicit time zones and metadata-only device handoffs if the pilots show recurring coordination errors. Keep machine-local work visible.
- Try shared, reviewed rule examples before adding school profiles. Document any rule that cannot be expressed safely.
- Prefer CLI JSON for editors and other tools. Reconsider an ABI, plugins or a forge adapter only with independent use cases and explicit privacy boundaries. Keep core workflows usable without AI, analytics or a service account.
