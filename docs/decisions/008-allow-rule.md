# 008. Refuse every file that the checklist does not list

"Hand in only these files" is a common instruction, and `forbid` only excludes names that someone thought of. Add `allow` to the [checklist](../rules.md#hand-in-only-these-files). With at least one such rule, a committed file, symbolic link or submodule that no `allow`, `require` or `executable` rule lists makes one check fail. It needs only the names that are already read, so there is no other Git call and no file content.

Keep the header `jarvis-spec 1`. Older versions refuse the unknown keyword with exit 64, so they can never pass by mistake, and files without `allow` keep their meaning. A `jarvis-spec 2` header would give the same refusal and force two formats on everyone. A command option was rejected too, because the result would no longer depend on the reviewed checklist alone. So was a check per `allow` rule, because an extra file belongs to no rule. A check of the file type, for compiled programs, would have to read contents.

Accept a path with everything below it, `*.SUFFIX` at any depth and `DIR/*.SUFFIX` for the files directly in a folder. General globs were rejected: `*`, `**` and `?` mean different things in a shell, in Git and in `.gitignore`, and one that is too wide passes unnoticed.

Decide in favour of failing. Compare bytes, and give a hint for another letter case or another stored form of an accent. A suffix applies to the last component only, so `allow *.c` does not list `x.c/prog`. It never lists a submodule, whose files are unread. Unseen characters, quotes and trailing comments need no refusal, unlike in `forbid`: a wrong `allow` rule lists too little and fails visibly. Refuse a brace list anyway, because the reason is more useful than a failure.

The order of rules has no effect. `allow` contradicts no other rule, and a forbidden name fails even if it is allowed. Ignore files, attribute files and a committed checklist get no exception, because the instructions decide whether they belong in the submission.
