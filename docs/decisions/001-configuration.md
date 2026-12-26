# 001. Explicit, non-executable assignment rules

Start with repeated --require flags for individual files and a small, versioned [checklist](../rules.md) for reusable conditions. The three predicates need one operand per line and no nesting. A fourth, [`allow`](008-allow-rule.md), was added later. Reject unknown syntax, contradictions and duplicate operands before contacting a remote. The format has no commands, transport options, includes, environment expansion or implicit discovery.

JSON offers strong interoperability but needs a parser and lacks comments. TOML supports comments and structured data. YAML brings aliases and more complex parsing. Git config supports includes and scope inheritance, which complicate trust. No additional parser library is required for the selected subset. Reconsider a maintained structured parser if nested data becomes necessary.

Keep a user-approved copy outside the checkout. Use comments for the source and page of each reviewed rule. Any future extraction from an assignment must preserve provenance and require review of ambiguous instructions. Keep build execution separate.
