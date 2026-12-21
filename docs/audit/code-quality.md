# C engineering review

Reviewed the 15 production translation units for 0.2.0 on Debian x86-64 on 21 December 2026. The code uses C17 and POSIX, explicit argument vectors, bounded records, heap buffers for large responses and independent state and inspection modules. Git output with NUL separators is checked against the response length. Full SHA-1 and SHA-256 object IDs are covered with disposable Git repositories.

## Results

- The full suite passed with GCC 14.2 and Clang 19.1.7 under `-std=c17 -Wall -Wextra -Wpedantic -Werror`. Both runs exercised Bash, Zsh and Fish. A separate GCC AddressSanitizer and UndefinedBehaviorSanitizer build passed with leak detection enabled.
- Clang static analysis produced 15 reports and zero diagnostics. GCC 14.2 `-fanalyzer` flagged three child descriptor assignments. The [process review](process.md) explains why they are retained through exec. No warning suppression was added.
- Valgrind 3.24 Memcheck returned zero errors for 13 invocations of the production CLI covering discovery, navigation, context, inspection, live and offline receipts and removal of state. Git executables were outside this check. See [testing](../testing.md).
- Interrupts, closed standard descriptors, partial clones, stalled children, oversized output and terminal restoration have regression tests. The slow timeout case ran separately. Cross-platform CI is configured. Only local Linux execution is evidenced here.

## Residual risk

Signals and sequential Git observations can race with filesystem changes. Tests cannot cover all external helpers, power loss during a write or an uninterruptible filesystem. Memory checks cover executed paths. Inspect new parsers for byte limits, integer range, duplicate records and early-return ownership. Keep direct tests of process behavior alongside static analysis. See [measurements](performance.md).

## Interactive sweep follow-up

With screen and overview added, the strict GCC and Clang suites, GCC ASan/UBSan and the separate slow timeout test passed on Debian x86-64. Clang produced 17 reports with no diagnostics. The earlier Valgrind result applies to the pre-overview CLI. Pseudo-terminal tests exercised a cancelled Git process, a subsequent scan, navigation across 32 sessions, note redaction and a 38×14 window.

## Hosted build verification

The 21 December 2026 run on c5deb67 passed the full test and packaging jobs on Ubuntu 24.04 x86-64 (GCC and Clang), Ubuntu 24.04 arm64 (GCC) and macOS 15 Intel and Apple Silicon (Apple Clang). The separate quality job passed. Bash ran on all five jobs and Zsh on both Mac jobs. Fish was exercised locally. The macOS fixture checks use physical paths for private state and process pending terminal input before comparing every attribute.

A subsequent comparison of the four staged archives identified identical uncompressed source tar streams with different gzip compression levels. The packager now fixes the compression level and the tests check the gzip headers. Verify checksums on the exact candidate before distribution.
