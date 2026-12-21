# Linux baseline

The project started without a binary or tests. The first implementation was measured on a shared Debian x86-64 host with GCC 14.2 and Git 2.47.3. The median of five clean single-job Make builds was 296 ms with the default -O2 -g flags. The executable was 65,024 bytes. Help took 0.58 ms median and 0.72 ms at p95.

Run `python3 tests/benchmark.py` from the checkout. The script builds a temporary copy, creates synthetic local repositories and checks exit codes. Each time in the table is the median and nearest-rank p95 in milliseconds, including process startup and JSON output to /dev/null. Each case uses three warmups and 30 measured runs. No network service is involved.

| Tracked files | Clean | Offline flag | Unreachable path | Dirty | Sampled peak RSS in KiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 37.76 / 68.18 | 20.11 / 24.75 | 19.69 / 30.07 | 28.67 / 46.45 | 1872 |
| 1,000 | 34.65 / 48.40 | 28.84 / 35.46 | 25.96 / 31.16 | 35.53 / 46.06 | 1744 |
| 10,000 | 116.85 / 194.30 | 83.57 / 110.61 | 75.29 / 79.84 | 82.60 / 85.32 | 1680 |

Each file starts at 128 bytes. The dirty case changes one tracked file and adds one untracked path. A separate clean invocation samples the Jarvis process high-water mark in /proc every millisecond. Sampling can miss peaks and excludes Git children. Concurrent load and cache state varied. Avoid inferring that dirty repositories are faster or that a network request will finish in these times.

## Coverage

With GCC --coverage at -O0, the integration suite exercised 79.89% of 348 production lines reported by gcov. The breakdown is 90.83% for receipt.c, 100% for report.c and 46.24% for git.c. The latter includes forked child paths that may leave no counters after exec. The scripted adapter tests are excluded. Timing and coverage use separate builds.
