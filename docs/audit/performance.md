# Local measurements for 0.2.0

Debian x86-64, GCC 14.2 with -O2 -g, Git 2.47.3 and Python 3.13.5, 21 December 2026. The starting revision was 3d40c05. The candidate used production sources from 91530fe. All remote endpoints were local bare repositories. The shared host and warm filesystem caches limit generalization.

## Comparing the same fixture

Build both trusted checkouts with identical flags, then run `python3 -B tests/compare.py /path/to/old/j ./j`. These medians include process startup, with 11 measurements after two warmups per command. The new implementation looks up up to 16 literal required paths in one Git invocation while preserving duplicates and input order.

| Operation | Baseline ms | Candidate ms |
| --- | ---: | ---: |
| Receipt with 64 required files | 127.34 | 39.85 |
| Receipt without path requirements | 31.65 | 32.37 |
| Dashboard JSON | 10.45 | 9.61 |
| Scan 1,000 synthetic project markers | unavailable | 7.24 |
| Fuzzy search of that index | unavailable | 0.99 |
| Resolve one unique project | unavailable | 1.29 |

The 64-path result was 3.2 times as fast on this fixture. A simple receipt was slightly slower on this run. The two builds run in sequence, so small differences can reflect scheduling and caching.

## Scaling tracked files

Run `python3 -B tests/benchmark.py` on Linux. It builds five fresh copies, creates synthetic files of 128 bytes each, checks exit codes and measures 30 runs after three warmups. Each cell gives median / nearest-rank p95 in milliseconds. Dirty means one modified and one untracked file. Missing uses an unreachable local path. No network delay is represented.

| Files | Clean baseline | Clean candidate | Offline candidate | Missing candidate | Dirty candidate |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 36.21 / 54.76 | 32.60 / 36.09 | 26.80 / 30.79 | 21.51 / 25.07 | 33.03 / 37.46 |
| 1,000 | 46.06 / 74.84 | 41.17 / 45.77 | 35.33 / 39.25 | 28.25 / 32.15 | 42.11 / 46.33 |
| 10,000 | 116.61 / 168.58 | 101.84 / 105.90 | 94.18 / 100.55 | 88.90 / 91.37 | 100.10 / 105.47 |

Earlier development runs for the 10,000-file clean case ranged down to 43.53 ms median. Treat that variability as a reason to repeat measurements on a dedicated host. Here the median build time went from 1,128 to 1,079 ms. The debug binary grew from 205,288 to 276,104 bytes. Candidate help was 0.49 / 0.55 ms. Sampling the Jalonne process via /proc every millisecond observed 2,000–2,204 KiB peak RSS across the three clean cases. Sampling can miss peaks and excludes Git children.

## Coverage

A separate GCC -O0 --coverage run of make test exercised 87.30% of 2,055 production lines reported by gcov, including 92.80% of receipt.c and 60.29% of git.c. The latter includes forked children that can exec without flushing counters. Mock binaries and the optional slow test are excluded. [Reproduction steps](../testing.md)

After adding the interactive sweep, the same separate GCC coverage procedure reported 87.93% of 2,320 production lines and 92.02% of the 238 lines in overview.c. The timing table above describes the earlier revision and excludes interactive input and review time.
