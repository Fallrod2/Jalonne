# 004. Locate checklist errors without echoing input

Both validation and receipt use the same bounded loader. Count physical lines while scanning the original bytes so comments, empty lines and CRLF keep their positions. Reject controls before treating a line as a C string. Retain the existing file size and rule limits.

Skip one UTF-8 byte order mark at the start of the file. Editors that add it often write CRLF too, and it hides nothing: the first line still has to be the header, a comment or blank. A mark anywhere else keeps its meaning as a character.

Report the first malformed line and a fixed reason on stderr. A missing section or an unreadable file has no useful line number. Keep those errors file-wide. Never interpolate a path, rule or other user-controlled bytes into a diagnostic. Receipt validation finishes before Git inspection or JSON output begins. Invalid input keeps exit status 64.

Reject a trailing comment in a `forbid` rule. It would silently join the name and report an exclusion that can never match as passed. Requirements fail in the same case, so they keep accepting names that contain a space followed by #.

Refuse a brace list, a `{` followed later by a comma and a `}`, in a `forbid` rule for the same reason. Shells read `*.{o,a}` as two names, but the rule would look for one literal name and pass. A real name of that form is rare and can still be excluded through its parent directory. Do not expand the list: one rule per line keeps line numbers and results clear.

Treat Unicode spaces and zero-width characters at the edges of a `forbid` operand, or next to # as above, in the same way. The set is fixed in the source so that a checklist has the same meaning in every locale.

Refuse invisible characters anywhere in a `forbid` operand. Khmer and Thai text can use U+200B between words, and right-to-left names can carry direction marks. An explicit error is better even there than an exclusion that passes. Joiners, variation selectors and Unicode spaces do belong to correct names. Refusing them would block Persian and emoji names, and judging them by script would still miss cases where a joiner changes nothing on screen. Accept them and compare such an operand by appearance, on both sides, so it can report `FAIL` on a lookalike but never pass unnoticed. Operands without them keep the exact byte comparison. Visible lookalikes, such as a Cyrillic letter or a differently composed accent, stay out of scope.
