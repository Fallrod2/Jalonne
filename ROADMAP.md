# Jarvis priorities

Complete receipt validation before broadening the command surface. A mistaken success near a deadline is more costly than an extra command. Use voluntary task-based trials with synthetic assignments, without telemetry.

## Proposed ranking

These are engineering estimates, not measured adoption. Each dimension is scored from 1 to 5. Higher is better, including ease of implementation, low maintenance cost and privacy. Total is an unweighted sum. Dependencies and user priority determine sequencing.

| Feature | Daily use | Time saved | Reliability | Ease | Upkeep | Compatibility | Adoption | Originality | Privacy | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Receipt | 5 | 5 | 4 | 4 | 4 | 5 | 5 | 4 | 5 | 41 |
| Pause, resume, recent | 5 | 4 | 5 | 4 | 4 | 5 | 4 | 3 | 4 | 38 |
| Departure rehearsal | 4 | 5 | 4 | 3 | 4 | 4 | 5 | 5 | 4 | 38 |
| Reviewed rules | 4 | 5 | 4 | 3 | 3 | 4 | 5 | 4 | 5 | 37 |
| Offline dashboard | 5 | 3 | 4 | 3 | 3 | 5 | 4 | 3 | 5 | 35 |
| Manual deadlines | 4 | 3 | 4 | 4 | 3 | 5 | 3 | 2 | 4 | 32 |
| Declarative profiles | 3 | 4 | 3 | 3 | 3 | 4 | 4 | 3 | 4 | 31 |
| Opt-in analytics | 2 | 2 | 3 | 3 | 3 | 4 | 3 | 3 | 3 | 26 |
| Optional local AI | 3 | 3 | 2 | 2 | 2 | 2 | 3 | 3 | 3 | 23 |
| Agent policy adapter | 1 | 2 | 3 | 2 | 2 | 3 | 2 | 4 | 4 | 23 |

## Milestones

1. Keep the Linux suite passing and verify it on macOS. Cover partial clones, filters, timeouts and interrupts. Require zero false passes in the seeded mistakes. Confirm the displayed target is understandable.
2. Add pause, resume and recent with local notes, branch, revision and timestamps. Flag revision changes. Never switch branches automatically.
3. Build a fast offline summary from explicit sessions. Prototype departure and dated receipt comparisons alongside the dashboard. Test whether these catch forgotten changes before device switches.
4. Validate reviewed manifests with real student feedback. Keep build execution separate. Defer external calendars, analytics, AI, plugins and optional policy integration until their benefits and privacy costs are clear.
