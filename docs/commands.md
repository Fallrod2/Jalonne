# Command reference

Run `j` for the offline dashboard or `j -h` for the command list. Every command accepts `-h` or `--help` as its only argument. For example, `j receipt -h` and `j receipt --help` print the same help and exit 0. Combining a help request with other options, as in `j receipt -h --json`, returns 64.

Launching `j` with an empty argument vector (no program name) opens the same offline dashboard as running `j` without options.

All commands return 2 if their standard output cannot be written. This includes a pipe that closes early, allowing shells with `pipefail` enabled to detect truncated output. Pause and forget then also say on standard error that [saved history was changed](workspace.md#when-storage-fails).

In scripts, use `--json` and match the [stable error codes](#json-errors) instead of message text.

## Git time limit

Each Git call is stopped after ten seconds and the evidence it would have supplied stays unknown. If a large worktree, a network home or a cold disk needs longer, set `JALONNE_GIT_TIMEOUT` to a whole number of seconds from 1 to 600:

    JALONNE_GIT_TIMEOUT=60 j departure

If the slow check is `remote_commit` in a live receipt, a longer limit rarely helps: the server, a proxy or a login helper did not answer. Some Wi-Fi networks drop SSH connections without a word. Run `git ls-remote origin` with your remote first. If it hangs too, try another network, or the server's `https://` address instead of SSH. Raise the limit only if that command answers after a long wait. The line has a hint that says this.

The limit applies to each Git call, not to the whole command, so a command that makes several calls can take several times as long on a stalled filesystem. Time during which `j` is stopped, for instance with Ctrl-Z, or the machine is asleep does not count, apart from at most 0.2 seconds per interruption. An unset or empty variable keeps ten seconds. Any other value returns 64 with a message on stderr and nothing on stdout. Help, `--version`, `init` and `completion` ignore the variable. In the interactive view, Escape, q and Ctrl-C still interrupt a check before its limit.

Git ignores an invalid trace2 target, such as a literal `~/trace.log` in `trace2.eventTarget`. Its warning does not make a successful check UNKNOWN. Use an absolute path if you want the trace.

## Dashboard

    j [--plain | --json | -i]
    j dashboard [--plain | --json | --interactive]

The current worktree is inspected once. Ahead and behind counts use the local upstream ref, which can be stale. `Upstream may be only a local rewrite` replaces them when [git filter-branch](departure.md#rewritten-history) changed that ref here. `Upstream updated by fast-import` means the last update was an import, possibly by a remote helper. Use `j receipt` to check the server. `No upstream evidence` means that Git found no cached remote upstream. `Upstream not compared` means that there is one, but that Git could not count the commits, for example in a shallow clone or after a timeout. `Upstream unknown` means that Git did not finish looking for it or for the fetch settings. `Upstream left out by the fetch settings`, or `Upstream not fetched` on narrow displays, means that a [negative refspec excludes](departure.md#branches-that-a-negative-refspec-excludes) the branch: its cached copy can be out of date, so no counts are shown and NEXT suggests `j departure`, which explains the setting. In JSON, cached_upstream is null in all these cases. The recent section shows saved snapshots. If the saved history cannot be read, it says whether damage, permissions or the state location is the cause, and NEXT names `j recent`, which explains what to do. Its status column, headed `at pause`, holds what `j pause` recorded. From 62 columns, the last column gives the month, day and time for pauses in the current year and the full date for other years. The project may have changed or disappeared since. Only the five newest are shown in the compact view. Use `j recent` for the complete list. A tilde marks clipped text. The compact view never clips the current counts: it moves those that do not fit to another line. Below 38 columns it also puts the project, branch, commit and counts on separate lines, and each saved branch and status under its project. A file or a pipe has no width, so names are complete there. When projects share a folder name, the current worktree, saved rows and opened views show the shortest path suffix that tells them apart. A narrow column may shorten that suffix around a tilde; the row number stays authoritative. Printable combining marks stay with their base character, while control characters, bidi overrides and invalid bytes show as ?. The marks U+061C, U+200E and U+200F show as `\u061c`, `\u200e` and `\u200f`, respectively. Counts on narrow displays use S for staged, M for modified and ? for untracked. Unmerged paths are named first as conflicts. Each one also counts as staged and as modified. A line under the counts names an [unfinished Git operation](workspace.md#unfinished-git-operations) and edits held in autostash, or says that the operation state is unavailable. Another line warns about [submodule folders that Git cannot compare](departure.md#submodule-folders-without-a-usable-git), and NEXT then suggests `j departure`. Narrow displays shorten both. An interactive view of 14 rows has room for one of them and shows the operation. If the history is readable and an operation is unfinished, NEXT then suggests `git status`, or `j departure` when the state is unknown. A saved context names them on its Current line only, because a pause does not record them.

In a directory below the top of the worktree whose files Git [ignores](departure.md#ignored-directory), a line under the counts says `files here are not in Git`, or `not in Git` on very narrow displays. The counts describe the surrounding repository, so a clean one is not colored as good news, and NEXT is `j departure` unless there is a conflict or an unfinished operation. When Git cannot answer, the line says `ignore check unavailable`, or `ignore unknown`. An interactive view of 14 rows still has room for one line, so an unfinished operation comes first, then this line, then the submodule warning. Each further row shows one more.

The interactive view requires a terminal of at least 38 columns and 14 rows. Move with arrows or j and k. Enter opens a saved context. Enter or Escape returns to the list. Press d to check the current worktree before departure, even when a different saved project is highlighted. Both views keep their key facts on screen: the inspected worktree directory and the number of alerts and unknown checks before departure, or the project, saved and current revisions and any warning for a saved context. The directory on the first line comes from the same inspection as the checks, so it can differ from the list when the folder was renamed or its `.git` changed since the list was read. If that inspection found no worktree, the line says `Current worktree unavailable`. The departure view lists checks needing review first. When the rest does not fit, the footer shows MORE with the row range. In these two views and in the committed paths, j and k turn a page, and an arrow key moves by one row. Many terminals send several arrows for one notch of the mouse wheel, so the wheel scrolls through every row. Paging and resizing reuse the evidence collected when the view opened. Reopen the view to check again. The header's `as of` time is when the current worktree and history were read. Moving, resizing and returning from another view reuse that reading. Narrow terminals omit the year. Refresh with r, which keeps the highlighted project while it is still saved. Another terminal can pause or forget a project meanwhile, so a saved context, the committed paths and a sweep read saved history again when they open. They use the current entry for that exact path. If it was removed, or history can no longer be read, they say so instead. The list keeps its earlier reading until r. Press q to exit. Ctrl-C and Ctrl-Z also exit and restore the terminal. Escape does nothing on the main list. An arrow key can arrive in pieces over a slow connection. If no byte follows Escape within 60 ms, other views treat it as Escape. After a second byte of `O`, the dashboard waits up to another 60 ms for the final byte. After `[`, it waits up to one second for each byte, because the start of a paste can be split there too. An incomplete sequence is ignored. Resizing does not restart these waits. Pasted text is ignored: it neither presses keys nor reaches the shell when the view closes. This needs a terminal with bracketed paste, as most have; elsewhere, and before the first screen appears, a paste still acts as typed keys. If a paste never finishes, Ctrl-C still exits and discards what arrived. Text you type after q stays available to the shell. While a departure check, saved context or reload is waiting for Git, Escape cancels it and returns to the list, and q or Ctrl-C exit. A cancelled check is cleared, a cancelled reload keeps the previous list, and other keys pressed during the wait are ignored. A blocking filesystem call can delay cancellation. Inside a pipeline, a shell loop or a key binding, use `j -i < /dev/tty` to read keys from the terminal. Resizing the terminal does not end the session, even while output is stalled. No action checks out a branch. The compact view never waits for input. After each complete list or sweep frame, the hidden text cursor is on the `>` marker of the selected row, where Braille displays, speech tools and magnifiers can follow it. Without a selected row, and in the other views, it is on the first cell of the screen. To read the same information line by line, use `j recent` for the list, `j resume N` for a saved context and `j sweep` for the sweep. Pipes and `--plain` use unstyled text, and so does a terminal where `TERM` is missing, empty or `dumb`. There `j -i` returns 64 and names `TERM`. Alerts are bold and the selected row is in reverse video, both in the terminal's own text colors so that they stay readable on light and dark backgrounds. The words and the `>` marker carry the same meaning without styles. Setting `NO_COLOR` disables color, bold and reverse video. The dashboard draws ASCII rules in non-UTF-8 locales or when the locale is unset. UTF-8 path handling and JSON output are unchanged.

While Git is still working, the screen says `Checking locally.` and which key cancels: Ctrl-C while the view starts, Escape once it is open. Several Escapes received together count as one, and Ctrl-C right after Escape exits as it does alone.

Press **c** on the main list to compare the highlighted pause with that project's local HEAD. The [committed paths view](demo/README.md) shows added, modified, deleted and type-changed paths. Working edits, staged changes and saved notes stay hidden. Page with **j** and **k** or the arrow keys. Escape cancels or returns to the same selection. Press **c** again from the list to run a fresh comparison.

Press **s** on the main list to [review all trusted paused projects offline](sweep.md). Use **f** to filter alerts, **Enter** to toggle a saved note, **r** to rescan and **Esc** to cancel or go back. A rescan reads saved history again.

Dashboard JSON schema 1 has current (a local snapshot or null), cached_upstream (ahead and behind counts or null), sessions (all saved projects without notes), history_available, repository_unreadable, and [state_exists](workspace.md#automation) unless the history is unreadable. The members of `current` and of each session are listed in [saved and current project objects](workspace.md#saved-and-current-project-objects). When no state directory exists, sessions is empty, history_available stays true and state_exists is false. A current snapshot adds conflicts, the number of unmerged paths or -1 when unavailable; saved sessions have no such field. The operation member is the same object as in [sweep](sweep.md), or null without a current snapshot or when the state cannot be read. The members submodule_files and submodule_no_commit have the same values as in [sweep](sweep.md), or null without a current snapshot or when the folders were not checked. The member directory_ignored says whether Git ignores the current directory, as in [`pause --json`](workspace.md#automation): true, false or, when Git cannot tell, null. It is also null without a current snapshot, and false at the top of the worktree, where the dashboard does not ask. Cached counts require one complete `<ahead>\t<behind>\n` Git record; malformed or truncated output leaves cached_upstream null and is not copied into diagnostics. Unavailable history sets sessions to null, adds an [`error_code`](specifications/codes.md) and returns 2. A missing repository is normal outside a clone. Invalid options return 64. Reply validation does not change the schema.

If Git cannot inspect the current repository, the text view shows `Git worktree unavailable` and suggests `j doctor`. JSON sets repository_unreadable to true and leaves current null. Plain and JSON output then return 2. Causes include Git missing from PATH, an ownership refusal, a damaged configuration or branch ref, a missing HEAD commit, a configured worktree in another directory, `core.bare` set to true where [an index exists](doctor.md#settings-that-hide-a-checkout), and a timeout. When Git timed out, was killed or could not start, or when even `git version` fails, the text names that cause instead, and after a timeout NEXT names `JALONNE_GIT_TIMEOUT` if the terminal is wide enough. The interactive view shows the same message and still returns 0 when you quit. If Git finds the worktree but cannot read its branch or commit, **d** still opens the departure check. Outside any repository, inside a `.git` directory, in a `.bare` layout and in a bare repository without a `.git` entry in its parents, repository_unreadable is false and the exit code stays 0. Inside a bare repository below such an entry, as in a `.bare` directory beside its `.git` file, Git [refuses to open it](privacy.md) from there: repository_unreadable is true and the exit code is 2, even if the repository is healthy. The text view then says that the folder has a [bare repository layout](doctor.md#bare-repository-layout). The directory that holds the `.git` file is not affected. When Git fails, Jalonne looks for `.git` in the current directory and its parents, within `GIT_CEILING_DIRECTORIES` and one filesystem unless `GIT_DISCOVERY_ACROSS_FILESYSTEM` is set. It ignores an empty `.git` directory, as Git does. An inaccessible parent or an unusable `GIT_DIR` counts as unreadable. If only the edit counts are unavailable, for example with a corrupt index or an external filter such as Git LFS, the text shows `changes unknown` with the cause, or only the cause in a narrow terminal, and NEXT gives a [matching command](departure.md#when-changes-are-unknown). JSON keeps current with counts of -1, repository_unreadable is false and the exit code stays 0. Check for negative counts before treating a worktree as clean.

## Receipt

    j receipt [--json] [--offline] [--remote NAME]
              [--branch NAME | --tag NAME] [--require PATH | --require=PATH]...
              [--spec FILE] [--expect OID]

- A usage error (exit 64) names the refused option and the expected form. It never repeats the value you typed.
- --remote chooses a configured remote with a simple name. If `remote` fails with `NAME is not configured in this repository`, run `git remote -v` to list your remotes and pass one with `--remote NAME`, or add the missing remote. If `remote` fails with `NAME has no configured URL`, check `git remote -v` and set the correct submission address with `git remote set-url NAME URL` after checking your instructions. No remote query is made, even without `--offline`. Without --remote and an upstream, receipt looks for `origin`, or with `--branch` or `--tag` for your only remote. With several remotes, both options need `--remote` instead of trying `origin`. Different fetch and push URLs or multiple URLs leave the target unresolved. [Check the push address as its own remote](#different-fetch-and-push-addresses). A remote that is the inspected repository itself, or a local remote whose identity cannot be verified (`local remote unverified`, whose hint suggests checking folder access with `git ls-remote`), leaves remote UNKNOWN (exit 2). A remote that is a local file, such as a `.bundle`, cannot receive a push, so remote is UNKNOWN with `bundle cannot receive pushes` (exit 2). Set the remote to the repository that accepts your submission. A live receipt rechecks both URLs locally after the query. A detected change makes the snapshot UNKNOWN (exit 2).
- --branch and --tag select an exact ref. Use one on a detached HEAD. Without --remote, `--branch NAME` checks the remote configured for the local branch NAME, whatever is checked out, and `--tag` the remote of the current branch. If NAME has no remote setting, or for `--tag` if HEAD names no remote, receipt uses your only remote. With several, when HEAD names none either, the target is UNKNOWN (exit 2) until you pass `--remote`, unless [a push setting](configuration.md) selects `origin`. Without either, the current branch supplies the target, subject to upstream rules in [configuration](configuration.md). If no target can be chosen, the target detail names the cause, such as a detached HEAD, an upstream that is a local branch, a different push remote, a named branch without a remote setting while the current branch has another remote, a tag or named branch with several possible remotes, ambiguous configuration, an unsupported remote name or an invalid ref name.
- --require checks a literal repository-relative regular file in the advertised revision. Git for macOS composes accents in its arguments, so a decomposed name passes there when Git finds the file. The report keeps the name you typed. Repeat up to 64 times. For a name that starts with two hyphens, use `--require=PATH`, as in `--require=--x`. The value after `=` is always the path, even if it resembles an option, and both forms count toward the limit. Symlinks and directories fail. A failure can be followed by a [hint](rules.md#check-a-local-commit), such as a different letter case, another stored form of an accented letter, an ignored file or a directory with that name. Absolute paths, empty components, a final slash and dot segments such as `./` are invalid.
- --spec reads one explicitly selected [assignment checklist](rules.md). Its checks follow any --require paths.
- --expect compares the advertised revision to a full lowercase commit ID (40 or 64 hex digits). Use the commit from a previous verified receipt to detect a changed tag or branch even after updating your local copy. For an annotated tag, `git rev-parse NAME` and `git ls-remote` print the ID of the tag object first. Supply the commit ID shown in remote_commit, or `git rev-parse 'NAME^{commit}'`. The tag object ID fails with a detail that says so. Always recheck the remote and target independently.
- Files matched by an ignore rule are not inspected, as the ignored_files line says. A broad pattern such as `core` can leave a source directory out of a submission while untracked reports none. Assert each needed file with --require.
- --offline skips the live query. It reports incomplete evidence.
- The submodule_links line says whether the advertised commit contains submodules. Their contents and remotes are not checked, so verify them separately. It does not affect the exit code.
- submodule_uncached is a WARNING (exit 1) when the advertised commit records a submodule commit that your checkout of the submodule has, but none of its cached remote branches contains. A clone may be unable to fetch it. Its hint names `git submodule status --cached`, which lists the recorded commits. [Push the missing one](departure.md#submodule-commits-that-others-cannot-fetch) from its submodule. If that submodule fetches only some branches, as after `git clone --depth 1 --recurse-submodules`, the hint first names `git remote set-branches` and `git fetch`, because the commit may already be published on another branch. It is UNKNOWN (exit 2) when this cannot be told, as in a [shallow submodule](departure.md#shallow-submodules) whose missing history could hide the commit, or in one without a remote. No server is contacted for it. See [submodule commits](departure.md#submodule-commits-that-others-cannot-fetch).
- If staged says `changes staged` although you staged nothing, read its hint before you commit. After a clone whose checkout failed, Git [has no index](departure.md#when-a-clone-has-no-index) and counts every file as deleted.
- submodule_changes says how many of the unstaged entries are submodules. After a pull this is often only an [old checkout](departure.md#submodules-left-behind-by-a-pull), and committing it undoes a teammate's update. Run `git diff HEAD --ignore-submodules=none --submodule` first: without `--ignore-submodules=none`, `ignore = all` in `.gitmodules` or `diff.ignoreSubmodules` can hide the difference. It does not affect the exit code.
- operation is a WARNING (exit 1) while a merge, cherry-pick, revert, am or rebase is unfinished, even when no file looks modified. `edits held in autostash` means that Git set aside your uncommitted edits: they are not in your files, in `git stash list` or in the submission. Run `git status`, then finish or abort the operation and run receipt again. If the state cannot be read, the check is UNKNOWN (exit 2). Without an unfinished operation, no line is added.
- submodule_files appears as UNKNOWN (exit 2) when a submodule folder in your clone holds files but no usable `.git`: Git never compares them. Started inside such a folder, receipt reports only repository UNKNOWN instead of describing the outer project. In both cases the hint says to copy the folder first. See [submodule folders](departure.md#submodule-folders-without-a-usable-git) before you repair one, because `git submodule update` can replace your edits.
- letter_case appears as a WARNING (exit 1) on a volume that ignores letter case, the default on macOS, when a tracked file or folder was renamed by letter case only. Git reports nothing there, but a clone on Linux still gets the old name. See [how to record the new one](departure.md#names-that-differ-only-by-letter-case). UNKNOWN (exit 2) means that this could not be checked.
- submodule_commit appears as UNKNOWN (exit 2) when the repository in a submodule folder has [no readable commit](departure.md#submodule-repositories-without-a-commit), as after `git init` there. Git reports no change for it.
- embedded_repos is a WARNING (exit 1) when the advertised commit links to another repository that its own `.gitmodules` does not declare with a path and a url. This happens after `git add` on a folder with its own `.git` directory: Git records a commit ID, and nobody who clones your work gets the files. To submit them, run `git rm --cached DIR`, move the inner `.git` directory outside the project, add the folder again, commit and push. To keep two repositories, follow the [submodule conversion steps](departure.md#embedded-git-repositories). A commit whose links are all declared adds no line. If the tree or its `.gitmodules` cannot be read, the check is UNKNOWN (exit 2). In a partial clone, its hint names a [command that fetches the file](departure.md#objects-that-a-partial-clone-has-not-fetched). If only a byte order mark from a Windows editor makes the file unreadable, save it as plain UTF-8, commit and push.
- local_submodules is a WARNING (exit 1) when a submodule of the advertised commit has a url that others cannot fetch: `/home/me/lib`, `file:///home/me/lib`, `C:/Users/me/lib` or a bare folder name. Publish that repository, run `git submodule set-url PATH URL` with its address, then `git -C PATH fetch --prune` to replace the cached branches of the old address. In a [shallow submodule](departure.md#shallow-submodules), add `--unshallow`. Commit and push. A url that starts with `./` is a WARNING too, as after `git submodule add ./DIR`: a clone looks for DIR inside the address of your repository, where a push puts nothing. Git resolves a `../` url from the address of the remote, so it adds no line with an SSH or HTTPS remote and is a WARNING when the remote itself is a local path. The line never contains the url, and its absence does not prove that the url works. Try `git clone --recursive` in another folder.
- outside_links is a WARNING (exit 1) when the advertised commit holds a symbolic link with an absolute target, or one that climbs above the repository root. Windows paths such as `C:/Users/me/data.txt`, `\\server\share` or `..\..\data.txt` count too. Git records only the text of a link, so whoever clones your work does not get those files. Replace the link with the files themselves, commit and push. Links that stay inside the repository add no line. If a link cannot be read from local objects, the check is UNKNOWN (exit 2). In a partial clone, its hint names a [command that fetches the text](departure.md#objects-that-a-partial-clone-has-not-fetched). See [how links are judged](departure.md#links-that-leave-the-repository).
- --json selects a single schema 1 object. Plain text never uses terminal color or interactive prompts.

With `--tag NAME`, a tag of the same name in your clone is compared with the advertised one. If they lead to different commits, `local_tag` is a WARNING (exit 1). This happens after a rejected tag push, or when someone moved the tag on the server and your copy is stale. Decide which commit you intend to submit, then follow [the steps for the local tag](#when-your-local-tag-differs-from-the-servers). All other checks still describe the advertised tag. Because `--tag` compares your HEAD only with that tag, a clean tag receipt does not show commits that a teammate pushed later to the branch: in a team, run both `j receipt` for the branch and `j receipt --tag NAME` after the last push, as only the branch receipt detects a teammate's newer commits.

Without `--tag`, receipt looks for local tags that lead to HEAD. If there is one, `head_tag` is SKIPPED and says that no tag was checked. A plain `git push` does not send tags, so a tag that you made for a submission can be missing from the server while every check of the branch passes. If your submission uses a tag, run `j receipt --tag NAME`. The line does not change the exit code, because a tag can be private, and it does not say whether the server has the tag.

A tag does not follow new commits. If you tag a submission and then commit a last fix, the tag stays on the older commit. `head_tag` then says `local tag on a recent commit, not on HEAD; if you submit a tag, run j receipt --tag NAME`. This line appears when no local tag leads to HEAD and one leads to any of the five commits before it, as listed by `git log -6 --decorate`. Older tags are treated as history, so a project with many release tags does not get the line on every receipt. The rule is only a guess based on distance: after more than five commits the line disappears even if your submission tag is still behind. If you submit a tag, always run `j receipt --tag NAME`.

`head_tag` says `local tags unreadable` when Git stops at a damaged tag. `git fsck` shows the damage.

When the target is a branch, the other local branches that could hold work for it are compared too: the branch of the same name and every branch whose upstream is the target. This covers a detached HEAD, a paused rebase and a branch renamed or created under another name. If one of them has commits that the advertised commit lacks, `local_branch` is a WARNING (exit 1), even when `revision` says synchronized. Find it with `git branch -vv`, and push it if you meant to submit that work. The line never names a branch. Git also sets this upstream for a branch started with `git switch -c NAME origin/main`, so a feature branch pushed only under its own name is reported until its upstream is its own remote branch. Branches that are equal, only older or follow another target add no line.

If the remote address is a path or a `file://` URL, receipt adds `local_remote` SKIPPED. A project cloned from another folder or a USB drive has that folder as `origin`, so a push there can leave your work on the same machine while every check passes. The exit code does not change, because the path can also be a network share that your school uses. Run `git remote -v` to see the address, which receipt never prints. SSH and HTTPS remotes add no line.

If `remote_commit` or `revision` fails, a hint names the [next step](#next-step-after-a-failed-comparison).

If the remote answers but does not advertise the ref, for example after a forgotten tag push, `remote_commit` is FAIL, the path and checklist checks are SKIPPED and the exit code is 1. These checks stay UNKNOWN (exit 2) with `--offline`, an unreachable remote or an advertised commit missing from your clone.

If an HTTPS address answers with an empty reply or a web page, such as a sign-in or maintenance page, `remote_commit` is UNKNOWN (exit 2), often with `no proof that a Git server answered`. This says nothing about your push. Check the address with `git remote -v`, open it in a browser if needed, and run receipt again. A server that only offers the repository as static files can give the same result for a missing ref. So can any HTTPS server while your `GIT_TRACE_PACKET` names a file or a descriptor: unset it for a definite answer. A reply that lists the server's `HEAD` is enough proof for a missing branch.

If the server's default branch does not exist, receipt adds `server_head` SKIPPED. This happens when a server repository was created with `master` as its default and you push `main`. Your push is there, but a plain `git clone` gives an empty folder until someone names the branch. Compare the branch name with the instructions, and ask the person who runs the server which one they collect. Receipt does not guess: a default branch that exists adds no line, even if it is not the one you pushed. The exit code does not change.

SKIPPED never means passed. Exit 1 covers this case as well as plain warnings, so a script must not continue on exit 1 as if the rules had been checked. Require exit 0, or PASS for each rule in the JSON.

Exit 0 means no warnings, failures or unknown checks. Exit 1 indicates a failure or warning. Exit 2 takes precedence for incomplete evidence or output failure. Usage errors return 64 and print to stderr. Option values starting with two hyphens are rejected to prevent a missing argument from consuming --offline. Only `--require=PATH` accepts them. Inspect all checks even when the exit code is 2.

If a teammate has pushed or a tag has moved since your last fetch, the object check is UNKNOWN because the advertised commit is not in your clone. Fetch the exact ref from the target line, for example `git fetch origin refs/tags/submission`, then run receipt again. A plain `git fetch` can miss a moved tag. Fetching a tag this way leaves your local tag unchanged, so `local_tag` [stays](#when-your-local-tag-differs-from-the-servers). Receipt itself never fetches.

If the object check says `server uses another Git object format; this clone cannot fetch or push there`, your repository uses SHA-256 and the server SHA-1, or the reverse. This happens after `git init --object-format=sha256` or with that default format. No fetch or push can work between them. Clone the server's repository into a new folder, copy your files there without the old `.git`, commit and push from that clone. Keep the old folder until receipt passes, because its history stays only there. An empty server advertises no commit ID, so receipt cannot detect the difference there.

When the remote points back to the inspected repository, check its address with `git remote -v` and select a different remote with `--remote NAME`.

A live receipt never prompts for a password, passphrase or new SSH host key. If `remote_commit` says `remote unavailable`, the hint suggests `git ls-remote` with your remote, for example `git ls-remote origin`. Git then prints the cause, such as a refused key, an expired token, a wrong address or a server under maintenance. Its message can contain the address, so receipt never shows it. If that command works after a question, [make your credentials available first](privacy.md#credentials-for-a-live-receipt). It can also work without a question because it uses something that receipt leaves out: an askpass program for HTTPS, or an SSH command that the `ssh_command` line reports as ignored or not used. The hint then says so. Save the login in a [credential helper](privacy.md#credentials-for-a-live-receipt), or set the command in your global Git configuration or its options in your [SSH configuration file](configuration.md#ssh-command). A live receipt can also make Git [save or erase credentials in your helper](privacy.md#credentials-for-a-live-receipt), as any Git network command does. If the server query itself times out (`Git check timed out, see JALONNE_GIT_TIMEOUT`), a hint explains that the server or a login helper did not answer in time and advises checking the network and running `git ls-remote` with the remote before raising the time limit.

A live receipt queries these transports only: a local path or `file://`, SSH (`ssh://` or `host:path`) and `https://`. For another address that plain Git accepts, `http://` or `git://`, `remote_commit` is UNKNOWN (exit 2) with `http:// and git:// are not queried`. The server was not contacted, so this says nothing about your push, and `git ls-remote` can work there. If the server also has an `https://` or SSH address, use it with `git remote set-url origin ADDRESS`, then run receipt again. An old `http://` address that leads to `https://` often needs only that change. Without such an address, receipt cannot check this server. The address that counts is the one after Git's `insteadOf` rules, so an `http://` address that they turn into `https://` is queried.

If Git's certificate checks are off for an HTTPS remote, `https_identity` is a WARNING (exit 1), even when `revision` says synchronized: the answer may come from another server. It is UNKNOWN (exit 2) when the settings that apply are unclear. [Trust your school's certificate](configuration.md#https-certificates) instead of turning the check off. With the check on, and for SSH, local and offline receipts, no line is added.

When a Git call itself fails, the UNKNOWN check says so: Git check timed out, see JALONNE_GIT_TIMEOUT (the [Git time limit](#git-time-limit)), Git output limit exceeded, Git could not start or Git process was killed. Git 2.45 or newer required, run j doctor means that no Git was found on PATH; Git 2.45 or newer required means that Git refused a required option. Git cannot start, run j doctor means that even `git version` failed for another reason, such as a broken user configuration. Raw Git diagnostics are never shown.

### Next step after a failed comparison

The `revision` words describe your local HEAD as seen against the commit on the server.

| Detail | What it means | For a branch | For a tag |
| --- | --- | --- | --- |
| `ref not advertised` (on `remote_commit`) | The server has no ref with that name. | Check the name, then push the branch: `git push origin main`. If the server had it before, it may have been [renamed or deleted](#a-branch-that-was-renamed-or-deleted-on-the-server): do not push it again yet. | Check the name and [the tag's commit](#before-the-first-push-of-a-tag), then push the tag by name: `git push origin tag submission`. Pushing the branch does not send it. |
| `ahead` | You have commits that the server's commit lacks. | If they belong there, push the branch, then run receipt again. Do not push commits that [someone removed from the server](#commits-that-someone-removed-from-the-server). | The tag does not follow your new commits, and pushing the branch does not move it. This is normal if you kept working after a submission. |
| `behind` | The server's history contains your commits and has newer commits. No local commits are left to push. | Review the new commits with `git log HEAD..origin/main`, then run `git pull --ff-only`. | The tag leads to later work than your HEAD. Review it before you continue. |
| `divergent` | Both sides have commits that the other lacks. | Review the server's commits, integrate them with `git merge origin/main` or `git rebase origin/main`, then push. `git pull --rebase` and a bare `git rebase` [can drop commits](#commits-that-a-rebase-dropped) that you pushed before someone forced a push. If Git says `refusing to merge unrelated histories`, [start from a new clone](#a-project-that-shares-no-history-with-the-server). | Compare both commits. The tag does not contain your HEAD. |
| `different` | The commits differ, but your clone lacks the history to say more. | Run `git fetch origin main`, or `git fetch --unshallow origin` in a shallow clone, then run receipt again. The hint names `git fetch --unshallow` when the server's commit is already here and only the cut history is missing. In a clone whose fetch settings [write over local branches](departure.md#clones-that-write-outside-refsremotes), use `git fetch --refmap= --unshallow origin main`, as the hint then says. Name the branch: a plain `git fetch` can leave it out in a [clone limited to one branch](departure.md#branches-that-a-clone-does-not-cache). With [another object format](#receipt), clone the server's repository instead. | In a shallow clone, run `git fetch --refmap= --unshallow origin refs/tags/submission` with the exact tag ref. Otherwise fetch that ref as described above. Run receipt again. |

`synchronized` compares commits. A merge can keep your commit in history while dropping a file it added. Check the files required for submission with `j receipt --require PATH` or `j receipt --spec FILE`. After a pause, `j resume --changes` can show committed paths that changed. Before pulling an already fetched `origin/main`, use `git diff --no-renames --name-status --diff-filter=D HEAD origin/main` to list files removed between the two trees.

If Git reports `src refspec NAME matches more than one` because a branch and a tag share a name, use `git push origin tag NAME` for the tag or `git push origin refs/heads/NAME` for the branch.

The branch column assumes that the target is the branch you have checked out. If another one is checked out, for example with `j receipt --branch main` on a feature branch, `git push origin main` sends your local `main`, not your work: Git answers `Everything up-to-date`, or sends other commits. The hint then says so instead:

| `revision` | On another branch | On a detached HEAD |
| --- | --- | --- |
| `ahead`, `divergent` | Merge your work into the target branch the way your team does, for example with a pull request. To check the feature branch itself, run `j receipt --branch NAME` with its name on the server. | Finish any rebase. Otherwise keep the commits with `git switch -c NAME` before you leave them. |
| `behind` | Your branch adds nothing to the target. Switch to the branch you submit, for example `git switch main`, then run receipt again. | Finish any rebase, then switch to the branch you submit. |
| `different` | Switch to the branch you submit and run receipt again. It then says what to fetch. In a shallow clone that has the server's commit, run `git fetch --unshallow origin` first, or the variant from the first table: receipt can then compare the two. | As for `ahead`, with the same exception for a shallow clone. |

This also applies to a branch started with `git switch -c NAME origin/main`, which has `main` as its upstream but which a plain `git push` refuses to send there. If a push refspec or `push.default=upstream` does send it to the target, the first table applies. A `--tag` target always uses the first table.

After `ref not advertised`, receipt also looks up the name in your clone, because a push cannot repair a wrong name:

| Your clone has | The hint |
| --- | --- |
| A tag with the name given to `--branch`, and no such branch | Names `--tag`. `git push origin tag submission` would send the tag and still leave the server without the branch. |
| A branch with the name given to `--tag`, and no such tag | Names `--branch`. |
| One tag that differs from the name given to `--tag` only by letter case, such as `Rendu` for `rendu` | Says so. Run `git tag` and compare with your instructions. If the tag needs the other spelling, create it on the commit you submit, then push it. |
| No branch with the name given to `--branch`, for example because `git init` created `master` and the instructions ask for `main` | Says so. `git push origin main` would fail with `src refspec main does not match any`. Check the instructions, then push your current branch under the requested name: `git push origin master:main`, in general `git push origin LOCAL:REQUESTED`. |
| No tag with the name given to `--tag` | Says so. Check the name, create the tag on the commit you submit, for example with `git tag submission`, then push it: `git push origin submission`. |
| No branch with the name given to `--branch`, but one that differs only by letter case, while another branch is checked out | Asks you to check the instructions and switch to that branch first, so that you do not push other work. |
| No branch with the name given to `--branch`, but a cached copy from another remote | Says so. Run `git switch NAME` to get that branch, review it, then run receipt again. Pushing your current branch under that name would send other commits. |
| The branch, set to follow a ref such as `refs/pull/7/head` or the address of a repository instead of a named remote | Says that the branch follows another place, which may be a pull or merge request. If you only [reviewed someone else's work](departure.md#branches-that-follow-a-pull-or-merge-request), do not push it: that would publish the work as a new branch of the project, and the next receipt would look clean. Push it only if the work is yours. |
| Nothing under a name such as `origin/main` or `refs/heads/main` | Asks for the name alone: `--branch main`. A push would create a stray branch called `origin/main` on the server. |

The hint for a missing branch uses `git push REMOTE HEAD:refs/heads/NAME`, which does the same and still works when a tag has one of the two names. With such a tag, write both names in full: `git push origin refs/heads/master:refs/heads/main`. On a detached HEAD, the hint asks you to switch to the branch you submit first. `git branch -m master main` renames your local branch if you prefer the same name on both sides.

Receipt never checks the other ref for you, and these hints do not say whether the server has it. If your clone has both kinds, has no commit yet, or the lookup fails, the usual hint stays. A remote that mirrors and a branch that was on the server before keep their own hints, unless the branch follows such another place. The hint then says so too, and never shows the ref or the address.

Replace `origin`, `main` and `submission` with your remote, branch and tag. Run `git fetch origin` before you read `origin/main`. If a push is rejected, the server has commits that you lack: fetch and review them. Do not force the push, because that can delete a teammate's work. Do not move a published tag either. If it lacks a correction, follow the resubmission rules of your course.

### A branch that was renamed or deleted on the server

After `ref not advertised`, the hint can say that the branch may have been renamed, or merged and deleted. The server had it before: your clone still holds its cached ref, or a local branch names it as upstream beside other cached branches of that remote. Do not push it again yet. After a rename, the server would have two branches: you would work on the old one, with clean receipts, while your team submits the other. Update your cached branches and look for your work first:

    git fetch --prune origin
    git branch -r --contains HEAD

`--prune` deletes the cached refs of branches that the server no longer has. It also deletes local tags that the server lacks if `fetch.pruneTags` is on, and local branches or tags if your fetch settings write there. The hint leaves the command out in these two cases: run `git fetch origin` instead, and ask your team which cached branches still exist. It also leaves the command out when the cached copy of this branch has commits that are on no local branch or tag, such as work of a teammate that you fetched but never merged: `--prune` would delete the only name they have here. The hint does not check the other cached branches. If you gave the remote a new address, `--prune` also deletes your cached copies of branches that only the old server has. Keep one that you need with `git branch NAME origin/NAME` first.

- If the second command lists another branch of this remote, your commits are there. The hint then says so itself: `the branch may have been renamed or merged; run git fetch --prune REMOTE, find where with git branch -r --contains HEAD, switch to the branch your team uses now, then run receipt again`. For a new branch `submission`, run `git switch -c submission --track origin/submission`, or `git switch submission` if you already have it. After a merge, switch to the branch that received the work and update it with `git pull --ff-only`.
- If it lists nothing, the work can still be there in other commits, as after a squash merge, or without your last commits. Compare with each candidate, for example `git log origin/submission..HEAD` and `git diff origin/submission HEAD`, and ask your team which name counts. Push the old name again only if the work is missing and the team still uses that name.

If the missing branch is the one your team submits, such as `main`, the server's default branch may have a new name, such as `master`. Check the name with your team, then use it with `--branch`.

Receipt cannot tell a rename from a merge or another deletion. The hint with `--contains` appears only when the branch in HEAD is the one you asked about, or has it as upstream. A failed query, or a cached branch that your fetches no longer update, keeps the general hint. If you pushed the branch without `-u`, nothing shows after `--prune` that it was on the server. If another cached branch contains HEAD, the hint is then `another branch of this remote already has the commits of HEAD; find it with git branch -r --contains HEAD, and check the branch name with your team before you push it`. A new branch without commits of its own gets it too, and can be pushed. If no branch contains HEAD, the hint is the one for a new branch.

### Commits that someone removed from the server

A teammate can remove a published commit on purpose, for example one with a forbidden file, and force the push. Your branch still has it, so receipt says `ahead`, or `divergent` if the commit was replaced. A plain `git push` in the first case, or a merge and a push in the second, is accepted without a warning and puts the file back on the server.

When your clone shows that this remote had the commit of HEAD before, the hint is `this remote had the commits of HEAD before; someone may have removed them on purpose, or its address changed, so agree with your team before you merge or push`. The proof is the cached branch, such as `origin/main`, or its reflog: `git reflog show origin/main` lists the commits that your fetches and pushes saw there. Receipt cannot tell who removed them or why. If you gave the remote a new address, the cached branch can describe the old server, and a push to the new one can be right.

If your team wants to keep the commits, push or merge as usual. If they must go, save your work first. Commit or stash your edits and keep the old state on a branch, then move your branch to the server's commit:

    git branch before-reset
    git fetch origin
    git reset --keep origin/main

Do not push `before-reset` while it holds what was removed. `git log origin/main..before-reset` lists its commits: copy one that you still need with `git cherry-pick COMMIT`.

The hint covers only a HEAD that the remote had. With a new commit of your own on top, receipt keeps the usual hint although older commits below it may have been removed: read `git log origin/main..HEAD` before you push commits that you do not recognize as new. If another branch is checked out, the hint is the same, because a merge into the target would bring the commits back too. On a detached HEAD, the hint says to put the commits on a branch first. The usual hint also stays when the reflog is missing or expired, when a query fails, and when your fetches no longer update the cached branch.

### Commits that you rewrote yourself

After `git filter-branch`, the hint of a `divergent` branch or tag starts with `git filter-branch rewrote these commits here, and the server has the old ones`. With `-- --all`, the rewrite also changed `origin/main` in your clone, so receipt does not take that cached branch, or its reflog entry `filter-branch: rewrite`, as proof that the server had your commits. Do not merge the server's commits and do not copy files into a new clone: both can bring back what you removed. Change any password that was pushed, agree with your team, then follow [Rewritten history](departure.md#rewritten-history). Receipt finds the rewrite in the reflog of HEAD or of the cached branch, also if you amended the last commit since, unless it was the only one that the rewrite changed. This check takes one more Git process for a divergent target, and up to six after a rewrite.

### Commits that a rebase dropped

If a teammate's forced push removed a commit that you had already pushed, `git pull --rebase` and a bare `git rebase` treat it as published and leave it out without a message. Your work is then on no branch, while receipt and departure can exit 0. `git merge origin/main` and `git rebase origin/main` keep the commit. If it was [removed on purpose](#commits-that-someone-removed-from-the-server), agree with your team first.

To get such a commit back, find its ID in the reflog of your clone, then give it a branch:

    git reflog
    git branch rescued COMMIT

`git log origin/main..rescued` shows what is missing on the server. Bring it into your branch with `git merge rescued`, then push. Do this soon and in the same clone: Git forgets such commits after some weeks, and no other clone has your reflog.

### Before the first push of a tag

A tag stays on its commit when you commit a last fix, so pushing it can publish the old work. If the server does not have the tag and your local tag leads to another commit than HEAD, the hint is `in this clone, that tag leads to another commit than HEAD; check which commit to submit before you push the tag`. Compare the two:

    git log -1 --oneline refs/tags/submission
    git log -1 --oneline HEAD

If the tag's commit is the one to submit, push the tag: `git push origin refs/tags/submission`. The full name also works when a branch has the same name. If you want to submit HEAD and never pushed the tag to any server, delete your local tag with `git tag -d submission`, create it again on HEAD, then push it. Once a tag is published, leave it where it is and follow the resubmission rules of your course.

An annotated tag is compared by the commit it leads to. If that lookup fails, the usual hint stays, which does not say that the tag is on HEAD.

### When your local tag differs from the server's

A `local_tag` WARNING says that your clone and the server have different commits under the same tag name. A teammate may have moved the tag on the server, or your own tag may be newer and was never sent. Compare them. The server's commit is on the `remote_commit` line:

    git fetch origin refs/tags/submission
    git log -1 --oneline FETCH_HEAD
    git log -1 --oneline refs/tags/submission

Decide with your team which one is the submission. Do not force the tag on the server: that would put the old commit back and drop a teammate's correction. If the server's tag is the one to submit, replace only your local copy. Your old tag is lost unless you keep it first, for example on a branch:

    git branch old-submission refs/tags/submission
    git fetch origin '+refs/tags/submission:refs/tags/submission'

Then run receipt again. `git fetch --tags` refuses this replacement with `would clobber existing tag`. A branch keeps the commit, not the text of an annotated tag: before the replacement, note the ID that `git rev-parse refs/tags/submission` prints to find that too. If your local tag is the right one, follow the resubmission rules of your course instead.

### A project that shares no history with the server

Your school may create the repository with a first commit. If you started with `git init` in another folder and added the remote later, the two histories have no common commit. The server rejects your push, and `git merge origin/main` stops with `refusing to merge unrelated histories`. A `divergent` hint then says that HEAD shares no history with the target. Do not force the push: it would remove the server's commits. If you rewrote the history yourself, see [that case](#commits-that-you-rewrote-yourself) instead. Start from the server's repository instead, with your own address and folder names:

    git clone URL project-new

In `project-new`, switch to the branch you submit if the clone checked out another one, for example with `git switch submission`. Copy your files into `project-new`, but not the old `.git` folder. Look at files that exist on both sides before you replace them. Then, in `project-new`, review `git status`, commit, push and run receipt again. Keep the old folder until then: it still has your earlier commits.

If another branch is checked out, such as one for a website, it can be separate on purpose. The hint then also proposes to check that branch itself with `--branch` or, for a `--tag` target, to switch to the branch you submit. On a detached HEAD, finish any rebase first. In a shallow clone, or when Git cannot answer, the usual hint stays, because the common commit may only be out of sight.

### A course remote beside your own

You may have cloned the course repository, renamed that remote to `upstream` and added your own repository as `origin`. After `git push origin main` without `-u`, your `main` still tracks the course's branch, so receipt compares with `upstream` and says `ahead`. A plain `git push` would then send your work to the course repository, if you may write there.

When receipt chose the remote itself and a cached branch of another configured remote contains your HEAD, the `ahead` hint therefore says that another remote already has these commits. A cached branch that a [negative refspec excludes](departure.md#branches-that-a-negative-refspec-excludes) can be out of date, so if only such a copy has them, the hint says that the other remotes could not be checked. Receipt does not know which remote is right. Read your assignment, compare the addresses with `git remote -v` and name the submission remote:

    j receipt --remote origin --branch main

If that is where you submit, `git push -u origin main` makes it the default for later pushes and receipts. The hint relies on what your clone last saw, without asking the other server. It does not change the target, the statuses or the exit code. A remote that is this same repository does not count.

If a Git query about your other remotes fails or times out, or Git cannot read one of their cached branches, receipt cannot tell whether one of them has these commits. The `ahead` hint is then `could not check your other remotes; check the submission remote with git remote -v before you push`. Compare the addresses, then run receipt again with `--remote NAME`.

### A remote that mirrors every ref

`git clone --mirror` and `git remote add --mirror=push` set `remote.NAME.mirror` to true. A plain `git push` to that remote then sends every local branch and tag, and deletes each branch of the server that your clone does not have, for example one that a teammate pushed since. Git also refuses to push a single branch by name while the setting is on.

When the setting is true for the target's remote, receipt never suggests a plain push. The hint starts with `git push mirrors all refs here and can delete branches on the server`. To send one branch only, turn the setting off, then name the branch, with your own remote and branch names:

    git config remote.origin.mirror false
    git push origin main

The setting is shared by all linked worktrees of the clone. Leave it on only if the remote is a backup that must equal this clone. A plain `git fetch` in such a clone can write over your local branches, or fails when one of them is checked out. If the server's commits are missing here, the hint therefore uses `git fetch --refmap= origin main`, which changes no branch. Review them with `git log HEAD..FETCH_HEAD`. The departure guide explains how to [cache remote branches](departure.md#branches-that-a-clone-does-not-cache) in such a clone.

If another remote of the clone has the setting, for example when you check `--remote own` in a mirror clone, a plain `git push` can still go there. The hint then asks for `git push REMOTE BRANCH` with both names.

If the settings cannot be read, the hint is `could not check whether git push mirrors all refs; check git config remote.REMOTE.mirror before you push`. Without `--remote`, when receipt could also not check your other remotes, it is `could not read your remote settings; check git remote -v and git config remote.REMOTE.mirror before you push`.

### Different fetch and push addresses

Receipt compares one address. It exits 2 with `multiple or different fetch and push URLs` when a push goes elsewhere, for example with a `pushInsteadOf` rule that turns HTTPS into SSH. Your work arrives at the push address, so add it as a second remote and check that one:

    git remote get-url --push --all origin
    git remote add handin "$(git remote get-url --push origin)"
    j receipt --remote handin --branch main

If the first command prints several addresses, add one remote for each and check them all. Adding a remote only changes the configuration of your clone. `git remote remove handin` undoes it.

### Git LFS and other filters

`git lfs install` normally writes its clean and process filters to your global Git configuration, so they apply to every clone. Reading a worktree whose attributes select such a filter could start that program, which a passive check must never do. Receipt therefore looks at the `filter` attribute of every tracked and untracked file first. Git resolves it from all its sources, including nested `.gitattributes`, `.git/info/attributes` and `core.attributesFile`.

- If no file selects a configured filter, the scan runs normally with those filters disabled. An unused global Git LFS setup does not affect the exit code. `j doctor` uses the same proof for its filters row.
- If a file selects one, or this cannot be proven, receipt reports `UNKNOWN worktree Git filters block the scan, run git status if you trust the filter` instead of staged, unstaged and untracked, and exits 2. Run `git status` yourself when you trust the filter. `git ls-files | git check-attr --stdin filter` shows which tracked files select one.

Where Git LFS is not installed, or did not run, a commit can hold a small pointer file instead of the real content. Such a file passes `--require`. For each path of `--require` or a `require` rule that is only a pointer in the advertised commit, receipt adds `lfs_content` SKIPPED. The exit code does not change, because the content can be on the server. Receipt reads only local Git objects under 1 KiB. It never starts Git LFS or contacts its server, so check the content yourself in a new folder, with Git LFS installed:

    git clone --branch main URL check
    cd check
    git lfs pull
    git lfs ls-files

`git lfs pull` fails if the server lacks a file. Then open the files that matter. `git lfs ls-files` marks a downloaded file with `*` and a pointer with `-`. To send missing content from your original clone, run `git lfs push origin main`.

Proof is unavailable when Git reports a problem while reading attributes, for sparse indexes with collapsed directories, for path lists over 8 MiB, with more than eight configured filters, and for filter names that contain an equals sign or exceed 63 bytes. Ignored files are not considered because the scan never reads them. The limit of 8 MiB holds for the tracked and for the untracked paths on their own, about 200,000 paths of 40 characters each. Beyond it, the changes stay UNKNOWN and the text says `path list over 8 MiB` instead of blaming a filter. One Git process answers for all tracked files, so an unused filter adds little time: departure needed 0.3 seconds of processor time instead of 0.2 with 30,000 paths. Untracked files, and every tracked file if a filter name has other characters than letters, digits, `-` and `_`, are asked about 2,000 paths at a time, so their proof takes longer in a large project. Departure, sweep, pause, resume and the dashboard use the same rule for their counts.

## [Workspace](workspace.md)

    j pause [NOTE | --stdin | --keep-note] [--json]
    j recent [--json]
    j resume [N | --project NAME | --project=NAME] [--json | --path]
    j resume [N | --project NAME | --project=NAME] --changes [--json]
    j forget N | --project NAME | --project=NAME | --all

Save context explicitly, list projects in newest-first order and compare a saved branch and commit with the current worktree. No checkout or upload occurs. To save the literal note `-h`, run `j pause -- -h`.

For `j resume N` and `j forget N`, use decimal digits only. A positive position with no saved entry returns 1, including positions above 32. Zero, signs and non-digits return 64.

Use `j pause --stdin` with a pipe or redirected file, or `j pause --keep-note` to refresh counts and the revision while preserving the previous note for this worktree. Plain `j pause` still clears the note. Use `j resume --project api` to select a unique saved directory name, or `--project lab/api` to disambiguate. For a name beginning with a dash, use the unambiguous form `--project=-lab`. No match or multiple matches return 1. See [workspace input and matching](workspace.md#resume-by-project).

Pause and resume compare the branch and commit again at the end. After a change they inspect the project once more, and exit 2 if it [keeps changing](workspace.md#when-the-branch-or-commit-changes-during-the-command). Pause then saves nothing.

Pause works in a Git hook when the inherited variables [match the current worktree](workspace.md#pause-from-a-git-hook); otherwise it returns 2 and saves nothing.

Pause and forget wait up to 10 seconds for another process that is updating history. After that they exit 2, leave saved entries and the lock untouched and report that another process is still updating saved history. Retry once that process has finished. See [waiting for another writer](workspace.md#waiting-for-another-writer).

Run resume and sweep from a regular shell outside Git hooks. Inherited [repository overrides](privacy.md#saved-sessions) make saved worktree inspections unavailable (exit 2), including path lookup. You can still list or forget sessions.

Ordinary resume returns 1 for a missing selection, or when the saved worktree is absent or is found moved or replaced while the command runs. A checkout [replaced between the pause and the command](workspace.md#checkout-replaced-after-a-pause) is not detected and does not cause exit 1. Inspection, process and I/O failures return 2 without changing its text or JSON shape. So do unavailable current counts, after the report is printed; `--path` does not read them. When Git fails in a saved folder that you can open, the text names `j doctor` as the next step. If Git confirms the saved root but cannot read its branch or commit, the text says so, never `unborn`, and `--path` prints the root, warns on stderr and returns 0.

Use [`j resume --changes`](workspace.md#compare-committed-paths) to inspect net path changes between the saved commit and local HEAD. The report excludes notes, working files and staged edits. If the branch had no commit at pause or the current branch has none yet, JSON reports `no_commit` and the command exits 2. A complete comparison returns 0 even if paths differ. Missing or ambiguous selection returns 1, an unavailable comparison returns 2, and invalid arguments including `--path` with `--changes` return 64.

Use [`j forget --project NAME`](workspace.md#forget-one-saved-session) to delete the saved context for one uniquely matching worktree, even if its directory has moved. The selector is exclusive with a position or `--all`. A missing position or an absent or ambiguous project returns 1 without changing saved history. Exit 2 reports a storage or I/O failure; check `j recent` before retrying because a late close or directory sync failure can occur after the update commits. Forget never changes worktrees.

## [Departure](departure.md)

    j departure [--project NAME | --project=NAME] [--json]

Check local work, other branches, stashes, unfinished operations, linked worktrees, conflicts and tags outside cached remote branches in the current repository. An [ignored current directory](departure.md#ignored-directory), or one where a rule for everything hides every file, gives a warning. Cached evidence can be stale. Git may also push to a different destination. Use receipt when you need the live remote.

Use `--project NAME` for one [trusted paused checkout](departure.md) instead of the current directory, or `--project=NAME` when the name begins with a dash. The name must select a unique saved project, as with resume. No match or ambiguous selection returns 1. Inaccessible history, a missing worktree or Git path overrides return 2. Invalid usage returns 64.

## [Assignment checklist](rules.md)

    j spec template
    j spec validate FILE
    j spec check FILE [--commit OID] [--json] [--show-paths]
    j receipt --spec FILE

Each `spec` subcommand accepts `-h` or `--help`, or use `j help spec SUBCOMMAND`.
To validate a checklist [named like a help flag](decisions/007-short-help.md), use `j spec validate ./-h` or `j spec validate ./--help`.

The first two commands need neither a Git repository nor a network. Save a reviewed checklist outside the project. The last command checks the exact advertised revision.

Use `spec check` for an offline preview of HEAD. Supply a full lowercase commit ID (40 or 64 hex digits) to inspect that exact local commit. Each rule shows its line number. Add `--show-paths` to see [what made a rule fail](rules.md#see-why-a-rule-failed). Staged, modified and untracked files cannot change the result. They can only supply a hint for a missing file. A passing `forbid` rule can have a hint about a name in different letter case, with accented letters stored in another form or in a subfolder, or about a rule such as `.o` that needs to be `*.o`. A failed one has a hint that names `--show-paths`. With an [`allow` rule](rules.md#hand-in-only-these-files), every file that no rule lists fails. In a [submodule folder without a usable `.git`](departure.md#submodule-folders-without-a-usable-git), the commit and every rule are UNKNOWN (exit 2). See the [local JSON contract](specifications/local-check.md) and [Git hook example](rules.md#run-a-checklist-from-a-git-hook).

Exit 0 means every rule passed on the selected commit. Exit 1 means a rule failed. Exit 2 means incomplete evidence or an output error. A pass covers the listed rules only, see [what a pass does not tell](rules.md#what-a-pass-does-not-tell). If HEAD moves during the default check, rerun it. Use `receipt` to check a remote target.

On invalid checklist input, validation, local checks and receipt exit 64 with a diagnostic on stderr and empty stdout, even with `--json`. A malformed rule reports its one-based line number. Fix it and rerun `j spec validate FILE` before requesting a live receipt.

## Find, jump and review

| Command | Behavior |
| --- | --- |
| [j scan ROOT](projects.md) | Replace one private path index using only directory markers. Use j scan --clear to remove it. |
| [j find QUERY](projects.md) | Search the cached paths with a fuzzy query. Omit the query to list all. |
| [j go QUERY](shell.md) | Print one unambiguous checkout path, or change directory with the optional shell function. |
| [j init SHELL and j completion SHELL](shell.md) | Print opt-in shell integration and static completions for bash, zsh or fish. |
| [j sweep](sweep.md) | Compare paused worktrees against their saved context and cached upstreams offline. Use `--alerts` to hide clean rows. |
| [j doctor](doctor.md) | Check the local Git setup and private session storage. |
| j --version | Print the build version. |
| j help COMMAND | Display command-specific guidance. |

## JSON compatibility

Within schema 1, later versions may add members, check IDs, error codes and operation kinds. Existing members keep their types and meanings; removing or reinterpreting them requires a different schema. Validate the schema and the fields your integration uses, ignore unknown additional members, and find checks by ID rather than position. Accept new check IDs while still reading their status and the process exit code. Treat an unknown error code like `other`; treat an unknown operation kind as unsupported rather than guessing an existing operation. Human-readable messages are not a stable interface.

## JSON errors

Commands do not all report a failure in the same way. Check the exit code before you read the JSON.

| Command with `--json` | JSON when the command fails | Exit code |
| --- | --- | --- |
| `j`, `j dashboard` | The usual object. `sessions` is null and `error_code` is present if history cannot be read. `repository_unreadable` is true if Git cannot inspect the repository. | 2 |
| [`pause`, `recent`, `resume --changes`](workspace.md#json-errors) | `{"schema":1,"error":"...","error_code":"..."}` | 1 or 2 |
| [`resume`](workspace.md#json-errors) | Error object for a missing or ambiguous session (1), unreadable history or refused Git variables (2). The usual resume object has null `current` and `changed` when the worktree is unavailable (1 or 2) or its branch or commit keeps changing (2), or counts of -1 and a `changes_reason` when changes cannot be counted (2). | 1 or 2 |
| [`scan`, `find`](projects.md#json-errors) | `{"schema":1,"error":"...","error_code":"..."}` | 2 |
| [`sweep`](sweep.md) | The usual object with `projects` set to null and an `error_code` | 2 |
| [`departure`](departure.md#check-reference), [`receipt`](specifications/receipt.md#check-reference), [`doctor`](doctor.md#automation), [`spec check`](specifications/local-check.md) | The usual object. Look for FAIL, WARNING and UNKNOWN in `checks`. | 1 or 2 |

Error messages are for people and can change. In a script, compare the [`error_code`](specifications/codes.md) instead and treat an unknown code like `other`.

Invalid arguments return 64 with an empty stdout, even with `--json`. So does an invalid checklist. If memory runs out or the output cannot be written, a command can return 2 without usable JSON.
