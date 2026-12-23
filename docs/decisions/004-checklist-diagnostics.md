# 004. Locate checklist errors without echoing input

Both validation and receipt use the same bounded loader. Count physical lines while scanning the original bytes so comments, empty lines and CRLF keep their positions. Reject controls before treating a line as a C string. Retain the existing file size and rule limits.

Report the first malformed line and a fixed reason on stderr. A missing section or an unreadable file has no useful line number. Keep those errors file-wide. Never interpolate a path, rule or other user-controlled bytes into a diagnostic. Receipt validation finishes before Git inspection or JSON output begins. Invalid input keeps exit status 64.

Reject a trailing comment in a `forbid` rule. It would silently join the name and report an exclusion that can never match as passed. Requirements fail in the same case, so they keep accepting names that contain a space followed by #.

Treat Unicode spaces and zero-width characters at the edges of a `forbid` operand, or next to # as above, in the same way. The set is fixed in the source so that a checklist has the same meaning in every locale. Joiners are common inside Persian or Indic names and in emoji, so accept them there. Variation selectors can end a visible emoji name and stay valid at the edges too.
