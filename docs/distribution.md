# Installation and distribution

Jalonne runs locally on POSIX systems with Git 2.45 or newer. Use a trusted checkout on a machine you control. See [release v0.9.0](https://github.com/Fallrod2/Jalonne/releases/tag/v0.9.0) for seven downloads and their [reviewed manifest](releases/v0.9.0/SHA256SUMS): native archives for Linux x86_64, Linux arm64 and Apple Silicon Macs, two Debian packages, the source archive and the Homebrew formula. There is no native archive for Intel Macs, so [build from source](#install-from-source) there. For a source build, choose `jalonne-0.9.0-source.tar.gz`. GitHub also generates separate source snapshots.

Compare the release checksums with the copy in the signed Git commit from a trusted checkout. This records the reviewed bytes. It does not certify the build environment. The macOS binaries lack Developer ID signing and notarization. Prefer a local source build on macOS. See the [Homebrew instructions](#homebrew) below.

## Name and compatibility

Jalonne 0.9.0 keeps the `j` command, session and index paths and checklist format. The installer accepts both new native archives and [0.2.0 downloads](https://github.com/Fallrod2/Jalonne/releases/tag/v0.2.0) with their original filenames. Older checksums are available for [0.8.1](releases/v0.8.1/SHA256SUMS), [0.8.0](releases/v0.8.0/SHA256SUMS), [0.7.0](releases/v0.7.0/SHA256SUMS), [0.6.0](releases/v0.6.0/SHA256SUMS), [0.5.0](releases/v0.5.0/SHA256SUMS), [0.4.0](releases/v0.4.0/SHA256SUMS), [0.3.0](releases/v0.3.0/SHA256SUMS) and [0.2.0](releases/v0.2.0/SHA256SUMS).

The Debian package is now `jalonne-cli`. Both packages provide `/usr/bin/j`. If you installed `jarvis-cli` from this project, remove it before installing the new package. Saved sessions stay in your home directory.

If you cloned the repository before the move, check `git remote -v` privately. Only update a remote that points to the upstream project. Leave your fork's origin alone. For an HTTPS clone of the upstream repository, use `git remote set-url origin https://github.com/Fallrod2/Jalonne.git`. For SSH, use `git remote set-url origin git@github.com:Fallrod2/Jalonne.git`.

## Install from source

Use a C17 compiler and GNU Make on Linux or macOS. The Makefile uses GNU syntax. Run `make --version` and check for “GNU Make”. If your platform installs GNU Make as `gmake`, check `gmake --version` and use `gmake` for the documented make commands. Tests require Python 3.9+. CI [runs the tests](ci.md#minimum-versions) with musl, Git 2.45 and Python 3.9 in one x86-64 container. That job does not test packaging, and ARM64 with musl is not covered. Verify the chosen commit with the maintainer, then run these commands from its checkout.

    make
    make test
    make install
    "$HOME/.local/bin/j" --version

If `j` is not found or another program answers, see [PATH](#put-j-on-your-path). Use an absolute, trusted `PREFIX` for installation and removal. `DESTDIR` stages the installation for packaging. Installation refuses any existing j. Removal requires the identical local binary and rejects symlinks. To update an installed copy, follow the upgrade steps below. A rebuild changes `./j`, so `make uninstall` can refuse the older copy.

Extract each source archive into a new folder. Files extracted over an older source folder keep the time of their release, so `make` can consider the older `./j` up to date. `make install` then stops before writing anything and says that `./j` does not match VERSION. Run `make clean`, then `make`, and install again. The check reads the version text in `./j` without running it, so a program built for another machine can still be staged with `DESTDIR`. It does not detect different sources with the same version.

To erase the path index run `j scan --clear` before uninstalling. Remove session state separately with `j forget --all` only if you intend to delete that history.

### Put j on your PATH

After an install without `DESTDIR`, `make install` and `scripts/install.py` add a note when the installed directory is not on PATH or when `j` resolves to another file. The install still succeeds. No shell startup file is changed. Aliases and shell functions are not visible to these scripts, so check them with `type j`.

For the current Bash or Zsh session, run this command.

```sh
export PATH="$HOME/.local/bin:$PATH"
```

For the current Fish session, run this one.

```fish
set -gx PATH "$HOME/.local/bin" $PATH
```

Then `command -v j` should print `~/.local/bin/j` as a full path. These commands put that directory first, ahead of any other `j`. With another prefix, use its `bin` directory. To keep the setting, add the line to your shell startup file yourself.

Shells remember where they previously found a command. If `j` already ran earlier in the same session, an install, an upgrade to another directory, or a removal can leave that shell running or reporting the previous copy — including in `command -v j` and `j --version` — or failing with `No such file or directory` after removal even when another `j` is on PATH. Open a new terminal, or run `hash -r` in Bash, Zsh or another POSIX shell to clear the cached path.

### Upgrade a source install

`make install` never replaces an existing `j`, and it keeps no record of what it installed. Check the old copy yourself and move it aside. In the verified 0.9.0 checkout, run `make` and `make test`. Then inspect the installed command, using the same prefix as before. Run it only if you recognize it as your Jalonne copy. These commands replace version 0.8.1. For an older one, write its number instead.

```sh
prefix="$HOME/.local"
old="$prefix/bin/j"
backup="$prefix/bin/j-0.8.1"
ls -l "$old"
"$old" --version
```

Continue in the same shell only if `$old` is the regular file you installed and it prints `Jalonne 0.8.1`. The next command stops without moving anything if the file is a link, reports another version or the backup name is taken.

```sh
test -f "$old" && test ! -L "$old" && test "$("$old" --version)" = "Jalonne 0.8.1" &&
    test ! -e "$backup" && test ! -L "$backup" && mv "$old" "$backup" &&
    make install PREFIX="$prefix" && "$old" --version
```

It should end with `Jalonne 0.9.0`. Saved sessions and the path index are not touched. If installation fails after the move, the old copy remains at `$backup`. To return to it after a successful upgrade, run this before rebuilding. It restores the backup only after `make uninstall` accepts the installed copy.

```sh
make uninstall PREFIX="$prefix" && mv "$backup" "$old"
```

Delete the backup yourself once you no longer need it.

## Verify and install a native build

Use a reviewed copy of scripts/install.py from the trusted source and an unrenamed local archive for your system. The expected SHA-256 digest is the line for that file in the reviewed manifest, [docs/releases/v0.9.0/SHA256SUMS](releases/v0.9.0/SHA256SUMS), of your trusted checkout. The manifest is added after the release is tagged, so use an up-to-date checkout of `main`. A checkout of the `v0.9.0` tag and the source archive do not contain it.

In Bash, Zsh or another POSIX shell, go to the root of that checkout. Set ARCHIVE to the path of your download, then run these commands.

```sh
ARCHIVE="$HOME/Downloads/jalonne-0.9.0-linux-x86_64.tar.gz"
DIGEST=$(awk -v name="${ARCHIVE##*/}" '$2 == name { print $1 }' docs/releases/v0.9.0/SHA256SUMS)
python3 scripts/install.py "$ARCHIVE" --sha256 "$DIGEST"
```

If the manifest has no line for the file name, DIGEST is empty and the installer refuses to continue. Never set DIGEST from `sha256sum` or `shasum` run on the download itself. Such a digest always matches and proves nothing about where the file came from.

On macOS, Safari can unpack `.tar.gz` downloads automatically and leave only a `.tar` file; download the `.tar.gz` again without automatic unpacking (or with `curl`). If Python reports `Darwin x86_64`, use a native arm64 Python on Apple Silicon or [build from source](#install-from-source) on an Intel Mac, because no native archive is published for Intel macOS.

The installer verifies the archive before processing it and only writes the executable. It uses `~/.local/bin/j` by default. Choose another trusted directory with `--prefix DIR`. A symbolic link above the `bin` directory, such as a system `/home` link to `/var/home` or `/tmp` on macOS, is followed under the same [rule as above saved state](decisions/002-session-storage.md#symlinks-above-the-state-directory): root or you own it, only root can change the directory holding it, its target exists and contains no `..`, and no more than 8 links are followed. The `bin` directory and `j` must not be links. A refusal names the link and, when possible, the physical `--prefix` to use if you trust where it leads. The installer keeps the checked `bin` directory open and writes only there. If the path leads elsewhere before `j` is put in place, it stops, leaves any existing `j` unchanged and says so. If that happens at the last moment, it reports that `j` went to the checked directory. Directories it created may remain. Check the existing executable before using `--replace` for an update or rollback. The installer does not run the downloaded program. A checksum distributed alongside an archive detects accidental corruption but cannot authenticate the publisher. Never execute an installer from an unverified download.

## Install the Debian package

The `.deb` files are for Debian family systems whose package manager can provide Git 2.45 or newer. `jalonne-cli` depends on the `git` package at that version, so a Git that you built yourself, for example under `$HOME/.local`, does not satisfy it. Run `apt-cache policy git` and check the `Candidate` version. The default packages of Ubuntu 22.04, Ubuntu 24.04 and Debian 12 are [too old](#git-on-ubuntu-lts-and-debian-stable). On those systems, use the [native archive](#verify-and-install-a-native-build) or a [source build](#install-from-source) with a newer Git.

Run `dpkg --print-architecture` and download the file for `amd64` or `arm64`. From the root of an up-to-date trusted checkout, set PACKAGE to its path. The first command compares the file with the [reviewed manifest](releases/v0.9.0/SHA256SUMS), and installation starts only if it prints `OK`.

```sh
PACKAGE="$HOME/Downloads/jalonne-cli_0.9.0_amd64.deb"
DIGEST=$(awk -v name="${PACKAGE##*/}" '$2 == name { print $1 }' docs/releases/v0.9.0/SHA256SUMS)
printf '%s  %s\n' "$DIGEST" "$PACKAGE" | sha256sum -c - && sudo apt-get install "$PACKAGE"
```

Then check the installed version. The first command should print `Jalonne 0.9.0`. If the second shows another path than `/usr/bin/j`, a different `j` comes first on your PATH.

```sh
/usr/bin/j --version
command -v j
```

To remove the package, run this command. Saved sessions and the path index stay in your home directory.

```sh
sudo apt-get remove jalonne-cli
```

## Minimum platform versions

These limits apply to the native downloads since 0.6.0. The v0.5.0 archives predate them and record no minimum. Source and Homebrew builds use the toolchain of the building host.

- macOS: 13.0 or newer on Apple Silicon. Testing and staging for Intel Macs are paused, so this release has no Intel archive and source builds there are not tested. `scripts/dist.py` pins `MACOSX_DEPLOYMENT_TARGET`, and staging checks it with `otool -l`. Tests run on macOS 15 only, so startup on macOS 13 and 14 has not been verified.
- Linux: glibc 2.34 or newer on x86_64 and arm64. CI and staging check the required symbol versions with `readelf -V` and fail above this ceiling. There is no musl archive. Build from source on older or musl systems.

A local `make dist` also targets macOS 13.0 but does not enforce the glibc ceiling. Check it with `python3 -B scripts/release.py floor linux PATH_TO_J`. The installer does not check these minimums, so run `j --version` after installing. Git 2.45 or newer is still required.

### Git on Ubuntu LTS and Debian stable

Check the Git on your PATH with `git --version`. The default Git packages
in [Ubuntu 22.04](https://packages.ubuntu.com/jammy/git) (2.34.x),
[Ubuntu 24.04](https://packages.ubuntu.com/noble/git) (2.43.x), and
[Debian 12](https://packages.debian.org/bookworm/git) (2.39.x) are below
the 2.45 minimum.

On an Ubuntu machine you administer, the Git project lists its
[Ubuntu package archive](https://git-scm.com/install/linux) as an option.
Check whether it provides Git 2.45 or newer for your release before using
it. On a shared lab machine, ask the administrator for a supported newer
Git. If local builds are permitted, you can also build a reviewed Git
release with a user prefix such as `$HOME/.local`.

Put the chosen install's `bin` directory ahead of the system directories
on PATH. Run `command -v git` and `git --version` again in the shell
where you will run `j`.

### Git older than 2.45 on macOS

Apple's command line tools can supply a Git below the 2.45 minimum. Run
`type -a git` to list every Git in PATH order, then check the version of each
with its full path followed by `--version`. If a newer one is listed after an
older one, put its directory first on PATH. Run `type -a git` and `j doctor`
again in the shell where you will use `j`.

## Build a candidate locally

1. Review the complete committed tree and history for secrets, ownership and redistribution rights. Verify VERSION, LICENSE, changelog, tests and the candidate commit. Build from a clean trusted Git checkout with native tools. The packager reads the repository containing `scripts/dist.py`, not a repository selected by the caller's directory or inherited Git repository, worktree, index or object-store variables. It also ignores Git replacement refs. Packaging deliberately ignores local and staged changes.
2. Run `make dist` for the default dist directory. The [staging job](ci.md#manual-staging-only) also builds the formula and, on Linux, the Debian package. For Debian and a Homebrew formula use `python3 scripts/dist.py --deb --formula --output candidate` instead. Use an empty, separate directory for each build. No tool here uploads, tags or publishes.
3. Run `python3 -B tests/distribution.py` from Git. It compares two builds, checks the source inventory, verifies the formula pin, extracts a Debian package when supported and exercises installation in temporary prefixes. Check the actual candidate with `(cd candidate && shasum -a 256 -c SHA256SUMS)`. On Linux, sha256sum can replace shasum -a 256.
4. Test the extracted executable on the actual target. Confirm CLI behavior, Git version and binary dependencies. Preserve the digest and toolchain details. The [manual staging run](ci.md#manual-staging-only) compares the three source archives and formulas and writes one checksum list covering every staged download. If the shared files differ, it fails. Find the cause before combining any artifacts. If you publish only some of the files, recompute the checksum list over that selection.
5. Publication needs owner authorization and follows the [release sequence](#release-sequence), which publishes the staged files. Never claim these local build results are published assets.

The native build uses the compiler named by `CC`, or `cc`, with `-O2` and the [hardening options](#binary-hardening). The packager ignores inherited compiler, linker and Make settings such as `CFLAGS`, `CPPFLAGS`, `LDFLAGS`, `MAKEFLAGS`, `CPATH`, `LIBRARY_PATH` and `LD_RUN_PATH`, and names the ones it dropped on standard error, except `MAKEFLAGS` and `MFLAGS`, which `make dist` sets itself. It prints the compiler, its first version line and the exact `CFLAGS` and `LDFLAGS` it passes, but stores no record in the artifacts, so keep the output with a candidate. `PATH`, the content of `CC` and the macOS SDK selection (`SDKROOT`, `DEVELOPER_DIR`) still choose the toolchain. Put an option that a custom or cross toolchain needs in `CC`, where it is printed.

The source tarball contains regular Git blobs from the committed HEAD of the packager's repository under a versioned prefix. The index, working tree and replacement refs do not supply archive content. Git lazy fetching is disabled: every HEAD blob must already exist in the local object database, or packaging fails instead of contacting a promisor remote. This selection does not authenticate the commit or repository. Trust the checked-out packager, Git executable, repository metadata and object database. Gzip compression is pinned to level 9 to keep Python defaults from changing the source digest. File ordering, times, permissions and ownership are normalized following [reproducible archive guidance](https://reproducible-builds.org/docs/archives/). The binary tarball contains j, LICENSE, VERSION and a short README that the packager writes, with links to the guides at the release tag. Repeatability is scoped to the same commit, host ABI and toolchain, including compression libraries. A build may differ across platforms.

### Binary hardening

The packager builds the native binary, which the Debian package also contains, with `-O2`, a strong stack protector and FORTIFY. On Linux it also requests PIE and full RELRO with immediate binding (`BIND_NOW`). macOS uses its default position independent linking and receives no ELF linker options. Each option is first tried with the selected `CC`. If one is unsupported, packaging fails and writes no candidate. Only for an old compiler, `python3 scripts/dist.py --allow-missing-hardening` omits the unsupported options and reports each one with a `hardening omitted` warning on standard error. Do not publish such a build without reviewing that list. The staging job never passes this option. The check proves that the options link, not that they take effect. `python3 -B tests/distribution.py` checks the Linux properties with `readelf` (binutils) on glibc. A musl toolchain may not provide FORTIFY.

These options apply to packaged binaries only. `make`, `make install` and the Homebrew source build keep their own `CFLAGS` and `LDFLAGS`. The packager sets both itself and ignores your `CFLAGS`, `CPPFLAGS` and `LDFLAGS`. The `Native build` line shows the values it used, without any omitted option.

## Release sequence

Follow these steps in order. They keep the method used to publish 0.5.0. Complete the roadmap checks [before each release](../ROADMAP.md#before-each-release) first. In this list, "owner" means someone signed in to GitHub with write access who is allowed to release. `X.Y.Z` is the new version and `SHA` is the full ID of the staged commit. The manifest `docs/releases/vX.Y.Z/SHA256SUMS` and the updated formula are not part of the tagged tree. The manifest records the digest of the source archive, which holds that whole tree, so it can only be written afterwards.

1. **Release docs (developer, owner merges).** Open a pull request with VERSION, the version text in the READMEs and guides, the dated changelog and the roadmap. Name the new `SHA256SUMS` in plain text. A link to the new manifest can only be added in the follow-up of step 9, because `make check-format` fails while the file is missing. Leave `Formula/jalonne.rb` on the previous release. The pull request checks are automated.
2. **Fix the commit (owner).** Set `SHA` to the merge commit. Check its VERSION and that its push run of Verify Jalonne passed. Merge nothing else before step 3, because a manual run takes the head of main.
3. **Staging on main (owner starts, then automated).** Run the [manual staging](ci.md#manual-staging-only) and check that the commit of the run is `SHA`. It tests, builds twice, checks the platform minimums and writes one manifest. Starting a second manual run cancels the first.
4. **Review the files (owner).** Within seven days, download `release-candidate-SHA` into an empty directory. Expect seven files and `SHA256SUMS`. Run `shasum -a 256 -c SHA256SUMS` there and test the files on their targets.
5. **Draft with the tag on the staged commit (owner).** Check that `git ls-remote --tags https://github.com/Fallrod2/Jalonne.git vX.Y.Z` prints nothing. An existing tag would be used instead of `SHA`. Write the release notes to `../notes.md`, with the [minimum platform versions](#minimum-platform-versions), then run this from the candidate directory. The draft holds exactly the reviewed files.

        gh release create vX.Y.Z -R Fallrod2/Jalonne --draft --target "$SHA" --title "Jalonne vX.Y.Z" --notes-file ../notes.md ./*

6. **Signed manifest commit (owner).** In the GitHub web interface, add `docs/releases/vX.Y.Z/SHA256SUMS` on a new branch, with the exact content of the candidate's `SHA256SUMS`. GitHub signs the commits it creates. A commit made locally and pushed can be unsigned, so do not use one. Set `COMMIT` to the full ID of the new commit. From the candidate directory, the first command must print `true` and the second must print nothing.

        gh api "repos/Fallrod2/Jalonne/commits/$COMMIT" --jq .commit.verification.verified
        gh api -H "Accept: application/vnd.github.raw+json" "repos/Fallrod2/Jalonne/contents/docs/releases/vX.Y.Z/SHA256SUMS?ref=$COMMIT" | diff - SHA256SUMS

    Put `COMMIT` in the draft notes. Do not rebase or squash this branch, which would replace the signed commit.
7. **Publication (owner).** Run `gh release edit vX.Y.Z -R Fallrod2/Jalonne --draft=false`. This creates the tag. The `git ls-remote` command of step 5 must now show `SHA`.
8. **Download check (owner).** From the candidate directory, this command must print nothing.

        gh api repos/Fallrod2/Jalonne/releases/tags/vX.Y.Z --jq '.assets[]|select(.name!="SHA256SUMS")|(.digest|ltrimstr("sha256:"))+"  "+.name' | LC_ALL=C sort -k2 | diff - SHA256SUMS

    Then download the published files without signing in into another empty directory and run `shasum -a 256 -c SHA256SUMS` on them.
9. **Formula follow-up (developer or owner).** On the branch of step 6, copy the staged `jalonne.rb` to `Formula/jalonne.rb` and link the new manifest from this guide. Open the pull request only now, because its checks download the published source.
10. **Merge (automated checks, owner merges).** Wait for [Verify Homebrew tap](ci.md#homebrew-release-checks) on the Apple Silicon runner and for the other checks. Merge with a merge commit, so `COMMIT` stays on main. The tap workflow then runs again against the public tap.
11. **Announce (owner).** Announce the release and close the fixed issues.

This method needs no maintainer signing key. The signature covers the manifest commit only. The tag is unsigned. If the staged commit, the tag and the manifest disagree, stop and stage again. A draft can be deleted before publication. After publication, release a new patch version instead of replacing a file.

## Platform checklist

- Debian and Ubuntu need a recent Git, build-essential and Python for tests. Building the optional native package needs dpkg-dev. To [install a published package](#install-the-debian-package), follow its section. Inspect with `dpkg-deb --info FILE` and extract into a temporary directory before considering system installation. It targets /usr/bin/j and uses [dpkg-shlibdeps](https://manpages.debian.org/trixie/dpkg-dev/dpkg-shlibdeps.1.en.html) for the libc constraint.
- Fedora and Arch Linux can use a native source build with GCC or Clang, Make and Git. WSL users should build inside their Linux distribution and keep private state on its native filesystem. Linux binaries depend on the build host ABI. See [minimum platform versions](#minimum-platform-versions). Prefer building locally on older distributions or musl.
- Build Linux candidates on x86_64 and arm64, and macOS candidates on Apple Silicon. Use native compiler tools on each target. Apple Silicon should use a native terminal, avoiding architecture translation. Verify Git 2.45+ separately. Unsigned local macOS artifacts need a distribution signing and notarization decision before public use.

## Homebrew

The [stable formula](../Formula/jalonne.rb) uses a source release and the digest from its reviewed manifest. It moves to a new release in a separate step after publication, so check the version it installs. Check for an existing `j` command with `type -a j` before installing. Review the [trust implications of taps](https://docs.brew.sh/Taps) and the formula before using Homebrew. Adding this tap lets Homebrew fetch updates from this project.

If you installed the former formula, check `brew list --formula --full-name` and `brew tap` first. Only if the old package is installed, remove it with `brew uninstall jarvis` after confirming its identity. Remove its old tap with `brew untap fallrod2/jarvis` if still registered. Then use the commands below. Both versions install `j`. Never force an overwrite when another package owns that command.

```sh
brew tap fallrod2/jalonne https://github.com/Fallrod2/Jalonne.git
brew install --build-from-source fallrod2/jalonne/jalonne
brew test fallrod2/jalonne/jalonne
j --version
```

If you already use this tap, run `brew update` and `brew upgrade fallrod2/jalonne/jalonne`. Verify with `j --version`.

To remove the package and then the tap, run `brew uninstall fallrod2/jalonne/jalonne` and `brew untap fallrod2/jalonne`. Saved sessions and the search index remain on disk.

For each release, generate the candidate from the final source, verify the published manifest, then update the stable formula in a follow-up PR, as in the [release sequence](#release-sequence). Check the [macOS jobs](ci.md#homebrew-release-checks) before announcing availability. This project maintains its own tap outside Homebrew core.
