# Reviewed assignment rules

Keep your own reviewed copy outside the checkout. Use the assignment instructions to decide what belongs in it. The CLI never discovers or loads a rules file automatically.

    j spec template
    j spec validate ~/handin.rules
    j receipt --spec ~/handin.rules --branch main --json

The template is printed to stdout. Validation checks syntax without inspecting Git. A valid file has the following form.

    # Reviewed against the submission checklist, page 2
    jarvis-spec 1
    require Makefile
    executable tests/run.sh
    forbid build
    forbid *.o

Try the [synthetic C checklist](../examples/c.rules) with `./j spec validate examples/c.rules` from the Jalonne root. Adapt it separately for your project.

## Format and limits

Use a regular file up to 65,536 bytes. The final path component cannot be a symlink. Empty lines and lines beginning with # are ignored. Use LF or CRLF. One UTF-8 byte order mark (U+FEFF), which some editors add at the start of a file, is skipped. Anywhere else it is an ordinary character. Start with the exact version header and add 1 to 64 rules. Separate each keyword and its operand with one space. Paths are literal (with [one exception](#unseen-characters) for `forbid`), case-sensitive, repository-relative and at most 4,095 bytes. Spaces inside names are allowed. Do not quote names: quotes are matched as part of the name, and a `forbid` operand wrapped in matching single or double quotes is invalid because it would pass while the unquoted file is committed. A file really named that way cannot be listed; forbid its parent directory or a `*.` suffix instead. Leading or trailing spaces, control bytes, backslashes, glob characters, empty components and dot segments are invalid. So is a [brace list or range](#finding-a-mistake) such as `*.{o,a}` or `tp{1..3}` in a `forbid` or `allow` rule.

- `require` checks for a regular file. Symlinks and directories fail.
- `executable` also requires the tracked Git mode 100755. It never runs the file. A [note](#scripts-with-windows-line-ends) can follow a passing rule.
- `forbid` rejects any matching entry including trees and symlinks. A literal path starts at the repository root. The only pattern syntax is a leading `*.` followed by a literal suffix without slashes. A suffix pattern applies at every depth, including hidden names.
- `allow` lists files that may be there. With at least one such rule, every other file fails. See [hand in only these files](#hand-in-only-these-files).

`require` and `executable` decide from the tracked entry and its mode, never from file contents. Only the [note about Windows line ends and byte order marks](#scripts-with-windows-line-ends) reads a file that `executable` names, and it changes no result. An empty regular file satisfies `require`, and it also satisfies `executable` if its tracked mode is 100755. For example, in a commit with an empty `main.c` and a directory `src/build`, `require main.c` and `forbid build` both pass if there is no root `build`. Add a separate `forbid src/build` rule to reject that nested directory.

Trailing comments are not supported. Put each comment on its own line starting with #. A `forbid` operand that contains a space, a joiner or an invisible character (listed below) followed by #, or starts with # followed by one of them, is invalid because the comment would become part of the name and the rule would never match. This also excludes real names of that form. Forbid its parent directory or a `*.` suffix instead. A name at the repository root without a suffix, such as `notes #1`, cannot be forbidden in this version. A # without that spacing is part of the name, as in `a#b` or `#main.c#`. `require` and `executable` accept names such as `TP #1.pdf`, so a trailing comment there reports `FAIL` unless a file has that exact name.

### Hand in only these files

Suppose that the instructions ask for a Makefile, a script and the C files of `src`, and nothing else:

    jarvis-spec 1
    require Makefile
    executable run.sh
    require src/main.c
    allow src/*.c
    allow src/*.h

A commit that also has `notes.docx` and a program `src/lexer` then fails, although no rule names them:

    FAIL     unlisted_files   2 committed files not listed
      hint: add --show-paths to list these names

One `allow` rule is enough to turn this check on. Every file, symbolic link and submodule of the commit must then be listed by an `allow`, `require` or `executable` rule. `allow` takes three forms:

| Rule | What it lists |
| --- | --- |
| `allow docs` | The entry `docs` and everything below it, not `docs2` |
| `allow *.c` | Names that end in `.c`, at any depth |
| `allow src/*.c` | Names that end in `.c` directly in `src`, not in `src/sub` |

- `allow` requires nothing. A checklist with `allow` rules only is valid and passes for a missing file, and even for an empty commit. Add `require` for each file that must be there.
- For an exact list of files, use `require` for each of them and `allow` for one that is optional, for example `allow README.md`. Without any `allow` rule, extra files are not checked. If no file is optional, write one of the required names again: `require AUTHORS` and `allow AUTHORS` can stand together.
- `forbid` still applies. A name that is both allowed and forbidden fails. The order of the rules has no effect.
- No file is an exception. List `.gitignore`, `.gitattributes`, `.gitmodules` and the checklist itself if they are committed and may be handed in.
- Names are compared byte for byte. `allow src` does not list `Src/main.c`. The check fails, and a [hint](#check-a-local-commit) says so.
- A suffix looks at the last name of the path only. `allow *.c` does not list `old.c/program`, which is in a folder named `old.c`. A symbolic link counts by its own name, wherever it leads.
- A submodule is one entry. List its path or a folder above it. A suffix never lists a submodule, because its files are not inspected.
- Write a folder without a trailing slash: `allow docs`, not `allow docs/`.
- `allow docs` accepts everything in that folder, a compiled program too. Prefer the narrowest rule.

`allow` rules count towards the limit of 64. If you split a checklist, an `allow` rule in one part makes that part refuse the files of the others. Keep `allow` in one part only, which must then list every file of the submission.

`j receipt --spec` applies the same check to the commit that the server announces. A path given with `--require` on the command line does not list a file.

Jalonne 0.9.0 and older versions refuse `allow` with `unknown rule` and exit 64. They never ignore it.

### Unseen characters

Text pasted from a PDF or a web page can carry characters that you cannot see. A `forbid` rule holding one would never match and always pass, so these limits apply to its operand:

- It cannot contain an invisible character: U+00AD, U+034F, U+061C, U+115F, U+1160, U+17B4, U+17B5, U+180E, U+200B, U+200E, U+200F, U+202A to U+202E, U+2060 to U+206F, U+2800, U+3164, U+FEFF, U+FFA0, U+FFF0 to U+FFFB, U+1BCA0 to U+1BCA3 or U+1D173 to U+1D17A.
- It cannot start or end with a space, including Unicode White_Space such as the no-break space U+00A0, or with a joiner (U+200C or U+200D).
- Joiners are needed in Persian, in Indic scripts and in emoji. Variation selectors and tags (U+180B to U+180D, U+180F, U+FE00 to U+FE0F, U+E0000 to U+E0FFF) are needed in emoji, Mongolian and some Japanese names. Both are valid after a visible character other than a dot or a slash.
- An operand that contains a joiner, a selector or a Unicode space is compared by appearance: joiners and selectors are ignored and every space counts as an ordinary one, in the rule and in committed names. `forbid TP 1` typed with a no-break space therefore rejects a committed `TP 1`. Any other operand is compared byte for byte.

These comparisons do not fold letter case or normalize composed and decomposed Unicode. For example, a composed `é` (U+00E9) and an `e` followed by a combining accent (U+0065 U+0301) can look identical but have different bytes. A [hint](#check-a-local-commit) points out such a difference for the letters from U+00C0 to U+017F, without changing the result. From the repository root, use `git ls-tree -r --name-only -z HEAD | od -An -tx1c` to inspect the committed path bytes. A literal `forbid` result of `PASS` rules out the spelling matched by that rule. It does not rule out other Unicode spellings that look the same.

Retype the operand by hand to remove an unwanted character. A real name that contains a refused character can only be excluded through its parent directory or a `*.` suffix without that character. `require` and `executable` accept all these characters and report `FAIL` unless a file has that exact name.

### Other invalid input

Invalid input, duplicate operands and a required path matching a forbidden operand return 64. An `allow` rule conflicts with no other rule, but the same one twice is a duplicate. Use executable alone for a required executable. Validate the rules against your instructions separately. The parser cannot infer which files or destinations your instructor intended.

## Finding a mistake

A message such as `Invalid spec at line 7: duplicate path, see line 4.` gives the refused line, then the earlier one. Count blank lines and comments when locating them. LF and CRLF each end one line. `executable already includes require; keep only executable, see line 4` means both `require` and `executable` name the same file, so remove the `require` line. `conflicting rules, see line 4` means that both rules cannot pass together: line 4 can also name a parent directory. The parser stops at the first error.

A refused path or pattern has one of these reasons. The message never repeats your text.

| Reason | What to write |
| --- | --- |
| `space at edge of path` | One space after the keyword and none at the end of the line. |
| `leading slash in path` | `Makefile`, not `/Makefile`. Paths start at the repository root. |
| `trailing slash in path` | `forbid build`, not `forbid build/`. |
| `backslash in path` | `src/build`, not `src\build`. |
| `unsupported wildcard, require and executable name one file each` | One line per file, such as `require src/main.c`. Only `forbid` and [`allow`](#hand-in-only-these-files) take patterns. |
| `unsupported wildcard, only forbid *.SUFFIX is accepted` | `forbid *.o`, which applies at any depth, not `forbid src/*.o` or `forbid *~`. |
| `unsupported wildcard, only allow *.SUFFIX and allow DIR/*.SUFFIX are accepted` | `allow src` for everything in a folder, not `allow src/*`. |
| `brace list in forbid rule, write one rule per name or suffix` | `forbid *.o` and `forbid *.a` on two lines, not `forbid *.{o,a}`. For a range, `forbid tp1` and `forbid tp2` on two lines, not `forbid tp{1..2}`. The same applies to `allow`. |
| `empty, . or .. component in path` | `Makefile`, not `./Makefile`, and one slash between names. |
| `path longer than 4095 bytes` | A shorter path. |
| `missing operand` | A path after the keyword. |

A comma or a space does not separate names either, and is not refused because real names can contain both. `forbid x.o, y.a`, `forbid x.o y.a` and `forbid *.o,a` each look for one name or suffix that contains the comma or the space, so they pass when `x.o` is committed. Write one rule per line.

A brace list is a `{` followed later by a comma and a `}`. It is refused because the rule would look for that literal name and always pass. A range such as `{1..3}`, `{01..10}`, `{a..c}` or `{1..9..2}` is refused with the same message: its two ends are both integers or both single letters from A to Z, with an optional integer step. Names such as `{{name}}`, `a{b}`, `{a..2}` and `*.c,v` stay valid. Exclude a file really named `{a,b}` or `{1..3}` through its parent directory or a `*.` suffix. `require` and `executable` accept such a name and report `FAIL` unless a file has it.

A `forbid` rule can also be refused for the [unseen characters](#unseen-characters), quotes and trailing comments described above.

A missing header or empty rule set can have no specific offending line. Unreadable, oversized and unsuitable files share a generic diagnostic. Check the regular file requirement, permissions and size before retrying.

## Check a local commit

Try `./j spec check examples/jalonne.rules` in a trusted Git checkout of Jalonne after building it. The [example](../examples/jalonne.rules) requires the local checker source file and excludes object files. A source tarball alone has no Git history.

For your own project, run these commands from its trusted checkout with the installed command.

    j spec check "$HOME/handin.rules"
    j spec check "$HOME/handin.rules" --commit "$SAVED_COMMIT" --json

The first command reads the last commit (HEAD). The second requires a full lowercase commit ID that you already have locally. A detached HEAD works. A branch name, short ID or revision expression is invalid. If the checklist filename starts with a dash, prefix it with `./`.

For example, if line 3 requires `Makefile` and you have only staged the file, the result stays `FAIL` at line 3. Check what you intend to commit and run the command again after committing. Use `j receipt --spec "$HOME/handin.rules"` separately to verify the intended server target.

A failed `require` or `executable` rule can be followed by one hint when the reason is certain:

- `this revision has the path with different letter case`: the commit holds `makefile` and the rule asks for `Makefile`. Only the letters A to Z are compared this way. Use `git mv` to rename the file, then commit. If you already renamed it outside Git on a case-sensitive filesystem, as is usual on Linux, stage both names with `git -c core.ignoreCase=false add -A -- 'makefile' 'Makefile'` instead. Without that option, a checkout copied from macOS or Windows stages only the removal. If that already happened, committed or not, add the new name with `git -c core.ignoreCase=false add -- 'Makefile'`. Review `git status` to make sure only your intended changes are staged, then commit. The checklist still checks the old committed name until you commit the rename.
- `this revision has the path with its accented letters stored in another form`: both names look the same, but one holds `é` as a single character and the other as an `e` followed by a combining accent, as in some archives made on a Mac. Rename the file in two steps, `git mv OLD temporary` then `git mv temporary résumé.md`, and commit. Complete `OLD` with the Tab key so that you do not retype it, and type the new name on your keyboard. If you already renamed the file outside Git on Linux, use `git add -A -- 'OLD' 'résumé.md'` instead. Replace `OLD` with the exact spelling from the committed tree (see the [path bytes command](#unseen-characters) above), and quote both names. Review `git status` to make sure only your intended changes are staged, then commit. If the committed name is the right one, copy it into the checklist instead. Only the letters from U+00C0 to U+017F are compared this way, as in `j find`.
- `in the working tree, but ignored by Git and not in this revision`: an ignore rule hides the file from `git status`. Use `git add -f FILE` if it belongs in the submission.
- `in the working tree, but not in this revision`: the file was never committed, or not in this revision. Add, commit and push as needed.
- `this revision has a directory with this name; require a file inside it`: a rule needs a file, such as `src/main.c` instead of `src`.
- `this revision has a symbolic link with this name, not a regular file`: commit the file itself, or name the file that the link points to.
- `this revision has a submodule with this name, not a regular file`: files inside a submodule belong to another repository and cannot satisfy a rule.
- `this revision has a submodule at a parent of this path, not a folder`: for example `tp1/main.c` when `git init` or `git clone` was run in `tp1`, so the commit holds only a link to that inner repository. `git add tp1/main.c` cannot help.
- `this revision has a symbolic link at a parent of this path, not a folder`: for example `src/util.c` when `src` was committed as a link to another folder. Both parent hints need a complete tree listing and compare names exactly. A hint about the working tree takes priority.
- `this revision has this path only in a subfolder; paths start at the repository root`: the commit has for example `project/Makefile` while the rule asks for `Makefile`, after extracting an archive or running `git init` one level too high. It needs a complete tree listing and a regular file whose path ends with the whole required path, compared exactly. The folder is not named. Only the added-extension hint below has lower priority.
- `this revision has this name with an added extension`: the rule asks for `README` but the commit has `README.txt` in the same folder. Check whether your editor appended a suffix and rename the file if needed. The single extra extension must be nonempty and is compared exactly. This hint requires a complete listing, names no file, and has lowest priority.
- `this revision has the file without the executable bit`: run `chmod +x ./FILE` and then `git update-index --chmod=+x -- FILE`. Replace `FILE` with the path from the rule and quote it if it contains spaces. The first command makes the working-tree file executable. The second explicitly sets the tracked mode in the Git index, including with `core.fileMode=false`, where Git ignores changes made by `chmod` alone. It can also stage changes to the contents of the file. Review `git diff --cached` before committing. With `core.fileMode=true`, changing only the index leaves the working tree out of sync and a later `git add` or `git commit -a` can undo the committed executable bit.

A passing `forbid` rule can also have a hint: `this revision has a match in different letter case`. The commit has for example `Build/` or `MAIN.O` while the rules are `forbid build` and `forbid *.o`. The result stays `PASS` because names are compared exactly. If the entry should be excluded too, add a rule with its spelling. Only the letters A to Z are compared this way. In the same way, `this revision has a match with its accented letters stored in another form` means that the commit has an entry that looks the same as the excluded name.

The third hint is `this revision has this name in a subfolder; paths start at the repository root`. The rule `forbid build` covers only a `build` at the root, and the commit has for example `lib/build`. If your instructions exclude that name everywhere, add a rule for each path, such as `forbid lib/build`. To find them, run `git -c core.quotePath=false ls-tree -r -t --name-only --full-tree HEAD` and look for the name, or replace `HEAD` with the commit ID you checked. The hint needs a complete tree listing and an entry whose path ends with a slash and the whole operand: `lib/rebuild` does not count, and a `*.` rule already covers every depth. The other two hints take priority.

The fourth hint is `write *.SUFFIX to cover every file with this ending`. A rule such as `forbid .o` names only the file `.o` at the root, so it passes while `main.o` is committed. Write `forbid *.o` if your instructions exclude every such file. The result stays `PASS` because names such as `.gitignore` and `.env` are real files that you may want to exclude alone. The hint needs a complete tree listing, a rule that starts with a dot and has no slash, and a file or symbolic link whose name ends with the whole operand, compared exactly. Folders and submodules do not count. Every other hint takes priority.

A failed `unlisted_files` check, which comes from [`allow` rules](#hand-in-only-these-files), names no file either. Its hint says how to list the names, with the same option as below. It can start with `this revision has a listed name in different letter case` or `this revision has a listed name with its accented letters stored in another form`. At least one file is then missing from the list for that reason only: rename it as described above, or correct the rule.

A failed `forbid` rule names no file. Its hint says how to list them:

- In `j spec check`: `add --show-paths to list the matching names`. The hint is absent when you use that option.
- In `j receipt --spec`: `run j spec check FILE --show-paths to list the matching names; add --commit with the remote_commit ID if it is not HEAD`. Replace `FILE` with your checklist and copy the full ID from the `remote_commit` row. Without `--commit`, the command reads your last local commit, which can differ from the one on the server.

Adding a matching path to `.gitignore` does not clear a failed `forbid` rule once the file is already committed, because Git keeps tracking committed files. Remove it from the index with `git rm --cached -- PATH` (or `git rm -r --cached -- DIR` for a directory), commit, push and run `j receipt --spec ~/handin.rules` again with the same rules file. The file stays in your working directory and remains in earlier commits of the history.

A passing `executable` rule can have a hint about the [first line of a script](#scripts-with-windows-line-ends).

A hint never changes a result. It never names another file. No hint means that no reason was certain. `j receipt` gives the same hints for its rules and for `--require`.

Results follow checklist order and show physical line numbers. All `allow` rules share one result after the others, without a line number. Missing objects, an incomplete listing or a change to HEAD during a default check produce exit 2. An incomplete listing also adds a [`tree_listing` row](#evidence). When the nearest `.git` is damaged, Git can silently use a repository in a parent directory. The command then reports UNKNOWN and exits 2 instead of checking that other project, also with `--commit`. A commit can satisfy the rules even with uncommitted changes. The command never checks remote status.

Submodule contents are not inspected. When the commit contains a submodule, the report ends with `SKIPPED submodules not inspected` and the exit code is unchanged. Inside a submodule directory the command checks that submodule's repository, so run it from the project you intend to submit. A bare repository must be [named with `GIT_DIR`](privacy.md).

If the commit cannot be resolved, its row says whether Git 2.45 or newer is required, no Git repository was found, or the commit is unavailable (for example before the first commit). See [local schema 1](specifications/local-check.md).

### Run a checklist from a Git hook

A `pre-commit` hook runs before the new commit exists. Since `j spec check` reads HEAD, the result applies to the previous commit. Use `post-commit` for feedback after committing or `pre-push` to block a push when the check fails.

For example, in a disposable repository with `j` on PATH and a reviewed checklist at `$HOME/handin.rules`, save this as the executable file `.git/hooks/pre-push`:

```sh
#!/bin/sh
exec j spec check "$HOME/handin.rules"
```

This hook checks HEAD. If you run `git push origin other-branch` while on a different branch, HEAD and the commit being pushed can differ. To verify another local branch, pass its full commit ID with `--commit`. After pushing that branch, run `j receipt --remote origin --branch other-branch --spec "$HOME/handin.rules"` to check the advertised commit against the same rules.

### Scripts with Windows line ends

A script written on Windows can be committed with CR LF line ends. If its first line is `#!/bin/sh` followed by a carriage return, the system looks for an interpreter whose name ends with that character, and `./run.sh` does not start. When a file of an `executable` rule starts with `#!` and its first line ends with CR LF in the checked commit, `j spec check` and `j receipt --spec` add this hint:

    PASS     executable_file  line 2    run.sh
      hint: first line ends with a carriage return; the script may not start on Linux or macOS

The rule stays `PASS`, because your instructions decide whether this matters. To convert the file in Git Bash, Linux or macOS and commit it:

    tr -d '\r' < run.sh > run.sh.new
    cat run.sh.new > run.sh
    rm run.sh.new
    git add run.sh
    git commit -m "Use LF line ends in run.sh"

`tr` removes every carriage return, so review `git diff --cached` before you commit. Using `cat` keeps the executable bit. If Git converts line ends in your clone, the file on disk can differ from the committed one: check the commit again with `j spec check`. To keep LF in every clone, add the line `*.sh text eol=lf` to `.gitattributes`.

The rule also covers other `.sh` files. A script committed with CRLF can then stay modified even in a fresh clone. Save unrelated edits first. From the repository root, stage `.gitattributes` and run `git add --renormalize .`. This reapplies the rules to all tracked files and can stage other edits too. Review `git diff --cached` and commit only the rule and the intended conversions.

A UTF-8 byte order mark, which some Windows editors add at the start of a file, also hides `#!` from the system. When the committed file starts with that mark followed by `#!`, the hint is:

      hint: a UTF-8 byte order mark comes before #!; the script may not start on Linux or macOS

A shell can then read the file as shell commands, even if `#!` names another program. When the first line also ends with a carriage return, one hint names both:

      hint: a UTF-8 byte order mark comes before #! and the first line ends with a carriage return; the script may not start on Linux or macOS

To remove the mark, first run `od -An -tx1 -N3 run.sh`. Only if it prints `ef bb bf`, run the commands above with `tail -c +4 run.sh > run.sh.new` as the first one, because it drops the first three bytes of any file. For both problems, use `tail -c +4 run.sh | tr -d '\r' > run.sh.new` instead. A script without `#!` gets neither hint about the mark.

The hints describe the committed bytes, not what `.gitattributes` does at checkout. Run `git check-attr eol -- run.sh` as well: if it prints `run.sh: eol: crlf` because of a committed `.gitattributes`, every clone, also on Linux and macOS, gets CR LF line ends and a script that does not start, even when `j` gives no hint. Change that line to `eol=lf` for your scripts.

Jalonne reads only local Git objects under 64 KiB (65,536 bytes), with at most two Git calls for every 16 `executable` rules. It never reads the working copy for this, runs the script or prints its content. The hint `first line not checked for a carriage return: file too large, or a Git object unreadable` means that nothing is known about the line ends or a byte order mark. Files are read in groups of 16, so one unreadable object also gives this hint to the others of its group. Only the first line is examined: no hint does not mean that the script works.

### What a pass does not tell

`spec check` evaluates the listed rules only. Exit 0 does not mean that the whole commit is ready to push, and some instructions [cannot be written as a rule](#what-a-checklist-cannot-check). It does not make three checks that `j receipt` makes:

| Receipt check | What it reports | How to check before a push |
| --- | --- | --- |
| `embedded_repos` | A repository inside yours, recorded without its files | [`j departure`](departure.md#embedded-git-repositories) |
| `outside_links` | A symbolic link that leads outside the repository | [`j departure`](departure.md#links-that-leave-the-repository), after committing |
| `lfs_content` | A required file that is only a Git LFS pointer | By hand: `git show HEAD:PATH` run through `head -n 3`, with the path from the repository root. A pointer starts with `version https://git-lfs.github.com/spec/v1`. |

After the push, `j receipt --spec "$HOME/handin.rules"` reports all three. It looks for LFS pointers only among the paths of `require` and `--require`, and it never verifies the content stored by Git LFS. Check that content yourself, for example in a fresh clone.

## What a checklist cannot check

For "hand in only these files", use [`allow`](#hand-in-only-these-files). Some other instructions have no rule, or only have one in part. The checklist then passes although the instruction is broken, so exit 0 does not cover the whole instruction sheet. Go through this table by hand.

| Instruction | What the rules can do | Command below |
| --- | --- | --- |
| No editor backups such as `main.c~` | `forbid` one exact path. `forbid *~` is invalid. [`allow`](#hand-in-only-these-files) refuses every name that you did not list. | Files |
| At least one source file in `src` | `require src/main.c` if you know a name. `require src/` is invalid. | Files |
| No `*.o` in one folder only | `forbid *.o` covers the whole repository. `forbid src/*.o` is invalid. `allow` can list what each folder may hold. | Files |
| No folder named `build` at any depth | `forbid` each known path. `forbid **/build` is invalid. `allow *.c` also accepts `build/x.c`. | Folders |
| No file above a size | Nothing | Sizes |
| No compiled program | `forbid` a known name, not `solver2` or another new one. `allow` refuses every unlisted name, but a program named `main.c` passes. | Files that are not text |
| One login per line in `AUTHORS` | `require AUTHORS`, even if it is empty | Text of a file |
| Names that Windows accepts | `forbid *.Identifier` for one kind of leftover file. No rule checks names for Windows in general. | [Windows-incompatible names](#windows-incompatible-names) |
| A tag named after a pattern | Nothing. `j receipt --tag` takes one exact name. | Tags |

Run the commands from the root of your trusted checkout. They only read the last local commit (HEAD). To examine another one, replace `HEAD` with its full ID, for example the one in the `remote_commit` row of a receipt.

**Files.** Compare this list with your instructions, line by line. It has every file of the commit and nothing else. A submodule is one line without its files.

    git -c core.quotePath=false ls-tree -r --name-only --full-tree HEAD

**Folders.** Look for the forbidden name at the end of each line. Git records no empty folder. A submodule is listed like a folder.

    git -c core.quotePath=false ls-tree -r -d --name-only --full-tree HEAD

**Sizes.** The number before the name is the size in bytes: 1 MiB is 1048576. A submodule has `-`.

    git -c core.quotePath=false ls-tree -r -l --full-tree HEAD

**Files that are not text.** This compares the commit with an empty tree. A line that starts with two `-` instead of two numbers is a file that Git does not treat as text, such as a compiled program, an image or a PDF. A script is text, and `.gitattributes` can change the answer for a file. Git can also miss a program, so inspect unfamiliar files without running them.

    git -c core.quotePath=false diff --numstat --no-ext-diff --no-textconv "$(git hash-object -t tree /dev/null)" HEAD

**Text of a file.** This prints the committed version, not your working copy.

    git cat-file blob HEAD:AUTHORS

**Tags.** This lists the local tags on HEAD. Compare the name with the pattern in your instructions by eye, letter by letter. Then check that exact name on the server.

    git tag --points-at HEAD
    j receipt --tag handin-1.0 --spec "$HOME/handin.rules"

A receipt can pass for any tag that leads to the right commit, even if its name does not follow the pattern.

A checklist holds at most 64 rules. One more gives the error `more than 64 rules, split the file`. For more, such as 20 exercises with four files each, split it into several files with their own header and check them one after the other. Each file must pass.

    j spec check "$HOME/handin-1.rules"
    j spec check "$HOME/handin-2.rules"

`j receipt` takes one `--spec`, so run it once per file too. If you use `allow`, read [how to split such a checklist](#hand-in-only-these-files).

### Windows-incompatible names

Copying a file with a Windows `Zone.Identifier` stream into the Linux filesystem in WSL can leave a separate file, such as `src/main.c:Zone.Identifier`. This occurred with PowerShell `Copy-Item` to the WSL filesystem. WSL's `cp` did not create the sidecar in the same test. If a sidecar is committed, Git for Windows can reject the checkout because of the colon in the tracked name.

Put `forbid *.Identifier` in your checklist to catch this suffix at any depth. It also matches other tracked names ending in `.Identifier`. The pattern `forbid *:Zone.Identifier` is invalid because suffix patterns must start with `*.`.

To spot common incompatible names in the latest commit, run this from the repository root in a shell such as Bash in WSL. It examines each path component, including folder names, and prints suspect paths with special characters escaped. It only reads the commit tree.

```sh
python3 -I - <<'PY'
import subprocess

paths = subprocess.check_output(
    ["git", "ls-tree", "-rz", "--name-only", "--full-tree", "HEAD"]
)
devices = {"CON", "PRN", "AUX", "NUL"}
devices.update(prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³")
for entry in paths.split(b"\0"):
    if not entry:
        continue
    path = entry.decode("utf-8", "surrogateescape")
    if any(
        part.endswith((" ", "."))
        or part.split(".", 1)[0].rstrip(" ").upper() in devices
        or any(ord(char) < 32 or char in '<>:"\\|?*' for char in part)
        for part in path.split("/")
    ):
        print(ascii(path))
PY
```

The check covers reserved characters and device names, plus trailing spaces and dots. For other Windows constraints, including path lengths, see [Microsoft's file naming rules](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file).

## See why a rule failed

A report normally names only what the checklist names. Add `--show-paths` to `j spec check` to see what made each failed rule fail.

    j spec check "$HOME/handin.rules" --show-paths

    FAIL     required_file    line 3    Makefile
      found symlink
    FAIL     forbidden_path   line 5    *.o
      match src/main.o
    FAIL     unlisted_files   1 committed file not listed
      unlisted notes.docx

For `require` and `executable`, `found` is the entry that the commit has at that exact path: `absent`, `mode 100644` (a regular file without the executable bit), `symlink`, `directory` or `submodule`. Submodule contents are not listed, so a path below a submodule is `absent`. For `forbid`, up to 10 matching entries are listed per rule in Git tree order, followed by the number of other matches. A name longer than 4,095 bytes is counted without being printed. A matching directory is listed by its own name, not by the files inside it. For `unlisted_files`, the files that no rule lists follow the same limits. Each file of an unlisted folder is one of them. Names use the same byte escaping as other report output. Nothing is added to passing or `UNKNOWN` rules, and `j receipt` has no such option because its report is meant to be shared. Its [hint](#check-a-local-commit) names this command instead. Read [privacy and limits](privacy.md) before sharing this output.

## Evidence

Receipt checks the advertised commit tree using local objects. The working copy can supply a hint for a path that already failed, but never replaces the commit tree. A pass means the reviewed conditions held for that revision.

If the remote answers without the requested ref, the spec checks are SKIPPED. No rule was checked, and the missing ref makes the receipt exit 1.

The listing covers the whole commit, including tracked vendor and generated folders, and has no size limit: rules are evaluated while Git writes it. If the tree is missing, or Git fails, times out or stops before the end of the listing, the spec checks are UNKNOWN whatever was read before. In both receipt and spec check, a `tree_listing` UNKNOWN row follows them with the detail `Git tree listing incomplete`, and the cause when Git timed out, was killed or could not start. If a very large commit needs more time, raise the [Git time limit](commands.md#git-time-limit).

Separate `receipt --require PATH` checks remain independent. They check that individual files are present, without checking executable or forbidden rules.

Jalonne does not inspect submodule contents:

- A `forbid` path inside a submodule is UNKNOWN and the command exits 2. Forbid the submodule path itself to reject the whole submodule.
- A `*.` pattern covers only entries listed in this repository and can pass even if a submodule contains a match.
- An allowed submodule can hold any file. Its path must be listed like any other.
- A path inside a submodule fails `require` and `executable` because these rules need a file tracked by this repository.

The JSON rule check IDs are `required_file`, `executable_file` and `forbidden_path`. Each detail is the supplied operand. `unlisted_files` appears only with an `allow` rule, and its detail has the number of files that no rule lists.
