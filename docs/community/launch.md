# Community launch playbook

These drafts are for review. No post, endorsement or school affiliation is implied. Share only after the owner approves the audience and message.

## Before the first invitation

- Confirm the right to redistribute every included file, review all reachable repository history for private material and check the license. Resolve findings before any visibility change.
- Once the project is public, verify the default branch, newcomer links and templates from a non-maintainer account. Enable and test [private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately) before inviting reports. Confirm a maintainer can triage incoming questions.
- Try the documented installation from a clean user account. Run the demonstration below on a fresh checkout. Publish a tested platform list with any gaps.
- Pick a [starter task](first-contribution.md) with a named volunteer reviewer. Verify that the task is still useful, small enough to finish and unclaimed. Keep larger discussions separate.

## A two-minute demo

Use a throwaway clone with an invented project name, a local bare remote and an isolated home for notes. Prepare a baseline commit tracked by the remote. Add one local commit and one untracked scratch file. Never project your normal home or shell history.

| Step | Show | Ask the viewer |
| --- | --- | --- |
| 1 | Run `j` and inspect the cached counts. | What can we tell without a connection? |
| 2 | Run `j departure`. | Which work could be left on this machine? |
| 3 | Run `j receipt --branch main` against the local bare remote. | Which revision does that remote actually advertise? |
| 4 | Run `j pause "Check the last change"`, then `j -i`. Open the entry and quit. | What would you do first tomorrow? |

Finish by explaining that cached state can be old, notes cannot transfer files, and a receipt cannot establish academic acceptance. Avoid claims about time saved until you have measured it.

## Four weeks of feedback

1. **Start small.** With permission, invite volunteers from one student group to try the demo on synthetic projects. Ask them to predict the result before each command. Stop and fix any misleading indication that work is safe.
2. **Check portability.** Invite another school and one Linux user group to reproduce the install and a session over SSH. Record the OS, terminal width, failing step and workaround with permission.
3. **Request focused technical review.** Share one reproducible Git edge case and one C design decision in relevant communities. Check self-promotion rules first. Publish a short account of what changed after review.
4. **Review retention.** Ask willing participants after seven days which command they used again and why. Review installation failures, misunderstood checks, unanswered issues and time to first useful review. Retire pitches that generated little useful feedback.

Keep only consented, aggregate findings. Record the task, date range, number who attempted it, number who succeeded unaided, number who mistakenly thought a change was safe, and the next design decision. Separate observed success from voluntary follow-up. Never treat silence as success. Do not collect course files, project names, Git histories or personal identifiers.

## Draft messages

Choose one relevant message for each permitted venue. Adapt it to local expectations and include the [project link](https://github.com/Fallrod2/Jalonne) only after verifying public access. Avoid repeated posts or unsolicited direct messages.

**EPITA student group**

> J’ai créé Jalonne pour vérifier ce que la forge voit vraiment avant un rendu. Je cherche des volontaires pour essayer `j receipt` sur un dépôt fictif et me dire si la différence entre un commit local et la révision distante est claire. Aucun sujet, code de cours ou identifiant à partager. L’outil ne connaît pas les tests du correcteur.

**Other computing schools**

> Could a student tell whether their tag points to the right commit? I maintain Jalonne, a terminal tool for checking Git submissions. I’d like feedback on a two-minute exercise with a disposable repository. Which part of the output would confuse someone learning Git?

**Linux users**

> I’m testing Jalonne on small terminals and remote shells. Can you open `j -i`, resize the window, then quit normally? If the layout breaks, the terminal size, OS and shell are enough. Please leave private screenshots out.

**C developers**

> I maintain a C17 CLI that calls Git through bounded subprocesses. I’d welcome review of how it handles interrupted reads and restores terminal settings. The process and terminal fixtures run locally. Which failure case deserves a regression test?

**Git and terminal communities**

> What should a CLI say when the upstream cache looks clean but the remote has moved? Jalonne separates an offline departure check from a live receipt. I’d value feedback on whether the distinction is obvious, especially for detached HEAD and tags.

**Open source contributor groups**

> Want to practice testing a CLI without a cloud account? I maintain Jalonne. Our first-change guide traces one Git receipt from the command to its JSON assertion. Try the walkthrough, then tell us where the setup or review instructions need clarification.
