# Committed path comparison schema 1

Use `j resume --changes --json` with an optional session number or `--project NAME`. Require exit 0, schema 1 and scope `committed_paths` before using the path list. A synthetic example follows.

```json
{
  "schema": 1,
  "scope": "committed_paths",
  "from": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "to": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "changes": [
    {"status": "M", "path": "Makefile"},
    {"status": "A", "path": "src/parser.c"}
  ]
}
```

The `from` and `to` fields hold the full saved and current commit IDs. Each change includes a one-letter Git status and a repository-relative path. A means added, D deleted, M modified and T type changed. Mode changes can produce M. Do not rely on a particular ordering. Each path byte maps to the Unicode code point with the same numeric value, as in [receipt JSON](receipt.md). Text output shows printable UTF-8 names instead and is not meant for parsing. Treat paths as untrusted data.

An empty list is a successful comparison with no net differences. Exit 1 means no unique session. Exit 2 means the comparison or output failed. Selection and inspection errors return a schema 1 error object with a [stable code](codes.md) and without a path list. Output failure can leave unusable JSON. Invalid arguments return 64 and leave stdout empty.

Ordinary `j resume --json` keeps its [session contract](../workspace.md#automation).
