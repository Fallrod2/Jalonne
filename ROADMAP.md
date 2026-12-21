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

## Delivery status

| Phase | Delivered on the terminal | Next evidence to collect |
| --- | --- | --- |
| 0. Discovery | Five audits and three research notes. No legacy code existed. | Revisit assumptions with students. |
| 1. Stabilization | Strict Linux builds, synthetic Git fixtures, bounded subprocesses and sanitizer runs. | Verify macOS and transport interruption behavior. |
| 2. Receipt | Live target checks, local edits, exact revision file checks, text and JSON. | Compare inferred targets with actual assignment instructions. |
| 3. Workspace | Pause, resume, recent and forget with private storage. | Measure time to resume after a break. |
| 4. Dashboard | Compact and interactive offline views with cached Git status. | Test in narrow SSH sessions and at scale. |
| 5. Expansion | Departure checks and explicit, reviewed submission rules. | Count missed changes and rule authoring errors in voluntary trials. |

## Next decisions

Departure and reviewed rules cover two high-cost mistakes with the existing Git adapter. A live receipt remains the only check of current remote state. Collect feedback on these commands before extending the interface beyond the terminal.

1. Trial a dated, opt-in receipt comparison for moved tags and changed rules. No automatic logging of submissions.
2. Test metadata-only handoffs between machines and manually entered deadlines with explicit time zones. Keep conflicts visible.
3. Reassess profiles, optional analytics, learning assistance, policy adapters and external services only after validating their usefulness and privacy costs. Do not execute tracked build recipes as part of passive verification.
