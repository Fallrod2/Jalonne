# Verification and candidate builds

[Verify Jalonne](../.github/workflows/ci.yml) runs on pull requests, pushes to main and manual dispatch. The scope check has a five-minute limit. Native Linux tests and quality have 25 minutes, native macOS tests have 40 and the remaining jobs have 15. A newer run for the same event and ref supersedes an older one.

## Guide edits

A pull request that edits only existing guides on the [short list](../.github/ci_scope.py) runs two Ubuntu jobs. `scope` checks the parents of the proposed merge and compares its entire tree with the base. `quality` checks formatting, local Markdown links and the documented check IDs, statuses and JSON codes. GitHub lists the native and minimum-version jobs as skipped, so these changes do not reserve a macOS runner. Their names stay visible for branch protection.

The full suite runs for mixed changes, new or deleted files, renames, mode changes, guides with examples exercised by tests, pushes to main and manual runs. An empty diff or unexpected merge parents also select the full suite. If classification fails, the required `quality` job fails.

To check the selection rules locally, run `python3 -B .github/test_ci_scope.py`. Review the list whenever a test starts running an example from a guide.

## Checks

| Hosted image | Architecture | Compiler | Purpose |
| --- | --- | --- | --- |
| ubuntu-24.04 | x86-64 | GCC and Clang | Strict builds, integration and packaging |
| ubuntu-24.04-arm | ARM64 | GCC | Native Linux ARM tests and packaging |
| macos-15 | Apple Silicon | Apple Clang | Native macOS tests and packaging |
| Alpine 3.20 container on ubuntu-24.04 | x86-64 | GCC | Tests with musl and the oldest supported Git and Python |

The x86-64 GCC job and the Apple Silicon job install Zsh and Fish and set `JALONNE_REQUIRE_SHELLS=1`, so a missing shell fails them. Other jobs and local runs skip a shell that is not installed. The installed shell versions follow the runner's package manager.

The matrix is a test plan. Verify the actual results for the proposed commit before advertising compatibility. [Runner availability and resource limits](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) can change. Mac and Arm capacity may affect queue times. Check Actions quotas before enabling private runs.

The quality job runs on Ubuntu x86-64. It checks text formatting, parses Clang static analyzer reports for production sources and runs the test suite with address, leak and undefined-behavior checks. Any sanitizer finding is fatal. `-fno-sanitize-recover=all` stops at the first undefined operation, and [tests/sanitizer_options.c](../tests/sanitizer_options.c) compiles exit status 86 into the build because most suites start j with a fresh environment. [tests/sanitizer.py](../tests/sanitizer.py) checks both with deliberately faulty programs before the suite. The extra slow test deliberately stalls a fake Git process. A last step runs `make fuzz`, a fixed-seed mutation pass over the parsers described in [testing](testing.md). Analyzer diagnostics require investigation and an explicit fix or documented resolution.

For a local approximation, run these commands in a disposable, trusted checkout with the build and test dependencies installed.

    make check-format
    make -B CC=gcc CFLAGS="-O2 -g -Werror" test
    make -B CC=clang CFLAGS="-O2 -g -Werror" test
    python3 -B tests/distribution.py
    export CC=clang LDFLAGS=tests/sanitizer_options.c
    export CFLAGS="-O1 -g -Werror -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer"
    python3 -B tests/sanitizer.py
    make -B CC="$CC" CFLAGS="$CFLAGS" LDFLAGS="$LDFLAGS" test
    python3 -B tests/safety.py ./j --slow
    unset CC CFLAGS LDFLAGS
    make fuzz

Run the analyzer step from the workflow in Bash for the exact diagnostic gate. With actionlint installed, run `actionlint .github/workflows/ci.yml` to validate workflow edits. The Python formatting check never rewrites sources. It requires UTF-8, Unix line endings, a final newline, no trailing whitespace, no tabs in C, Python or YAML, valid Python syntax and no leading space before Makefile recipe tabs. It also checks inline relative Markdown links and images against the available files, without visiting external URLs. It checks tracked and non-ignored new source files, with a directory-based fallback in source archives.

The package test checks formatting and the example rules from the rebuilt source archive. Linux runners also compare the live pseudo-terminal replay and preview with the committed demonstration.

## Minimum versions

The documentation requires Git 2.45+ to run j and Python 3.9+ to run the tests, and directs musl systems to a source build. The `musl, Git 2.45, Python 3.9` job checks all three in one container, whose image is pinned by digest. It stops if the image or a package supplies another libc or another minor release of Git or Python. The tests run as an unprivileged user, since root bypasses the permission failures they provoke.

GCC, Make, Bash, Git, OpenSSH and OpenSSL come from the Alpine 3.20 repository when the job runs, so their patch releases can change. Zsh and Fish are not installed there. The job does not test packaging, since there is no musl archive, and ARM64 with musl is not covered.

## Maintainer controls

- Keep [Actions permissions minimal](https://docs.github.com/en/actions/reference/security/secure-use). Grant only read access to repository contents, keep fork approval enabled and avoid self-hosted runners for contributions. The workflow never requests publishing keys. Checkout discards credentials. Use the ordinary pull request event for untrusted code.
- Require the matrix and quality checks before merging once the first successful workflows establish their names. Protect main against force pushes. Review edits to the workflow, build files and packaging scripts carefully. These settings require repository administrator action.
- The [Dependabot configuration](../.github/dependabot.yml) requests weekly GitHub Actions updates. Review the upstream owner, full commit SHA and release changes before merging. See [GitHub's Actions update guide](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/auto-update-actions).

## Manual staging only

When an approved revision is on main, a maintainer can select **Actions → Verify Jalonne → Run workflow → main**. The workflow must already be on the default branch. The staging jobs wait for the test matrix and the quality job only. They do not wait for the [minimum versions job](#minimum-versions), so confirm that it passed in the same run before using a candidate. Each native runner builds two independent sets of candidates, compares their bytes, verifies SHA-256 checksums and stores candidates for seven days as workflow artifacts. A failed comparison blocks that platform. Each runner also checks its executable against the [minimum platform versions](distribution.md#minimum-platform-versions). This tests repeatability on one runner, without establishing reproducibility across compilers, images or hosts.

| Download | Staging job |
| --- | --- |
| jalonne-VERSION-linux-x86_64.tar.gz | ubuntu-24.04 |
| jalonne-VERSION-linux-arm64.tar.gz | ubuntu-24.04-arm |
| jalonne-VERSION-macos-arm64.tar.gz | macos-15 |
| jalonne-cli_VERSION_amd64.deb | ubuntu-24.04 |
| jalonne-cli_VERSION_arm64.deb | ubuntu-24.04-arm |
| jalonne-VERSION-source.tar.gz | All three. The copies must be identical. |
| jalonne.rb | All three. The copies must be identical. |

The formula pins the digest of the source archive built beside it. Each runner's SHA256SUMS covers only its own files. The staging job does not install the candidate formula with Homebrew.

Testing and staging on Intel Macs are paused. No native archive is published for them, so their users [build from source](distribution.md#install-from-source).

After all three runners succeed, one more job downloads their artifacts. It fails if the source archives or formulas differ, the formula does not pin that source archive, a checksum does not match, or a runner's file set is incomplete, unexpected or for another version. Otherwise it stores the source archive, the formula, the three native archives, both Debian packages and one `SHA256SUMS` covering them as `release-candidate-COMMIT` for seven days.

Confirm the source revision and review the combined candidate contents. Independently validate the installation and state the minimum platform versions in the release notes. Publish only after a separate release decision, following the [release sequence](distribution.md#release-sequence). Artifacts are accessible to eligible repository readers. The workflow has no tag, release, signing or external upload step beyond GitHub's short-lived workflow artifact storage. See [distribution](distribution.md).

## Homebrew release checks

The [tap workflow](../.github/workflows/homebrew.yml) tests the stable formula on a disposable Apple Silicon macOS runner. Pull requests use the checked-out tap. Pushes to main and manual runs compare the public tap with the checkout. The job checks the formula against the release manifest, builds from the public source archive, runs the formula test and audit, checks the linked command and verifies removal. The tested version follows the stable release independently of ongoing work on main. After the install, the job takes the archive Homebrew downloaded, checks it against the formula's SHA-256 and extracts it. `tests/changes.py` and `examples/jalonne.rules` both come from that archive, not from the checkout, and the checklist runs against a temporary commit of the extracted files. A test changed on main therefore cannot fail an older release. `tests/distribution.py` runs that step on Linux and macOS with stand-ins for `brew` and `j`. The workflow file and the formula still come from the checkout. The job uses read-only repository access. Homebrew runs formula code, so review changes before approving a fork run.
