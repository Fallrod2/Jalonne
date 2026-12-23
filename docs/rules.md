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

Use a regular file up to 65,536 bytes. The final path component cannot be a symlink. Empty lines and lines beginning with # are ignored. Use LF or CRLF. Start with the exact version header and add 1 to 64 rules. Separate each keyword and its operand with one space. Paths are literal, case-sensitive, repository-relative and at most 4,095 bytes. Spaces inside names are allowed. Do not quote names. Leading or trailing spaces, control bytes, backslashes, glob characters, empty components and dot segments are invalid.

- `require` checks for a regular file. Symlinks and directories fail.
- `executable` also requires the tracked Git mode 100755. It never runs the file.
- `forbid` rejects any matching entry including trees and symlinks. The only pattern syntax is a leading `*.` followed by a literal suffix without slashes. It applies at every depth, including hidden names.

Invalid input, duplicate operands and a required path matching a forbidden operand return 64. Use executable alone for a required executable. Validate the rules against your instructions separately. The parser cannot infer which files or destinations your instructor intended.

## Finding a mistake

A message such as `Invalid spec at line 7: duplicate path.` points to the second occurrence. Count blank lines and comments when locating it. LF and CRLF each end one line. For conflicting rules, check earlier requirements and forbidden paths, including parent directories. The parser stops at the first error.

A missing header or empty rule set can have no specific offending line. Unreadable, oversized and unsuitable files share a generic diagnostic. Check the regular file requirement, permissions and size before retrying.

## Check a local commit

Try `./j spec check examples/jalonne.rules` in a trusted Git checkout of Jalonne after building it. The [example](../examples/jalonne.rules) requires the local checker source file and excludes object files. A source tarball alone has no Git history.

For your own project, run these commands from its trusted checkout with the installed command.

    j spec check "$HOME/handin.rules"
    j spec check "$HOME/handin.rules" --commit "$SAVED_COMMIT" --json

The first command reads the last commit (HEAD). The second requires a full lowercase commit ID that you already have locally. A detached HEAD works. A branch name, short ID or revision expression is invalid. If the checklist filename starts with a dash, prefix it with `./`.

For example, if line 3 requires `Makefile` and you have only staged the file, the result stays `FAIL` at line 3. Check what you intend to commit and run the command again after committing. Use `j receipt --spec "$HOME/handin.rules"` separately to verify the intended server target.

Results follow checklist order and show physical line numbers. Missing objects, an incomplete listing or a change to HEAD during a default check produce exit 2. A commit can satisfy the rules even with uncommitted changes. The command never checks remote status. See [local schema 1](specifications/local-check.md).

## Evidence

Receipt checks the advertised commit tree using local objects. It never substitutes the working copy. A missing tree or a recursive Git listing over 1 MiB makes the spec checks UNKNOWN. If the remote answers without the requested ref, they are SKIPPED: no rule was checked, and the missing ref makes the receipt exit 1. No submodule contents are inspected. Separate `--require` checks remain independent. JSON check IDs are `required_file`, `executable_file` and `forbidden_path`. Each detail is the supplied operand. A passing result means the reviewed conditions held for this revision.
