# Initial architecture assessment

The project directory was empty and had no Git metadata. The founder confirmed there was no V1. No previous entry point, dependency, build rule, state, installer or error convention could be audited.

The first design uses a short-lived C process with no persistent state. A narrow Git adapter avoids implementing Git protocols. Keep check evaluation independent of output formatting. A single scratch buffer bounds memory. The tradeoffs are process startup overhead, reliance on trusted Git configuration, and sequential observations. The first target for profiling is repeated subprocess startup, especially for many required paths. See [architecture](../architecture.md).

## 0.2.0 reassessment

Profiling confirmed the high cost of repeated Git process startup. Required paths now run in bounded groups, with results emitted in original order. Local context and the search index now have separate private stores. Dashboard startup still avoids scanning saved repositories. See [the boundary decision](../decisions/003-discovery-and-evidence.md) and [measurements](performance.md).
