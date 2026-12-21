# Verification and candidate builds

[Verify Jalonne](../.github/workflows/ci.yml) runs on pull requests, pushes to main and manual dispatch. Every job has a fifteen-minute limit. A newer run for the same event and ref supersedes an older one.

## Checks

| Hosted image | Architecture | Compiler | Purpose |
| --- | --- | --- | --- |
| ubuntu-24.04 | x86-64 | GCC and Clang | Strict builds, integration and packaging |
| ubuntu-24.04-arm | ARM64 | GCC | Native Linux ARM tests and packaging |
| macos-15 | Apple Silicon | Apple Clang | Native macOS tests and packaging |
| macos-15-intel | Intel | Apple Clang | Native macOS tests and packaging |

The matrix is a test plan. Verify the actual results for the proposed commit before advertising compatibility. [Runner availability and resource limits](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) can change. Mac and Arm capacity may affect queue times. Check Actions quotas before enabling private runs.

The quality job runs on Ubuntu x86-64. It checks text formatting, parses Clang static analyzer reports for production sources and runs the test suite with address, leak and undefined-behavior checks. The extra slow test deliberately stalls a fake Git process. Analyzer diagnostics require investigation and an explicit fix or documented resolution.

For a local approximation, run these commands in a disposable, trusted checkout with the build and test dependencies installed.

    make check-format
    make -B CC=gcc CFLAGS="-O2 -g -Werror" test
    make -B CC=clang CFLAGS="-O2 -g -Werror" test
    python3 -B tests/distribution.py
    ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 \
      make -B CC=clang CFLAGS="-O1 -g -Werror -fsanitize=address,undefined -fno-omit-frame-pointer" test
    python3 -B tests/safety.py ./j --slow

Run the analyzer step from the workflow in Bash for the exact diagnostic gate. With actionlint installed, run `actionlint .github/workflows/ci.yml` to validate workflow edits. The Python formatting check never rewrites sources. It requires UTF-8, Unix line endings, a final newline, no trailing whitespace, no tabs in C, Python or YAML, valid Python syntax and no leading space before Makefile recipe tabs. It also checks inline relative Markdown links and images against the available files, without visiting external URLs. It checks tracked and non-ignored new source files, with a directory-based fallback in source archives.

The package test checks formatting and the example rules from the rebuilt source archive. Linux runners also compare the live pseudo-terminal replay and preview with the committed demonstration.

## Maintainer controls

- Keep [Actions permissions minimal](https://docs.github.com/en/actions/reference/security/secure-use). Grant only read access to repository contents, keep fork approval enabled and avoid self-hosted runners for contributions. The workflow never requests publishing keys. Checkout discards credentials. Use the ordinary pull request event for untrusted code.
- Require the matrix and quality checks before merging once the first successful workflows establish their names. Protect main against force pushes. Review edits to the workflow, build files and packaging scripts carefully. These settings require repository administrator action.
- The [Dependabot configuration](../.github/dependabot.yml) requests weekly GitHub Actions updates. Review the upstream owner, full commit SHA and release changes before merging. See [GitHub's Actions update guide](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/auto-update-actions).

## Manual staging only

When an approved revision is on main, a maintainer can select **Actions → Verify Jalonne → Run workflow → main**. The workflow must already be on the default branch. The candidate jobs require all checks to pass. Each native runner builds two independent sets of archives, compares their bytes, verifies SHA-256 checksums and stores candidates for seven days as workflow artifacts. A failed comparison blocks that platform. This tests repeatability on one runner, without establishing reproducibility across compilers, images or hosts.

Confirm the source revision, review the candidate contents and compare source archives across platforms. Independently validate the installation and document the runtime requirements for each platform. Publish checksums through a trusted channel only after a separate release decision. Artifacts are accessible to eligible repository readers. The workflow has no tag, release, signing or external upload step beyond GitHub's short-lived workflow artifact storage. See [distribution](distribution.md).

## Homebrew release checks

The [tap workflow](../.github/workflows/homebrew.yml) tests the stable formula on disposable Intel and Apple Silicon macOS runners. Pull requests use the checked-out tap. Pushes to main and manual runs compare the public tap with the checkout. The job checks the formula against the release manifest, builds from the public source archive, runs the formula test and audit, checks the linked command and verifies removal. The tested version follows the stable release independently of ongoing work on main. The job uses read-only repository access. Homebrew runs formula code, so review changes before approving a fork run.
