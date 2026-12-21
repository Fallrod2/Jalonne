# C engineering review

The initial repository had no code or compiler baseline. The prototype uses C17 and POSIX, explicit buffer lengths, fixed argument limits and a single scratch allocation. The child redirects stdin and stderr, passes arguments directly to Git, closes pipe ends and transfers standard descriptors to exec. The parent caps output and waits for termination. Git output with NUL separators is parsed by record length. Full SHA-1 and SHA-256 object IDs are accepted.

Strict compilation passed. GCC static analysis flagged the three descriptors intentionally assigned to standard streams in the child. Review this separately from heap ownership. The integration suite passed under AddressSanitizer and UndefinedBehaviorSanitizer. Pending tests include closed standard descriptors, interruption, process group cleanup and oversized replies. Treat all future truncation as incomplete evidence. Consider separating target resolution from the CLI when manifest support arrives.
