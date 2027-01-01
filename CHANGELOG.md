# Changelog

## Unreleased

### Compatibility changes

- A live receipt no longer uses an SSH login that needs a terminal or `SSH_ASKPASS` for a jump host, a `ProxyCommand` or a credential helper. Load the key into an agent first ([#682](https://github.com/Fallrod2/Jalonne/issues/682)).
- A checklist with a brace list in a `forbid` rule, such as `forbid *.{o,a}`, is invalid and exits 64 ([#677](https://github.com/Fallrod2/Jalonne/issues/677)). Failed `forbid` checks can have a `hint` ([#679](https://github.com/Fallrod2/Jalonne/issues/679)).
- Checklists accept the keyword `allow`, which 0.9.0 and earlier refuse with exit 64 ([#681](https://github.com/Fallrod2/Jalonne/issues/681)).

### Fixed

- Failed required-file and executable checks hint when the committed file has a single added extension, without changing statuses or exit codes ([#623](https://github.com/Fallrod2/Jalonne/issues/623)).
- A pause that clears a note says it cannot be recovered with another pause. Keeping an empty note now also warns that there was no note to keep ([#437](https://github.com/Fallrod2/Jalonne/issues/437)).
- Before the first push of a tag that is not on HEAD, the receipt hint asks which commit to submit ([#662](https://github.com/Fallrod2/Jalonne/issues/662)).
- Receipt says when the clone has no branch or tag of the requested name, and names a step that works instead of a push that fails ([#663](https://github.com/Fallrod2/Jalonne/issues/663)).
- Receipt says when HEAD and the server share no history, and proposes a new clone instead of a merge that Git refuses ([#664](https://github.com/Fallrod2/Jalonne/issues/664)).
- A Git filter that no file uses no longer adds one Git process per 2,000 tracked files to departure, receipt, doctor and sweep ([#670](https://github.com/Fallrod2/Jalonne/issues/670)).
- The demo of the quickstart guide stays in its temporary folder when `CDPATH` is set ([#685](https://github.com/Fallrod2/Jalonne/issues/685)).
- `make install` works in a clone made with `core.autocrlf=true` ([#686](https://github.com/Fallrod2/Jalonne/issues/686)).
- Receipt exits 2 when the Git reply about the settings of other branches is empty or lost its end, or when the one about push settings is empty ([#674](https://github.com/Fallrod2/Jalonne/issues/674)).
- Departure, doctor and sweep treat an empty successful reply about fetch settings as unread ([#675](https://github.com/Fallrod2/Jalonne/issues/675)).
- With one remote that has an address, the remotes and upstream rows of doctor no longer both pass after two different answers about the upstream ([#676](https://github.com/Fallrod2/Jalonne/issues/676)).
- A live receipt no longer waits or opens a window when the ssh of a jump host asks a question. Live queries run without a terminal ([#682](https://github.com/Fallrod2/Jalonne/issues/682)).
- The hint after `remote unavailable` says when `git ls-remote` works only because of an askpass program or an SSH command that receipt does not use ([#683](https://github.com/Fallrod2/Jalonne/issues/683)).
- A server query that times out has a hint to check the network before raising the time limit ([#684](https://github.com/Fallrod2/Jalonne/issues/684)).
- A brace list in a `forbid` rule, such as `forbid *.{o,a}`, makes the checklist invalid (exit 64). It was a literal name that never matched, so the rule always passed ([#677](https://github.com/Fallrod2/Jalonne/issues/677)).
- A passing `forbid` rule has a hint when the commit has the name only in a subfolder ([#678](https://github.com/Fallrod2/Jalonne/issues/678)).
- A failed `forbid` rule has a hint that says how to list the matching files, in `spec check` and in a receipt ([#679](https://github.com/Fallrod2/Jalonne/issues/679)).
- The rules guide lists the instructions that a checklist cannot check, with a Git command for each ([#680](https://github.com/Fallrod2/Jalonne/issues/680)). The error for more than 64 rules names the limit and says to split the file.
- `j` and `j -i` warn in a directory that Git ignores instead of showing a clean worktree, and suggest `j departure`. `j --json` gains `directory_ignored` ([#689](https://github.com/Fallrod2/Jalonne/issues/689)).
- `allow` rules: with at least one of them, `j spec check` and `j receipt --spec` fail when the commit has a file that no `allow`, `require` or `executable` line names. The check is `unlisted_files`. Earlier versions refuse a checklist with this keyword (exit 64) ([#681](https://github.com/Fallrod2/Jalonne/issues/681)).
- A passing `forbid` rule such as `.o` says to write `*.o` when a committed name ends with it. A range such as `tp{1..2}` in a `forbid` or `allow` rule makes the checklist invalid (exit 64), like a brace list ([#699](https://github.com/Fallrod2/Jalonne/issues/699)).
- JSON stays valid when a name or note has bytes that would encode a character above U+10FFFF. Each byte appears as `\u00NN`, like other invalid bytes ([#706](https://github.com/Fallrod2/Jalonne/issues/706)).
- Departure reports the tags as UNKNOWN when Git answers with something that is not an object ID ([#709](https://github.com/Fallrod2/Jalonne/issues/709)).
- Receipt no longer advises pushing a branch again when a teammate may have renamed it on the server ([#700](https://github.com/Fallrod2/Jalonne/issues/700)).
- Receipt warns before a push or merge that would bring back commits that someone may have removed from the server ([#701](https://github.com/Fallrod2/Jalonne/issues/701)).
- The `local_tag` warning names the next step in a new optional `hint` ([#702](https://github.com/Fallrod2/Jalonne/issues/702)).
- The guides warn that `git pull --rebase` can drop published commits after a forced push, and show how to recover them ([#703](https://github.com/Fallrod2/Jalonne/issues/703)).
- When a tag or branch list is incomplete, departure names the Git command whose warning can show the file, and the guides cover extra files that iCloud Drive or a USB disk adds inside .git ([#713](https://github.com/Fallrod2/Jalonne/issues/713)).
- Resume says when a paused folder was renamed only by letter case, and how to keep its note ([#714](https://github.com/Fallrod2/Jalonne/issues/714)).
- When nothing exists at the saved path, `j resume` also says how to clear a project you deleted: `j forget N` ([#717](https://github.com/Fallrod2/Jalonne/issues/717)).
- The pause that reaches the 32-project limit names the project it drops, points to `j departure` and says that `j forget` makes room ([#718](https://github.com/Fallrod2/Jalonne/issues/718)).
- Departure and receipt warn, and sweep asks for a review, when a file or folder was renamed only by letter case on a volume that ignores case, as on macOS. Exit 0 becomes 1 ([#711](https://github.com/Fallrod2/Jalonne/issues/711)).
- On such volumes the result is UNKNOWN when tracked names cannot be compared, including beyond fixed limits ([#711](https://github.com/Fallrod2/Jalonne/issues/711)).
- On such volumes the warning also covers a folder that Git tracks in two letter cases, and says what to do when a pull brought the rename ([#711](https://github.com/Fallrod2/Jalonne/issues/711)).
- A passing `executable` rule has a hint when a UTF-8 byte order mark before `#!` can stop the script from starting. The guide covers scripts that `eol=crlf` breaks at checkout ([#727](https://github.com/Fallrod2/Jalonne/issues/727)).
- Departure says when a JetBrains IDE has shelved changes that Git does not see. The new check `ide_shelf` is SKIPPED and the exit code does not change ([#731](https://github.com/Fallrod2/Jalonne/issues/731)).
- Departure and receipt warn about committed links to a Windows drive or share, or that climb out of the repository with backslashes. Exit 0 becomes 1 ([#724](https://github.com/Fallrod2/Jalonne/issues/724)).
- Departure and receipt say when staged deletions come from a clone without an index, as after a failed checkout, and name the repair ([#725](https://github.com/Fallrod2/Jalonne/issues/725)).
- Receipt no longer advises pushing a branch that follows a pull request or the address of a fork ([#730](https://github.com/Fallrod2/Jalonne/issues/730)).
- Departure and sweep no longer pass a branch, tag or detached HEAD on a cached remote branch that `git filter-branch -- --all` rewrote in this clone. Exit 0 becomes 2. Receipt no longer takes that branch as proof that the server had the commits, nor advises a merge or a new clone that would bring back what you removed. The alert stays after `refs/original` is deleted, until a fetch or push records a new value. The dashboard shows no counts for such a branch ([#729](https://github.com/Fallrod2/Jalonne/issues/729)).
- Departure checks for rewritten cached branches inside submodules. After `fast-import` updates a cached branch of a configured remote, departure and sweep can return UNKNOWN (exit 2) instead of success, and the dashboard omits counts. A remote helper can also cause this alert ([#733](https://github.com/Fallrod2/Jalonne/issues/733)).
- Receipt also recognizes a `git filter-branch` rewrite after an amend, on a branch that was behind and with any `grep.patternType` ([#729](https://github.com/Fallrod2/Jalonne/issues/729)).
- `j doctor` checks the optional project search index in a new `project_index` row. The row is skipped when there is no index. A damaged or unsafe `projects.v1` now makes doctor return 1, and one that cannot be read returns 2 (#7).
- `j resume N` and `j forget N` now return 1 for missing positive positions above 32. Zero and malformed positions still return 64 (#152).
- Saved-project selectors for resume, forget and departure accept trailing slashes added by directory completion (#154).
- `j pause fix the bug` and `j pause -m fix` add a hint to put the note in quotes. Nothing is saved and the exit code stays 64 (#343).
- The dashboard uses ASCII rules in a non-UTF-8 or unset locale (#210).
- A live receipt accepts Apple’s `UseKeychain` SSH option without dropping the rest of your SSH command, including a selected identity file. Commands that start programs or load libraries remain refused (#627).
- Plain workspace reports and interactive views escape the directional marks U+061C, U+200E and U+200F instead of emitting them raw or replacing them with question marks. Decoded JSON stays unchanged (#560).
- `j` shows the offline dashboard safely when launched with an empty argument vector (#163).
- Receipt suggests checking access to an unreadable local remote (#492). Resume and sweep explain how deleting a branch after a squash merge can leave the saved commit unreferenced (#507).
- Spec validation explains why an `executable` rule already covers `require` for the same path (#495).
- `j sweep --alerts` hides clean rows but keeps the session numbers, exit status and offline checks (#6).
- `j resume --changes` reports `no_commit` on a new branch with no commits. The interactive dashboard explains how to recover a missing saved project (#538, #690).
- Receipt points to the remote settings when the remote leads back to this repository. It explains a missing Git installation and reports an ignored system SSH command when `GIT_SSH` is set (#568, #632, #614).
- Resume says when the saved path is a symbolic link, not a repository, and advises to run `j pause` in the real folder (#490).
- Builds use 64-bit file offsets and inode numbers, including on 32-bit Linux, avoiding false worktree errors on filesystems with large inode numbers. Saved history formats stay unchanged ([#365](https://github.com/Fallrod2/Jalonne/issues/365)).
- Departure names reflogs among the exclusions in its scope line (#155).
- The installer names the expected archive and the reported platform when it refuses a file, with advice for an unpacked `.tar` and for an x86_64 Python on a Mac (#712).

## [0.9.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.9.0) — 2026-12-25

### What you will notice

- **Mistakes named earlier.** Receipt says when your tag stayed behind your last commits, when a name is a tag and not a branch, and when a script that your rules require as `executable` was saved on Windows and may not start on Linux or macOS.
- **A next step almost everywhere.** Receipt advises on submodules and links, and `j departure --json` has the advice of the plain report. For tags already on the server and for a branch that follows a pull request, the advice says how to end the alert without a risky push.
- **Fewer false alarms.** An unused Git LFS setup, also in a project with a very long file list, or a `.DS_Store` file no longer causes an alert or an incomplete check.
- **Steadier when something else runs.** Departure, pause and resume no longer mix two states when a branch, a commit or a tag changes during the command.

### Compatibility changes

Schema 1 stays, and members are only added. A script that compares whole check objects must accept `hint`. Exit codes change in these cases:

- `j departure` and `j sweep`: a remote or push address that is this same repository no longer passes when Git refuses to open its folder. Both exit 1, or 2 if the files of the folder do not decide ([#649](https://github.com/Fallrod2/Jalonne/issues/649)).
- `j departure` exits 2 instead of 0 when a branch names no commit ([#657](https://github.com/Fallrod2/Jalonne/issues/657)), or when refs, the shallow state or submodules change in certain ways during the check ([#645](https://github.com/Fallrod2/Jalonne/issues/645), [#656](https://github.com/Fallrod2/Jalonne/issues/656)).
- `j departure` exits 0 or 1 instead of 2 in a project whose only problem was more than about 25,000 unpublished commits ([#647](https://github.com/Fallrod2/Jalonne/issues/647)) or a tag created during the check ([#643](https://github.com/Fallrod2/Jalonne/issues/643)).
- Departure, receipt and sweep return their usual code instead of 2 when the only problem was a `.DS_Store` file in a submodule folder ([#624](https://github.com/Fallrod2/Jalonne/issues/624)). So do they and `j resume` when it was an unused filter with a path list over 1 MiB ([#646](https://github.com/Fallrod2/Jalonne/issues/646)), and they, resume and doctor when it was an invalid trace2 target that Git ignores ([#574](https://github.com/Fallrod2/Jalonne/issues/574)).
- `j departure` can exit 0 instead of 1 in the only linked worktree of a bare repository when Git recorded another spelling of its path ([#626](https://github.com/Fallrod2/Jalonne/issues/626)).
- `j doctor` exits 0 instead of 1 when no file selects a configured Git filter ([#640](https://github.com/Fallrod2/Jalonne/issues/640)). It exits 1 instead of 0 when the remote has several or different fetch and push addresses, or is only configured globally ([#638](https://github.com/Fallrod2/Jalonne/issues/638)).
- `j pause` and `j resume` exit 2 when the branch or commit keeps changing during the command ([#641](https://github.com/Fallrod2/Jalonne/issues/641)).
- Doctor, departure, sweep and receipt exit 2 when a Git reply about settings, addresses or hidden files lost its end ([#650](https://github.com/Fallrod2/Jalonne/issues/650)).
- In `j sweep --json`, a Git that did not finish the short checks around the second scan gives the reason `query_failed`, not `changed_during_inspection`, and a null `current` ([#651](https://github.com/Fallrod2/Jalonne/issues/651)).

### Added

- `j spec check` and `j receipt --spec` add a hint when a script required with `executable` has a first line that ends with a carriage return, because it may not start on Linux or macOS. They also say when the first line was not checked, because the file is 64 KiB or larger or a Git object cannot be read. Results and exit codes do not change ([#622](https://github.com/Fallrod2/Jalonne/issues/622)).
- `j receipt` without `--tag` says when a local tag is on one of the five commits before HEAD but none is on HEAD, as after a last fix. The line is SKIPPED and does not change the exit code ([#620](https://github.com/Fallrod2/Jalonne/issues/620)).
- `pause --json` has `directory_ignored`: true when the surrounding repository ignores the current directory, so only that repository was paused, and null when Git cannot tell ([#631](https://github.com/Fallrod2/Jalonne/issues/631)).
- `pause --json` and `resume --json` have `changes_reason`, the code of the cause when the changes could not be counted ([#631](https://github.com/Fallrod2/Jalonne/issues/631)).
- `j receipt` names the next step for submodule folders without a usable `.git` or commit, embedded repositories, local submodule urls and links that leave the repository, in text and JSON. It says to copy a submodule folder before any repair ([#629](https://github.com/Fallrod2/Jalonne/issues/629)).
- `j departure --json` has the advice of the plain report in an optional `hint`, as receipt and doctor do. Several lines are separated by a newline. Schema 1 stays, but a script that accepts only `id`, `status` and `detail` in a check must accept `hint` ([#630](https://github.com/Fallrod2/Jalonne/issues/630)).
- Departure says how to end the tags alert for tags that are already on the server ([#636](https://github.com/Fallrod2/Jalonne/issues/636)).
- The dashboard and interactive sweep now suggest `git status --short -uall` so Git lists new files even when configured to hide them ([#592](https://github.com/Fallrod2/Jalonne/issues/592)).

### Fixed

- Saved-history commands name a disk or network filesystem I/O error and advise checking it before retrying, instead of suggesting a permissions or format problem. Exit codes and JSON error codes stay the same ([#528](https://github.com/Fallrod2/Jalonne/issues/528)).
- After `ref not advertised`, `j receipt` no longer suggests a push that cannot help when `--branch` names a local tag, `--tag` names a local branch, or the local tag has different letter case ([#621](https://github.com/Fallrod2/Jalonne/issues/621)).
- Departure, receipt and sweep ignore a `.DS_Store` file left by Finder in a submodule folder without a repository. They return their usual result instead of exit 2 when it is the only file there, and pause, resume and the dashboard no longer warn ([#624](https://github.com/Fallrod2/Jalonne/issues/624)).
- Pause, resume, departure, sweep and the dashboard say that Git cannot start and name `j doctor` when `git version` itself fails, for example without the macOS command line tools or with a broken user configuration. Exit codes and JSON codes do not change ([#625](https://github.com/Fallrod2/Jalonne/issues/625)).
- Departure recognizes the current linked worktree when Git recorded another spelling of its path. It can exit 0 instead of 1 in the only linked worktree of a bare repository ([#626](https://github.com/Fallrod2/Jalonne/issues/626)).
- `j pause` and `j resume` no longer join the branch, commit and counts of two moments when another program switches or commits meanwhile. They look again once, then exit 2 if the branch or commit keeps changing; pause keeps the previous entry and note ([#641](https://github.com/Fallrod2/Jalonne/issues/641)).
- `j doctor` no longer counts remotes without a URL. It warns when receipt would refuse the remote, because of several or different fetch and push addresses or because the remote is only configured globally ([#638](https://github.com/Fallrod2/Jalonne/issues/638)).
- `j doctor` no longer warns about Git filters, such as a global Git LFS setup, that no file in the clone selects ([#640](https://github.com/Fallrod2/Jalonne/issues/640)).
- Departure no longer passes another branch or a tag that is amended, rebased or moved during the check. It judges exactly the commits that it listed ([#642](https://github.com/Fallrod2/Jalonne/issues/642)).
- Departure no longer reports `list incomplete` when a fetch or another command creates a tag or branch during the check ([#643](https://github.com/Fallrod2/Jalonne/issues/643)).
- When Git times out, is killed or cannot start in the short checks around the second scan of a clean project, `j sweep` names that cause instead of reporting a change or a failed scan. The JSON reason is `query_failed` and the row has no current observation. A second scan that is stopped itself keeps `changes_unknown`. Status and exit code do not change ([#651](https://github.com/Fallrod2/Jalonne/issues/651)).
- Departure and sweep recognize a remote or push address that is this same repository even when Git refuses to open its folder or its reply is cut. Departure returned 0 and sweep said CLEAN. If the files of the folder do not decide, the result is UNKNOWN with exit 2 ([#649](https://github.com/Fallrod2/Jalonne/issues/649)).
- A cut Git reply about a folder inside this repository no longer makes departure count that folder as another copy ([#649](https://github.com/Fallrod2/Jalonne/issues/649)).
- Departure no longer leads to a push of a reviewed branch whose upstream is a pull or merge request, such as `refs/pull/7/head`, and names the fetch setting to compare it. The guide covers the other reviewed branches ([#637](https://github.com/Fallrod2/Jalonne/issues/637)).
- The hint about an old branch's submodule commit also offers to delete the branch, after a check ([#639](https://github.com/Fallrod2/Jalonne/issues/639)).
- The review that departure and its guide ask for before you delete a branch names the branch in full. With a tag of the same name, Git showed the tag, so unpublished commits could go unnoticed ([#661](https://github.com/Fallrod2/Jalonne/issues/661)).
- Changes are counted in projects with an unused Git filter, such as a global Git LFS setup, when the path list exceeds 1 MiB. The new limit is 8 MiB, and beyond it the text names the limit instead of a filter ([#646](https://github.com/Fallrod2/Jalonne/issues/646)).
- Doctor, departure, sweep and receipt treat Git settings, remote addresses, submodule settings and hidden file lists that lost their end as unknown evidence ([#650](https://github.com/Fallrod2/Jalonne/issues/650)).
- `j departure` starts 19 Git processes instead of 26 in an ordinary clone, the dashboard 7 instead of 9 and `j pause` 7 instead of 8. `j resume` starts 6 instead of 5, to recheck the branch and commit. Departure is also UNKNOWN when the shallow state or the submodules in the index change during the check ([#645](https://github.com/Fallrod2/Jalonne/issues/645)).
- Departure compares branches when more than about 25,000 commits are unpublished. Git output limits no longer apply to that list ([#647](https://github.com/Fallrod2/Jalonne/issues/647)).
- Departure no longer passes when a branch takes over the only copy of a commit from a tag during the check. It lists the branches again after the tags ([#656](https://github.com/Fallrod2/Jalonne/issues/656)).
- Departure reports a branch whose ref names a tag, a tree or a file instead of a commit as UNKNOWN, and compares the commits of a branch named `HEAD` ([#657](https://github.com/Fallrod2/Jalonne/issues/657)).
- `j doctor` warns when the current branch follows a remote without a URL and has no cached upstream, because plain `j receipt` refuses it ([#658](https://github.com/Fallrod2/Jalonne/issues/658)).
- Keep checks complete when Git ignores an invalid trace2 target, as for other disabled traces ([#574](https://github.com/Fallrod2/Jalonne/issues/574)).
- After `j pause` without a note, the dashboard's NEXT line says `j resume N` alone instead of pointing to a note that does not exist ([#602](https://github.com/Fallrod2/Jalonne/issues/602)).

### Tests

- The compact view test no longer fails when the minute changes between two runs ([#635](https://github.com/Fallrod2/Jalonne/issues/635)).
- The tests compare check IDs, statuses and JSON codes in the sources with the guides, and the `j spec check` reference has a table of its checks ([#634](https://github.com/Fallrod2/Jalonne/issues/634)).

## [0.8.1](https://github.com/Fallrod2/Jalonne/releases/tag/v0.8.1) — 2026-12-25

### What you will notice

- **The right server.** With several remotes, a receipt for a named branch or tag checks the remote that your settings give, or asks for `--remote`. It could check `origin` and pass while the submission server lacked your work.
- **Fewer hidden projects.** Departure and receipt warn when a surrounding repository ignores your whole project, and departure warns when `core.bare` hides another checkout or when another branch records an unpublished submodule commit.
- **Advice that ends the alert.** Several Git commands in the hints and guides did not work in every clone.

### Compatibility changes

- When a negative fetch refspec excludes the upstream, `cached_upstream` is null in the dashboard JSON, and `j doctor` exits 1 instead of 0 (#582).
- `j departure` in a linked worktree exits 1 instead of 0 when `core.bare=true`, an index exists and the Git directory is not a `.git` folder. This includes a clone converted to the `.bare` layout that kept its old index (#594).
- `j departure` in the only linked worktree of a bare repository exits 0 instead of 1 after `git sparse-checkout set`, when nothing else needs review (#595).
- `j departure` and `j receipt` exit 1 instead of 0 in a directory whose files are all hidden by a rule that ignores everything but reopens directories, as they already do in an ignored directory (#603).
- Some receipts with `--branch` and without `--remote` check another remote, or are UNKNOWN and exit 2 until `--remote` is given. This includes a branch without a remote setting while the current branch has a remote other than the default. For such a branch, a single remote is used whatever its name (#612).
- `j receipt --tag TAG` without `--remote` exits 2 on a detached HEAD, or on a branch without a remote setting, when several remotes have an address and no push setting selects `origin`. Scripts should pass `--remote`. Clones with one remote are unchanged (#615).
- `j receipt --branch NAME` without `--remote` exits 2 in the same cases when NAME has no remote setting, or exists only on the server. This includes a new branch pushed without `-u` in a clone with `origin` and `upstream`. Pass `--remote`, or set the upstream (#612).
- `ssh.variant` and `GIT_SSH_VARIANT` no longer affect a live receipt, which always runs `ssh` (#613).
- `j doctor` exits 1 instead of 0 when a clone has one remote but plain `j receipt` cannot choose its target, or 2 if a setting cannot be read (#609).
- `upstream_local_path` in `j sweep --json` also covers push addresses and Windows paths. Exit codes do not change (#607, #608).
- `make install` stops when `./j` does not match VERSION. Run `make clean`, then `make` (#610).
- `j departure` can exit 1 instead of 0 when another local branch records an unpublished submodule commit, and 2 when that comparison is incomplete, for example in a shallow submodule. The new JSON check ID is `other_submodules` (#604).
- A shallow submodule can go from exit 0 to 1 or 2 after a change of address, and from 0 to 2 when its commit was fetched by ID after the clone or when Git's log of that clone expired. It can go from 2 to 1 when the cached branches have their full history. Fresh `--shallow-submodules` clones keep exit 0 (#605).

### Fixed

- The dashboard no longer shows ahead and behind counts for an upstream that a negative fetch refspec excludes, and `j doctor` warns about it with the commands to run (#582).
- The rules and departure guides give `git add` steps that work on a case-sensitive filesystem when `core.ignoreCase` is true, as in a checkout copied from macOS or Windows (#584).
- The submodule hint of departure and receipt names a `git diff` command that also shows the difference when Git is told to ignore submodules (#586).
- The saved context view of `j -i` says when Git timed out, was killed, could not start or is older than 2.45, instead of `Saved worktree unavailable` (#590).
- Departure warns about a main checkout hidden by `core.bare=true` when its Git directory is separate, as in a submodule or after `git clone --separate-git-dir` (#594).
- Departure points to the index of a `(bare)` entry, and the guide tells how to review it and end the warning (#594).
- Departure no longer says `current only` beside a linked worktree when `GIT_WORK_TREE` names the folder of a bare `.git` that has no index (#594).
- Departure no longer counts a bare repository as another checkout after `git sparse-checkout set` in a linked worktree, with Git versions such as 2.47 that list it as one (#595).
- Departure, receipt and pause warn when the surrounding repository ignores everything but reopens directories (`*` then `!*/`) and so hides every file of the current directory. They reported a clean state before (#603).
- `j receipt --branch NAME` without `--remote` checks the remote configured for the local branch NAME, also on a detached HEAD or another branch. It could check `origin` and pass while the submission remote lacked the last commits (#612).
- `j receipt --tag` without `--remote` no longer falls back to `origin` when several remotes exist and HEAD names none. It could pass while the submission remote lacked the tag (#615).
- `j receipt --branch NAME` without `--remote` no longer falls back to `origin` when several remotes exist and neither NAME nor HEAD names one. It could pass while the submission remote lacked the branch or its last commits (#612).
- A live receipt keeps the port of an SSH remote when `ssh.variant` or `GIT_SSH_VARIANT` is set for PuTTY. It could query the default port instead (#613).
- Departure and receipt count submodules with the settings of the scan, and say that the number is unknown when they are not available.
- `j doctor` warns when a clone has one remote but plain `j receipt` cannot choose its target, for example with a global `remote.pushDefault` for forks or a remote named `me/fork` (#609).
- `j sweep` says when the limit of 32 saved projects is reached, since older ones may have been dropped and are not checked (#600).
- The departure view of `j -i` names the worktree it inspected, even if the project was renamed or its `.git` changed since the list was read (#599).
- `j sweep` and `j forget` print the shortest path suffix that tells projects with the same folder name apart (#601).
- Departure and sweep say that commits may exist only on this machine when a push address of the upstream's remote is a folder, even if its fetch address is a server. Departure covers other branches too (#607).
- Departure and sweep treat a remote address such as `C:/Users/me/backup.git` as a folder, for clones on a Windows drive opened from WSL (#608).
- `make install` no longer reports success for an older program than the source tree (#610).
- Departure, receipt and sweep no longer pass a shallow submodule whose address changed when only the old server sent the recorded commit (#605).
- Departure warns when another local branch records a submodule commit that is on no cached remote branch of that submodule, as after a switch back to `main` (#604).

## [0.8.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.8.0) — 2026-12-25

### What you will notice

- **No false comfort from a stale copy.** Departure and sweep no longer trust a cached branch that your fetch settings stopped updating, and say when only one of several push addresses may have your commits.
- **Safer advice.** Receipt no longer suggests a plain push from a mirror clone, where it can delete the branches of your teammates. In a shallow, single-branch or partial clone, the reports name the command that ends the alert.
- **Fewer false alerts.** A teammate's wrong clock or a global fetch setting no longer makes published work look unpublished.
- **The interactive views explain themselves.** The sweep view in `j -i` names each cause with a next step, and saved notes are read again when you open them.

### Compatibility changes

Saved pauses, checklists and existing JSON members keep their format. To replace a source install, follow the [upgrade steps](docs/distribution.md#upgrade-a-source-install). The departure check `push_addresses` and the sweep member `upstream_several_push_addresses` are new, and some fixed detail and hint texts changed.

| Case | 0.7.0 | 0.8.0 |
| --- | --- | --- |
| Doctor when `core.worktree` or `core.bare` hides the checkout | 0 | 2 |
| Dashboard, plain or `--json`, when `core.bare` hides the checkout | 0 | 2 |
| Dashboard inside `.git` when `core.worktree` names another directory | 2 | 0 |
| Departure or sweep when a negative fetch refspec excludes the upstream | 0 or 1 | 2 |
| Departure when only a cached branch excluded that way holds the commits | 0 | 1 or 2 |
| Departure with published work and commit dates that go backwards | 1 or 2 | 0 |
| Departure, receipt or sweep with a published submodule commit and such dates | 1 | 0 |
| Departure, receipt or sweep with an unpushed submodule commit and a global fetch setting for a remote that the clone lacks | 2 | 1 |
| Departure or receipt with symbolic links when a branch or tag is named after the full commit ID | 2 | 0 or 1 |
| `j -i` with an empty `TERM` | starts | 64 |

In resume and sweep, `saved_commit` can change from `unreferenced` to `missing` or `contained`, and from `missing` to `unknown` in a partial clone. `j resume --changes` keeps exit 2 for a pruned commit, but its `error_code` changes from `query_failed` to `saved_commit_missing`.

### Remotes and clones

- Departure says when a cached match covers a remote with several push addresses, because only one of them may have the commits. The new check `push_addresses` is SKIPPED, so the exit code is unchanged. Sweep adds a note and the JSON member `upstream_several_push_addresses` (#534).
- Departure and sweep say when the fetch settings of a clone leave a branch out, as after `git clone --single-branch`, `--depth 1` or `--bare`, and name the commands that end the alert. The receipt hint names the branch to fetch in such a clone (#554).
- Receipt no longer suggests a plain push to a remote with `remote.NAME.mirror`, as after `git clone --mirror`, because that push can delete branches on the server. It names a push that sends one branch only (#561).
- Departure and sweep report a branch whose upstream a negative fetch refspec excludes as UNKNOWN, instead of trusting a cached copy that no fetch updates (#562).
- Departure, receipt and sweep no longer take a cached branch that a negative fetch refspec excludes as proof that commits were published (#579).
- Departure and sweep explain mirror clones and other fetch settings that write nothing below `refs/remotes` (#563), and the fetch hint says that BRANCH is the name on the server (#564).
- Departure no longer reports published branches, tags, detached commits or recorded submodule commits as unpublished when commit dates go backwards, for example after work on a machine with a wrong clock. Receipt and sweep get the same correction for recorded submodule commits (#559).
- Departure, receipt and sweep keep the warning for an unpushed submodule commit, and departure the advice for a detached HEAD, when a global fetch setting names a remote that the clone does not have (#573).
- The hint for a submodule commit on no cached remote branch names `git remote set-branches` and `git fetch` before a push when that submodule fetches only some branches, as after `git clone --depth 1 --recurse-submodules` (#565).
- Receipt, departure and doctor name `git fetch --unshallow` where a shallow clone blocks the comparison. In a shallow clone that fetches over its own branches, such as a mirror, they name a fetch that keeps your local branches (#566).
- Departure, receipt and sweep say when a partial clone has not fetched symbolic links or `.gitmodules`, and name a command that fetches them, instead of calling them unreadable (#535).
- Receipt no longer advises a plain push when it could not check whether another remote already has the commits, for example because a cached branch is unreadable (#523).
- Say in receipt when the upstream is a local branch, and to choose the target with `--remote` (#426).

### Coming back and interactive views

- The interactive sweep names why a worktree or an upstream is unknown, with a matching next step (#548, #550). Its panel names or counts submodule, operation and autostash alerts beside edits at any width (#549), and says when the upstream has several push addresses (#551).
- Resume and sweep report a pruned saved commit as missing when Git's commit-graph still lists it, and as unknown when a partial clone can still fetch it (#569). They find the saved commit below a detached HEAD whatever the commit dates are (#571).
- During a rebase, resume tells you to finish or abort it first, because Git refuses to switch branches then (#570).
- `j -i` reads saved history again when a saved context, committed paths or a sweep opens, so a note replaced or removed in another terminal is no longer shown as current. Refreshing keeps the highlighted project (#526).
- Keep the interactive list cursor on the selected project when the current folder is deleted or replaced, or when a bare layout adds an advice line (#496).
- Show the full date in the dashboard list for a project paused in another year, so that an old pause does not look recent (#445).
- Show the advice for an ignored directory in the dashboard departure view too, instead of printing it behind the view (#443).
- Tell a `--project` name that matches no saved project from one that matches several, in resume, forget and departure. Exit codes and `no_unique_project` are unchanged (#416).
- When an absolute path matches no saved project, `j find` and `j go` explain how to search by physical path or folder name (#558).

### Doctor and reports

- `j doctor` reports worktree UNKNOWN and exits 2, instead of skipping the check and exiting 0, when `core.worktree` names another directory or `core.bare` is true in a repository that still has an index (#537).
- The dashboard also sends you to `j doctor` and exits 2, instead of saying that there is no worktree, when one of these settings hides a checkout. `j resume` names `j doctor` when Git fails in a saved folder that you can open (#567).
- Departure looks up all branches whose cached upstream is gone with one Git call instead of one per branch (#540). Departure and receipt no longer scan the worktree twice in a project without submodules (#541).
- Explain empty option values in receipt, including an unset shell variable and an empty `--require=` (#486).
- Point to `git status` in `j doctor` when Git cannot open a repository, for example because a newer Git added an extension. The status and exit code are unchanged (#456).
- Name `TERM` when `j -i` refuses to start in a terminal where it is missing, empty or `dumb`, and treat an empty `TERM` like a missing one (#434).
- Judge symbolic links in departure and receipt also when a branch or tag is named after the full commit ID (#455).

### Shell and French guide

- Tab no longer inserts a dash after `j go`, `j find`, `j pause`, `j resume`, `j forget`, `j scan` or an option that takes a value, except `--spec` in Bash. Type a dash first to list the options there (#552).
- The French guide checks for forgotten files before the tag is pushed (#544) and explains the lines that a departure or a receipt can add (#545).
- Zsh now suggests files after `j receipt --require=` and keeps the option in place (#553).

### Development

- Handle spaces in the temporary directory used by the terminal and HTTPS tests (#520).
- Fail `make check-format` when a script in `tests/` is missing from `TEST_SCRIPTS` and would never run (#462).
- Name the Git command, the scenario and `tests/mock_git.c` when `make unit` meets a Git call without a scripted reply (#461).

## [0.7.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.7.0) — 2026-12-25

### What you will notice

- **Submodule commits that nobody else can fetch.** Departure, receipt and sweep warn when the project records a submodule commit that is on none of the cached remote branches of that submodule (#503). Departure and receipt also say how many modified entries are submodules, as after a pull that did not update them (#505). The report names the next step for each cause (#529, #530), and the guides explain old cached addresses, failed updates and commits pinned by a tag (#531, #532, #533).
- **The cause instead of a guess.** Receipt, departure, doctor and the dashboard name a Git call that timed out, was killed or could not start, instead of reporting a change, a missing store, a missing upstream or insufficient history (#509, #510, #511, #512). They do not ask a stalled Git again for each branch or remote.

### Compatibility changes

Saved pauses, checklists and existing JSON members keep their format. To replace a source install, follow the [upgrade steps](docs/distribution.md#upgrade-a-source-install). The checks `submodule_uncached` and `submodule_changes` and the sweep member `submodule_uncached` are new, and some fixed detail and hint texts changed.

| Case | 0.6.0 | 0.7.0 |
| --- | --- | --- |
| Receipt, departure or sweep with a recorded submodule commit on no cached remote branch | 0 | 1 |
| The same with a submodule without a cached remote branch, or a shallow one where the commit is not found | 0 | 2 |
| Receipt with submodules in a commit of more than about 149,000 files | 2 | 0 or 1 |
| Departure from a Git hook or alias in a linked worktree with a local remote | 2 | 0 or 1 |
| Departure when Git does not finish checking a remote that is a folder | 0 | 2 |

### Handing in

- Receipt checks submodules in commits of any size (#463).
- A live receipt says that it does not query `http://` or `git://` remotes and suggests an `https://` or SSH address, instead of `remote unavailable` (#491).
- Receipt no longer suggests a push when another configured remote already has the commits, as last seen. It asks for the submission remote with `--remote NAME` (#506).
- A missing required file below a submodule or a symbolic link says so (#493), and one found only in a subfolder of the commit gets a hint (#494).

### Before you leave

- Departure no longer counts a folder remote as another copy when Git does not finish checking it (#515), or a branch as published when the commit list from Git is cut short (#513).
- Departure recognizes published branches from Git hooks and aliases in a linked worktree with a local remote (#497), and counts branches whose cached upstream is gone apart from those that never had one (#504).

### Coming back

- Resume says when the saved branch no longer exists (#487). After a detached pause it asks for a new branch only when no branch or tag contains the saved commit (#488). A missing saved commit also points to unfetched branches (#489).
- Resume and sweep look for a lost saved commit faster in repositories with many refs (#467), and do not call it unreferenced when a folder of refs cannot be read (#468).

### Installation, help and JSON

- The installation guide gives complete commands to check, install and remove a published archive or Debian package (#483), and native archives ship a README that matches their content (#485).
- `j spec check`, doctor and the dashboard name `GIT_DIR` when they start inside a bare repository layout (#498).
- Every member of the saved and current project objects in JSON is documented (#499).

## [0.6.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.6.0) — 2026-12-25

### What you will notice

- **Safer hand-ins.** `j receipt` warns when your local tag differs from the server, when a local branch has commits the server lacks (#239, #304), when a folder or submodule was recorded without its files (#240, #305) and when a link leads outside the project (#329). Resume and sweep say when no branch or tag holds the commit you paused on any more (#407).
- **Fewer false clean answers.** Departure, sweep and receipt report damaged, unreadable or misplaced Git data as UNKNOWN instead of describing another project (#231, #297, #306).
- **One project, from anywhere.** Use `j departure --project NAME` and `j forget --project NAME` from any folder. In the dashboard, press **c** to see what changed in commits since a pause.
- **Less waiting and guessing.** Sweep starts about half as many Git processes (#268), and an unused Git LFS setup no longer makes checks incomplete (#139).
- **Clearer messages.** Failures name the cause and often the next step (#327, #330), and `-h` works wherever `--help` does (#250).

### Compatibility changes

Saved pauses, the project index and valid checklists keep their format. To replace a 0.5.0 source install, follow the [upgrade steps](docs/distribution.md#upgrade-a-source-install).

These exit codes changed:

| Case | 0.5.0 | 0.6.0 |
| --- | --- | --- |
| `j forget N` with no such number | 2 | 1 |
| `j resume` when current changes cannot be read | 0 | 2, after the report |
| `j resume` with an inherited Git variable such as `GIT_DIR` | 0 or 1 | 2 |
| `j receipt --require` or `--spec` when the server lacks the branch or tag | 2 | 1, and the rules are SKIPPED |
| `j receipt` when the remote is this same repository | 0 | 2 |
| Receipt, departure and sweep with a global filter that no file selects | 2 | 0 or 1 |
| Receipt or departure with a committed link that leads outside the project | 0 | 1 |
| Receipt, departure or sweep with a submodule url that leads to a local path | 0 | 1 |
| `j dashboard` with a damaged `.git`, plain or `--json` | 0 | 2 |
| `j doctor` in a shallow clone, or with a refused Git variable | 0 | 1 |
| `j doctor` in a clone whose branch has an upstream and a second remote is configured | 1 | 0 |
| `j doctor` when `.git/HEAD` contains an invalid value | 0 | 2 |
| `j departure` with a branch without an upstream on a commit already on a cached remote branch | 2 | 0 |
| `j forget --all` when `sessions.v1` is damaged | 2 | 0 |
| `j spec validate`, `j spec check` and `j receipt --spec` with a quoted name, a trailing comment or an invisible character in `forbid` | 0 | 64 |
| `j spec check` with `forbid` naming a path inside a committed submodule | 0 | 2 |
| `j spec check` started inside a bare repository, without `GIT_DIR` | 0 | 2 |
| `-h` after a command | 64 | 0 |

Other exit codes also changed, in either direction, where commands check more evidence or validate settings more strictly. In particular:

- `j pause` saves nothing and returns 2 when inherited Git variables point at another repository, or after 10 seconds of waiting for another writer.
- Git and SSH are found through absolute PATH entries only.
- A live receipt ignores the `uploadpack` setting of a local remote. It does not query an HTTPS remote when the repository's settings would save cookies.
- A ref missing from an HTTPS reply is a failure only when a Git server answered. Otherwise it is UNKNOWN and returns 2.
- A `JALONNE_GIT_TIMEOUT` that is not a whole number from 1 to 600 returns 64.
- There is no native archive for Intel Macs in this release. [Build from source](docs/distribution.md#install-from-source) instead.

In scripts:

- Check the exit code first. Treat 2 as incomplete, never as success. SKIPPED never means passed.
- Accept new JSON members, new check IDs and unknown [`error_code`](docs/specifications/codes.md) values. The schema number stays 1.
- Read `id`, `status` and `exit_code`, not the wording of `detail` or of error messages.
- Use `--json` for `j resume --changes`, since its text now shows readable UTF-8 names.
- Run `resume` and `sweep` outside Git hooks, which set Git variables.

### Handing in: `j receipt`

- Warn in `receipt --tag` (exit 1) when the tag in your clone is not the revision advertised by the remote, for example after a rejected tag push.
- Warn in receipt when the local branch named by the target has commits that the server lacks (#239), and when the submitted commit records an embedded repository without its files (#240).
- Warn in receipt when any local branch that tracks the target has commits the server lacks (#304).
- Warn in receipt and departure when a committed symbolic link leads outside the repository (`outside_links`). A commit with such a link now exits 1 (#329).
- Say in receipt when the server advertises no `HEAD` (`server_head`), so a plain clone would check out no files (#326).
- Say in receipt when a required file is only a Git LFS pointer (`lfs_content`) (#325).
- Warn in receipt when Git does not check the certificate of an HTTPS remote (#300), and document how to trust a school certificate.
- Warn in receipt, departure and sweep when a declared submodule url leads to a local path or inside the repository (#305). Sweep JSON gains `local_submodules`.
- Name the next safe step in receipt after an unadvertised ref, an ahead, behind, divergent or different revision, and for remotes with different fetch and push addresses (#327).
- Suggest fetching the target ref when `receipt` cannot inspect the advertised commit because it is missing locally. Status and exit code are unchanged (#244).
- Explain in `receipt` when `--expect` was given the object ID of an annotated tag instead of its commit ID.
- Report in `receipt` whether the advertised commit contains submodules (`submodule_links`) and that ignored files are not inspected (`ignored_files`).
- Say in receipt when a local tag on HEAD was not checked (#241) and when the remote is a local path (#242). Both rows are SKIPPED and keep the exit code.
- Say in receipt that the selected remote is not configured in this repository (#246).
- Add a hint to a missing required file when the reason is certain: different letter case, ignored, or not in the inspected revision (#243).
- Say in receipt and `j spec check` when a required path is a directory, a symbolic link, a submodule or not executable (#330).
- Explain up to 64 missing files with a fixed number of Git processes (#356).
- Accept `--require=PATH` in `receipt`, also for a file whose name starts with two hyphens (#168).
- Accept a `--require` path with decomposed accents when Git finds the file (#264).
- Say in receipt that the current commit is unreadable, instead of "no local commit" (#226).
- Explain in departure and receipt a HEAD whose branch name differs from the stored branch only by letter case (#267).
- Exit 1 instead of 2 when the remote does not advertise the requested ref and `--require` or `--spec` is used. Path and checklist checks are then SKIPPED.
- Follow Git precedence in `receipt` when a remote setting has several values, such as a global `remote.pushDefault` and a local override.
- Leave an inferred receipt target UNKNOWN when push refspecs or `push.default` send the current branch to another ref. Name the target with `--branch` or `--tag`.
- Ignore unrelated remote refs that only end with the receipt target, and say why no target could be chosen.
- Report a receipt remote as UNKNOWN when it is the inspected repository, including linked worktrees and checkouts sharing refs.
- Report a bundle remote as UNKNOWN because it cannot receive pushes.
- Report `--require` paths as UNKNOWN when Git returns a malformed tree listing.
- Reject malformed, duplicate or branch-peeled remote-advertisement records instead of treating ambiguous target evidence as exact.
- Mark a live receipt incomplete if the resolved Git destination changes or disappears during inspection.
- Recheck staged, modified and untracked counts after receipt inspection. Persistent drift adds an UNKNOWN snapshot and returns exit 2 without exposing the second sample.
- Use your own `ssh` command from the environment or global Git configuration in live receipts, without prompts. Repository settings, relative paths and options that start programs are refused and reported in `ssh_command`.
- Always run the standard upload-pack for a local remote in a live receipt, and do not query an HTTPS remote when the repository's settings would save cookies.
- Say when a receipt check timed out or Git was killed, and run Git wrappers under their own name for saved projects.
- Warn in receipt when a Git operation is unfinished or edits are held in an autostash (#423).
- Stop taking a web page or an empty HTTPS reply as proof that a branch is missing. Receipt then reports UNKNOWN (#427).
- Name different Git object formats in receipt (#428), and suggest `git ls-remote` when the remote is unavailable (#430).
- Document how a live receipt can change credentials saved in a helper (#429).
- Say in receipt and departure when a missing branch may have been merged and deleted, and stop suggesting a push that cannot help when receipt checks another branch than the one checked out (#408, #409).

### Before you leave: `j departure` and `j sweep`

- Run `j departure --project NAME` from anywhere to inspect one trusted paused checkout offline.
- Select saved project names beginning with `-` through the unambiguous `--project=NAME` form.
- Report an unfinished merge, cherry-pick, revert, am or rebase and its autostash in departure and sweep. A stash ref that exists but cannot be read is UNKNOWN instead of none.
- Warn in departure and sweep when an embedded Git repository is recorded without its files and without a usable path and url in `.gitmodules`.
- Warn in departure about local tags whose commit is missing from every cached remote branch, and about tags on a file or a tree. Tags are counted, not named.
- Say in `j departure` how many other branches are published only to a local path. The new `other_remotes` row is SKIPPED and leaves the exit code unchanged (#348).
- Stop treating a match with the cached upstream as another copy when that remote's fetch or push address is this same repository or one of its worktrees. Departure reports WARNING and sweep REVIEW, exit 1. Sweep JSON rows gain `upstream_same_repository` (#347).
- Stop passing a tag in `j departure` when only the cached refs of this same repository hold its commit. Such refs no longer count for a hosted remote whose name is a prefix of the other. Remotes that cannot be compared leave the tags UNKNOWN (#381).
- Do not accept in departure and sweep a match with a cached ref that a remote leading back to this repository also writes (#381).
- Say in departure and sweep when the cached upstream is a local path or `file://` remote, without printing it or changing the exit code. Sweep JSON gains `upstream_local_path`.
- Clarify in sweep and departure that the cached upstream may differ from the push destination.
- Say in sweep that local tags are not inspected, even for CLEAN projects, and that departure checks them (#227).
- Stop alerting in departure for branch commits that a cached branch of any configured remote already contains, and for the bare repository behind linked worktrees.
- Distinguish in departure a clone without a remote from a branch without a cached remote copy (#247).
- Say in departure when the only other worktree entries look stale, and suggest reviewing `git worktree list` before pruning.
- Do not suggest in departure pruning a worktree that may belong to Windows Git (#363).
- Say why departure and sweep evidence is unknown. Name the inherited Git variable that blocks a saved-project inspection, never its value.
- Report UNKNOWN in departure when Git omits a branch, tag or linked worktree that it cannot read.
- Report an unreadable current commit separately from a missing worktree in `j sweep`. The new JSON reason is `commit_unreadable`. The row stays UNKNOWN and the command still exits 2 (#322).
- Suggest the next commands in `sweep` and `resume` when a branch or commit changed since the pause (#201).
- Inspect worktrees again when a clean or process filter is configured but no tracked or untracked path selects it, as with a global Git LFS setup (#139). No filter program runs. Receipt, departure and sweep can then exit 0 or 1 instead of 2.
- Inspect each paused project in `j sweep` with about half as many Git processes, 12 for a clean one. A row is now also UNKNOWN when the upstream name, the shallow state or the submodules in the index change during the inspection (#268).
- Agree on shallow clones across commands. Equal commits match in departure, sweep and the dashboard; departure no longer claims ahead, behind or diverged from cut history. Doctor names a shallow clone and returns 1.
- Show unmerged paths as conflicts in receipt, sweep, pause, resume and the dashboard, even when the worktree scan is unavailable. JSON gains a receipt `conflicts` check and a `conflicts` field on current snapshots; existing counts are unchanged.
- Warn and return at least 1 in departure and receipt when the surrounding repository ignores the current directory. `j pause` prints a warning. Run receipt from the project root if you start it in an ignored build directory.
- Report UNKNOWN in departure, receipt and sweep when a submodule repository has no readable commit, as after `git init` in its folder. Departure and receipt gain the check `submodule_commit`, sweep JSON gains `submodule_no_commit` and a reason of the same name (#320).
- Report UNKNOWN in departure, receipt and sweep when a submodule folder holds files but no usable `.git`, because Git never compares them. Sweep JSON gains `submodule_files` (#306).
- Refuse to describe or save the outer project from inside such a folder: departure, receipt, `j pause` and the dashboard exit 2 (#306).
- Refuse in departure, receipt, pause, resume, sweep, the dashboard and `j spec check` to describe an outer repository when a nearer `.git` is damaged (#231, #297).
- Confirm in departure, receipt and sweep, after the last scan, that Git still uses the same repository (#231).
- Refuse a checkout whose `core.worktree` or `GIT_WORK_TREE` names a directory elsewhere, or a parent that is another repository's checkout. Departure and receipt report UNKNOWN; `j pause` saves nothing and returns 2.
- Report UNKNOWN in departure, doctor and sweep when an object store the clone borrows from, as with `git clone --reference` or `--shared`, is unavailable.
- Report changed submodule pointers and edits hidden by index flags, and count more than 1 MiB of tracked or untracked paths.
- Report UNKNOWN when Git cannot read part of a worktree, and ignore Git graft files in history checks.
- Detect a `.git` file rewritten during an inspection, and rescan a worktree before sweep reports CLEAN.
- Report new files whose names differ from tracked files only by case when `core.ignoreCase` contradicts the filesystem.
- Pin named departure checks to the opened worktree and report incomplete evidence if its saved path changes during inspection.
- Recheck the departure snapshot before reporting success so a persistent branch, commit or worktree-count transition leaves evidence incomplete.
- Pin sweep and interactive review to each opened worktree so a path replacement cannot produce a clean result.
- Show no current data in sweep for a worktree that changed during its inspection (#276).
- Say in departure when the commits of a detached HEAD are on no branch, and how to keep them (#412).
- Keep a branch comparison in departure UNKNOWN when Git warns that it skipped something, and use one rule in departure and sweep for remotes that share a cached ref (#441, #442).

### Pausing and coming back: `j pause`, `j resume` and `j forget`

- Remove a single saved session with `j forget --project NAME`. Resolve the name under the writer lock so a concurrent pause cannot change the selected position.
- Name an unfinished merge, rebase or similar operation and edits held in autostash in pause, resume and the dashboard. Their JSON gains `operation`. Exit codes and saved sessions are unchanged (#349).
- Warn when pause clears a note or drops the oldest saved project (#97).
- Warn when `j pause --keep-note` finds no earlier entry for this path (#352).
- Name the compared project in `j resume --changes` (#202).
- Show printable UTF-8 file names unchanged in plain `j resume --changes` output. Control characters, bidirectional controls and invalid bytes stay escaped, and JSON is unchanged (#261).
- Show the lines of a multi-line note in resume and the detail view, and a break marker in the sweep preview (#141).
- Say in resume and in the saved context view that the current commit is unreadable, instead of calling an intact worktree unavailable (#226).
- Keep the saved commit when Git cannot read the current one. `resume --path` and departure still help recover the project.
- Return exit 2 from `resume` when the current changes cannot be read, for example with a global Git LFS filter or a damaged index. The note and revision are still shown, and `--path` is unaffected (#184).
- Return exit 1 when a saved worktree selected by ordinary resume is absent or replaced, while keeping inspection, process and I/O failures at exit 2. Text, JSON and schemas are unchanged.
- Return exit 1 when `forget` selects no saved position or no unique project, without changing saved history or worktrees. Reserve exit 2 for storage and I/O failures.
- Name the project that `j forget` removed, report how many entries `--all` removed, and name the storage failure when a removal fails (#203).
- Let `j forget --all` clear a damaged history (#133) and erase temporary files left by an interrupted save, which could keep notes on disk (#132).
- Erase note copies left by interrupted saves when forgetting one project (#353).
- Say on standard error that saved history was changed when `pause` or `forget` cannot print its result. The exit code stays 2 (#209).
- Refuse to pause when inherited Git variables point at another repository, and leave history unchanged. Variables that match the current worktree, as in most hooks, still work (#183).
- Say in pause, departure, sweep and resume when Git is missing or older than 2.45 instead of blaming the repository (#245).
- Skip the working tree scan in `j resume --path`, so a slow `git status` cannot delay it (#269).
- Refuse in `j resume --path`, as in `j go`, a path with invalid UTF-8 or a character that is not printable or controls text direction. Both now also refuse U+061C, U+200E and U+200F (#211).
- Accept in resume, sweep and `departure --project` a saved worktree whose `.git` is a symbolic link. Replacing the link or its target during the inspection makes the result unavailable or UNKNOWN (#276).
- Pin resume, path lookup and committed-path comparison to the opened saved worktree so a path replacement cannot mix or disclose evidence from another checkout.
- Say in resume and sweep when no branch or tag contains the commit saved at pause, or when it is missing from the checkout. JSON gains `saved_commit`, and `resume --changes` the code `saved_commit_missing` (#407, #435).
- Say in resume and sweep that `j pause --keep-note` replaces the saved branch and commit (#436).
- Say what is at an unavailable saved path and what to do next (#415).
- Warn in pause, resume and the dashboard about submodule folders that Git cannot compare. Their JSON gains `submodule_files` and `submodule_no_commit` (#424).

### Saved data

- Keep history and project reads working while another command saves or forgets, instead of reporting unsafe data (#81).
- Sync the state directory after replacing or removing history (#94).
- Keep session and project-index writes available when a crashed writer left its PID-named temporary file, without deleting the collision.
- Fail state updates with exit 2 under a filesystem quota or file-size limit, preserving the previous snapshot and removing the failed write's temporary file.
- Give up after 10 seconds with exit 2 when another process holds the history lock, instead of waiting silently (#142).
- Save state under a restrictive umask: new state directories and files always get modes 0700 and 0600 (#206).
- Follow a symlink in the `HOME` or `XDG_STATE_HOME` path when only root can replace it, such as `/home` to `/var/home`. A symlink you created in your own directory is still refused (#207).
- Save state and use `j go` below directories that grant search but not read permission (#95).
- Name the storage failure in pause, recent, resume and scan when it is known (#96).
- Say in pause, forget and doctor when the state filesystem does not support file locks, with the code `no_locks` in JSON (#350).
- Name the cause of unreadable history in the dashboard and sweep, and point to the way back (#351).

### Dashboard and terminal

- Press **c** in the dashboard to page through committed path changes for the highlighted pause. Try it in the [30-second demo](docs/demo/README.md).
- Show that `j -i` is checking while it starts and while **r** reloads, instead of an empty terminal or the old list (#357).
- Name merge conflicts in the interactive saved context, also when other counts are unknown (#358).
- Keep file names visible when long committed paths are clipped in the dashboard (#175).
- Keep alert counts, revisions and warnings visible in the interactive departure and saved context views, and page the rest.
- Show when the dashboard snapshot was taken, label saved statuses `at pause` and name the worktree checked by **d**.
- Cancel departure, saved context and reload with Esc, q or Ctrl-C. Resizing while output is stalled no longer ends the session with exit 2.
- Render combining accents, and distinguish projects that share a folder name in the dashboard and sweep.
- Report a repository that Git cannot inspect, including one with a missing HEAD commit, instead of `No active Git worktree` or `unborn`. Plain and JSON dashboard output return 2, and JSON adds `repository_unreadable`.
- Say that a dashboard option is unknown, or that only one can be used, instead of asking for a terminal. Exit code 64 is unchanged (#345).
- Keep `j -i` open when an arrow key arrives in pieces over a slow connection. Escape no longer quits the main list, use **q**. It still cancels a check or closes a view (#176).
- Keep text pasted into `j -i` away from the keys and the shell, on terminals with bracketed paste (#359).
- Place the text cursor on the selected project in the interactive list and sweep, for Braille displays, speech tools and magnifiers (#260).
- Name the **f**, **Enter** and **r** keys in the interactive sweep below 66 columns, and show ALERTS in the title when the filter is on below 54 columns (#262).
- Draw alerts and the selected row in the terminal's own text colors, so they stay readable on light backgrounds (#360).
- Start each terminal style from a clean state, so project names use the default color instead of muted gray and dates are never bold. Plain, piped and `NO_COLOR` output is unchanged (#259).
- Keep `j -i < /dev/tty` open on macOS (#266).
- Move by one row with an arrow key or the mouse wheel in opened interactive views. `j` and `k` still turn a page (#432).
- Keep names and change counts readable in the compact view on narrow terminals, and complete in files and pipes (#433).
- Accept Escape pressed twice or held, and Ctrl-C right after Escape, in `j -i`, also during a sweep (#453).

### Checklists: `j spec`

- Add `j spec check --show-paths` to list what made each rule fail. Default text and JSON do not print these names.
- Give the exact reason when a checklist line is refused, with the earlier line number for duplicates (#337).
- Hint when a passing `forbid` rule has a match in different letter case (#336).
- Accept a checklist that starts with a UTF-8 byte order mark, instead of reporting `expected jarvis-spec 1` for a line that looks correct (#169).
- Reject trailing comments and names wrapped in quotes in `forbid` rules. Both used to pass without matching anything.
- Reject `forbid` rules that contain an invisible character, or that start or end with a Unicode space or a joiner. Compare a `forbid` operand holding an inner Unicode space, joiner or variation selector by appearance, so it cannot pass while a name that looks the same is committed.
- Report `forbid` paths inside a submodule as UNKNOWN with exit 2, and add a SKIPPED `submodules` row to `spec check` when submodule contents were not inspected.
- Add an UNKNOWN `tree_listing` row when the Git tree listing is incomplete, and name the 1 MiB limit when it is the cause.
- Explain why `spec check` cannot resolve a commit: Git older than 2.45 or unusable, no repository, or an unavailable commit.
- Check rules and forbidden paths in commits of any size. A listing above 1 MiB no longer leaves every rule UNKNOWN (#446).
- Hint at required and forbidden names that differ only by the stored form of an accented letter (#444).

### Finding projects and shell integration

- Ignore trailing slashes in `j find` and `j go` queries, so a directory name or path completed by the shell matches (#164).
- Tell apart a missing project index, a scan without projects, a query without matches and an ambiguous `j go`. Exit codes and JSON are unchanged (#165).
- Rank a whole path suffix above partial matches in `j go` and `j find`, whatever its ASCII case (#84).
- Match accented Latin letters in `j find`, `j go` and `--project` in both Unicode forms when no name has the same bytes (#263).
- Skip entries that vanish during a scan (#104) and name the check that stopped `scan`, `find` or `go` (#105).
- Index the checkouts beside a `.bare` repository instead of the directory that contains them (#197).
- Skip one file lookup per regular file or symbolic link in `j scan` when the file system already reports the entry type. The index is unchanged (#270).
- Keep `j` completions in Fish 4, which bundles its own completion for a command named `j` (#230).
- Complete file and directory arguments in Zsh (#108), and document a Bash setup that avoids process substitution (#109).
- Return to the starting directory with `cd -` and `prevd` in Fish after `j go` (#341).

### Help, Git and `j doctor`

- Use `-h` wherever `--help` is accepted (#250). Use `j spec validate ./-h` for a checklist named `-h` and `j pause -- -h` for a literal note. Reload the `j init` function to use `j go -h` in an existing shell.
- Show help for all `spec` subcommands with `--help` or `j help spec SUBCOMMAND`; use `./--help` to validate a checklist with that name.
- Say to use a space when `receipt` or `spec check` gets an option as `--branch=main` or `--commit=ID`. The value is not repeated and the exit code stays 64 (#346).
- Name the refused option and its expected form in `receipt` and `spec check` usage errors, without repeating the value (#249).
- Set `JALONNE_GIT_TIMEOUT` from 1 to 600 seconds when a slow filesystem needs more than the ten seconds allowed for each Git call (#208). Any other value returns 64. Departure names the variable after a timeout and no longer repeats a scan that failed.
- Do not count time spent stopped or asleep toward the Git time limit (#146).
- Name in `j doctor` the version of a too old Git, or say that none was found (#361). Do not ask to install Git when it cannot start, for example with a broken user configuration (#382). Receipt and `j spec check` follow the same rule (#391).
- Point to `j doctor` in departure, receipt, `j spec check` and `j pause` when Git refuses to open a repository (#366).
- Report UNKNOWN in `j doctor` and `j spec check` inside a submodule folder that holds files but no `.git`, instead of describing the outer project (#319).
- Report UNKNOWN and exit 2 in `doctor` when a `.git` entry exists but Git cannot open the repository (#85).
- Fail the `doctor` worktree check when a damaged `.git` makes Git use a repository above it (#228).
- Detect in doctor and the dashboard a damaged clone below a bare repository, and follow Git's `GIT_CEILING_DIRECTORIES` rules in the dashboard.
- Fail in `doctor`, in a new `metadata` check, when Git cannot read the index or HEAD tree. Trees that a partial clone has not fetched are UNKNOWN (#185).
- Fail in `doctor` when the state directory lies inside the current worktree (#96), or when an unwritable location or an unusable lock would stop a save (#106).
- Warn in `doctor` about inherited Git variables that saved-project commands refuse (#107).
- Ignore remotes without a URL in `doctor` (#196), and accept several remotes when the current upstream already selects one (#191).
- Require complete, well-formed Git replies in `doctor`. Truncated or malformed output produces UNKNOWN and exit 2 without relaying private Git bytes; schema 1 is unchanged.
- Accept cached upstream counts only from a complete `<ahead>\t<behind>\n` Git reply. Malformed output leaves the cache unknown without relaying private Git bytes; dashboard and sweep schemas are unchanged.
- Look for Git and SSH in absolute PATH entries only. Relative and empty entries, such as `.` or one left by an unset variable, are skipped (#299).
- Select a bare repository only when it is named with `GIT_DIR`. `j spec check` started inside a bare repository now needs it, and a `.bare` directory below a `.git` is UNKNOWN without it.
- Refuse saved-project inspections when inherited Git settings could select the wrong metadata. Keep Git configuration probes consistent with worktree checks.
- Refuse inline Git configuration overrides (`GIT_CONFIG_COUNT`, `GIT_CONFIG_KEY_*`, `GIT_CONFIG_VALUE_*` and `GIT_CONFIG_PARAMETERS`) before inspecting a saved worktree. Saved state, privacy behavior and JSON schemas are unchanged.
- Write no Git objects when inspecting a repository with a sparse index. Counts are UNKNOWN when only a write could establish them.
- Write no Git object from doctor in a repository with a sparse index and Git 2.45 (#324). CI now runs the tests with musl, Git 2.45 and Python 3.9 (#145).
- Say when Git timed out, was killed or could not start in pause, resume, spec check and departure. JSON uses the code `query_failed` (#447).
- Name the cause and a working next step in every command when local changes cannot be counted (#413).
- Name the state file and its documented location when a message asks to back it up or repair it (#414).
- Report UNKNOWN in `j doctor` when Git prints an error but continues, as with a damaged commit-graph (#454).
- Say that the current folder was deleted or replaced instead of blaming the repository (#458).

### Scripts and JSON

- Add a stable `error_code` to JSON failures, from one [documented list](docs/specifications/codes.md). Scripts must accept unknown codes (#254).
- List the check IDs and statuses of `departure`, `receipt` and `doctor`, and the JSON errors of every command (#126, #127).
- Report a cleared note or a dropped project in `j pause --json` (#256).
- Give the cause of each UNKNOWN row in `j sweep --json` as `reason`, and tell a failed Git query from a missing upstream in the plain report (#257).
- Add `state_exists` to recent, sweep and dashboard JSON to tell a missing state directory from an empty history (#258).
- Add byte-exact `*_hex` members to session, scan and find JSON for paths, branches and notes that are not valid UTF-8 (#134).
- Preserve non-printable Unicode scalars above U+FFFF in JSON output by escaping them as UTF-16 surrogate pairs.
- Keep `offline: true` in sweep JSON when session inspection cannot start.
- Return exit 2 when standard output cannot be written, including when a pipe closes early, so `pipefail` can detect truncated output.

### Installation, packaging and project

- Try `make demo-receipt` from source to see how a successful push to main can leave a submission tag without a required file.
- Require macOS 13.0 or glibc 2.34 for packaged binaries, and stage one verified manifest with an additional ARM64 Debian package (#114, #115).
- Document a safe `make install` upgrade from 0.5.0 (#112).
- Say after `make install` or `scripts/install.py` when the directory is not on `PATH` or `j` resolves to another file (#248).
- Harden packaged binaries. Release packaging fails when the compiler lacks a hardening option unless `--allow-missing-hardening` is given; source and Homebrew builds are unchanged (#113).
- Ignore inherited compiler, linker and Make settings when packaging, and print the compiler and flags used. Put options a custom toolchain needs in `CC` (#144).
- Build distribution snapshots from the repository containing the packager, ignoring replacement refs and inherited Git repository selectors while continuing to exclude staged and local changes. Disable lazy fetching and fail if a committed HEAD blob is missing locally.
- Test the Homebrew release with the tests and checklist it shipped with, and document the full release sequence (#251, #252).
- French guide: walk through a tagged submission, and explain that a pause stays on one machine (#234, #236).
- Document that a checkout replaced at the same path after a pause is accepted, and that a live receipt never asks for credentials (#272, #273).
- Cover `--project`, refused Git variables and exit codes in the README, quickstart and French guide (#123, #124, #125).
- State the Git 2.45 and Python 3.9 minimums and the limits of musl support (#145).
- Make sanitizer findings fatal and require Zsh and Fish in CI (#86, #110, #111).
- Add `make fuzz`, which mutates parser inputs under AddressSanitizer and UndefinedBehaviorSanitizer, and run it in CI (#222).
- Test departure, sweep and damaged Git replies that must stay UNKNOWN, stopped Git helpers, terminal signals, saved state refusals and repository programs that must not start.
- Test rules on symlinks and submodules, and receipt when HEAD or the branch moves during the remote query.
- Keep the documented coverage test running through the deliberate state file-size limit while checking Jalonne's own stderr (#220).
- Keep background Git maintenance out of test fixtures (#293), and run the test scripts in parallel with `make -j test` (#294), also in CI.
- Correct the French guide: merge a draft branch before the hand-in, check every push address, prepare credentials before a live receipt, and act on lines that leave exit 0 (#417, #418, #419, #420, #421).
- Explain what a passing `j spec check` does not tell, and which minimum versions CI tests (#449, #450).
- Keep packaged Linux executables within the documented glibc 2.34 limit, and check it in CI for every pull request (#459).
- Let the archive installer follow trusted links above `bin`, so the default prefix works when `HOME` is below a system link. A refusal names the link (#333).
- Keep the archive installer in the `bin` directory it checked. If the directory is replaced before `j` is put in place, the installer stops, leaves any existing `j` unchanged and says so (#393).

## [0.5.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.5.0) — 2026-12-21

- Add `j resume --changes` to compare committed paths offline by saved project name or number. It omits notes, file contents and uncommitted changes.
- Report the two full commit IDs and path statuses with `--changes --json`. Keep the existing resume output and session file format compatible.
- Cover the exact byte and rule limits of a checklist. Thanks to [dantebo3010](https://github.com/Fallrod2/Jalonne/pull/10) for the tests.

## [0.4.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.4.0) — 2026-12-21

- Check the latest local commit offline with `j spec check FILE` or select a specific commit with `--commit OID`. Text and JSON identify the scope and the physical line of each rule.
- Treat malformed tree metadata as incomplete evidence for both local and live checklists. Preserve receipt schema 1 and the meaning of `receipt --offline`.

## [0.3.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.3.0) — 2026-12-21

- Introduce the Jalonne name in the terminal, documentation and demo. The `j` command, JSON contracts, saved data and checklist format remain compatible.
- Move the upstream repository to [Fallrod2/Jalonne](https://github.com/Fallrod2/Jalonne). Use the [new Homebrew formula](docs/distribution.md#homebrew) for stable installations.
- Name new archives `jalonne-*` and the Debian package `jalonne-cli`. The installer also accepts previous native archive names.
- Select a saved worktree with `j resume --project NAME`. A path suffix can distinguish projects with the same name.
- Refresh a snapshot with `j pause --keep-note` or read a note from a pipe or redirected file with `j pause --stdin`.
- Add a Homebrew tap for the stable source release and verify installation, testing, audit and removal on macOS.
- Show the physical line and a short reason for an invalid checklist rule in both `j spec validate` and `j receipt --spec`. Diagnostics omit user input and stay on stderr.

## [0.2.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.2.0) — 2026-12-21

- Enable Darwin declarations in macOS builds for safe file handling and terminal resize events.
- Pin gzip compression across build hosts and test archive headers for reproducible checksums.
- Added an interactive sweep with alert filtering, per-project evidence, opt-in note display and cancellation. Run make demo for an isolated walkthrough. Improved compact terminal layout.
- Initial C17 j receipt implementation with text, JSON, offline inspection, explicit branch or tag selection and required regular files.
- Added deterministic checks and a local-only Git integration suite. See docs/audit/performance.md for validation limits.
- Added pause, resume, recent and forget with private local snapshots, changes since pause and JSON output. Shared passive worktree inspection with receipt.
- Running j now shows the offline dashboard. Use j --help for the command list, j -i for interactive browsing and j --json for automation.
- Added offline departure checks, including d in the interactive dashboard, and explicit rules for required, executable and forbidden paths via j spec and j receipt --spec.
- Recheck branch identity and inferred target during receipt. Suppress cached counts on shallow history or local upstream branches.
- Bound local Git transports, reap interrupted children and handle closed standard descriptors. Batch required path checks while preserving their order.
- Added an explicit local project index, fuzzy lookup, safe shell jumps and static Bash, Zsh and Fish completions. Added offline diagnostics, a multi-project sweep of paused sessions, command-specific help and version output.
- Added optional receipt --expect for comparing a live target to a previously verified full commit ID.
- Added user installation and removal, verified native archive installation, reproducible candidate builds, optional Debian packaging and a Homebrew formula generator.
- Added Linux and macOS verification workflows, security and contribution guides, a French guide and a replayable terminal session. Package checks exercise the example and compare the recording on Linux.
