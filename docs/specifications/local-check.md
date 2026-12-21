# Local checklist schema 1

Run `j spec check FILE --json` for one JSON object. Require `schema` equal to 1 and `scope` equal to `local_commit`. The source is `HEAD` by default or `explicit` with `--commit OID`. The result makes no claim about a server, work in progress or academic acceptance.

For a two-line checklist with the header followed by `require Makefile`, a missing file produces a report like this one. The example uses a synthetic commit ID.

```json
{
  "schema": 1,
  "scope": "local_commit",
  "source": "HEAD",
  "checks": [
    {"id": "commit", "status": "PASS", "detail": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
    {"id": "required_file", "status": "FAIL", "detail": "Makefile", "line": 2}
  ],
  "exit_code": 1
}
```

The first check identifies the commit on success or reports `UNKNOWN` when unavailable. The remaining rule checks follow checklist order. Each has a one-based physical `line` including blank lines and comments, an operand in `detail`, and an ID of `required_file`, `executable_file` or `forbidden_path`. Byte escaping follows the [receipt encoding](receipt.md). Repeated IDs are significant.

If HEAD changes or becomes unavailable during inspection, a final `snapshot` check reports `UNKNOWN`. The listed results still refer to the first commit. A missing tree or an incomplete listing makes all rule checks `UNKNOWN`.

Exit 0 means all rules passed. Exit 1 means at least one failed. Exit 2 takes precedence when evidence is incomplete. Output or allocation failure can also return 2 without a usable report. Invalid arguments or checklist input return 64 with an empty stdout. Always check the process status.
