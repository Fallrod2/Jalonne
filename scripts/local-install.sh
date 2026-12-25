#!/bin/sh
# Use a trusted prefix under the caller's control.
set -eu

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

case "$PREFIX" in /*) ;; *) fail "Use an absolute PREFIX" ;; esac
case "$DESTDIR" in ""|/*) ;; *) fail "Use an absolute DESTDIR" ;; esac
dir="$DESTDIR$PREFIX/bin"
target="$dir/j"

# File times can make an older ./j look up to date to make. Compare the version text
# in the program instead of running it, as it may be built for another machine. Some
# grep versions stop at a NUL byte, so turn those into line ends first.
check_version() {
    if ! LC_ALL=C tr '\000' '\n' <./j | LC_ALL=C grep -F "Jalonne $1   /" >/dev/null; then
        fail "./j does not match VERSION ($1). Nothing was installed. Run make clean, then make, and install again."
    fi
}

# Advice only, after a successful install. Never edit a shell startup file.
# POSIX.1-2024 defines -ef, and dash and bash both support it.
# shellcheck disable=SC3013
advise() {
    found=$(command -v j) || found=
    if [ -n "$found" ] && [ "$found" -ef "$target" ]; then return 0; fi
    listed=
    set -f
    IFS=:
    for entry in ${PATH-}; do
        if [ "$entry" -ef "$dir" ]; then listed=yes; fi
    done
    if [ -z "$listed" ]; then printf 'Note: %s is not on your PATH.\n' "$dir"; fi
    if [ -n "$found" ]; then
        printf 'Note: j currently runs %s, not the file just installed.\n' "$found"
    fi
    printf '%s %s\n' 'Shell aliases and functions are not checked.' \
        'See "Put j on your PATH" in docs/distribution.md.'
}

case "$1" in
    install)
        # make passes its own VERSION, which can be set on the command line.
        if [ "$#" -gt 1 ]; then version=$2; else read -r version <VERSION; fi
        check_version "$version"
        mkdir -p "$dir"
        if [ -e "$target" ] || [ -L "$target" ]; then
            fail "Refusing to overwrite $target. Check the existing command first. To upgrade, see docs/distribution.md."
        fi
        temporary=$(mktemp "$dir/.jarvis.XXXXXXXX")
        trap 'unlink "$temporary"' EXIT
        trap 'exit 1' HUP INT TERM
        cp ./j "$temporary"
        chmod 755 "$temporary"
        ln "$temporary" "$target"
        printf 'Installed %s\n' "$target"
        if [ -z "$DESTDIR" ]; then advise; fi
        ;;
    uninstall)
        if [ -L "$target" ] || [ ! -f "$target" ] || ! cmp -s ./j "$target"; then
            fail "Refusing removal. Use the same build and check $target. To upgrade, see docs/distribution.md."
        fi
        unlink "$target"
        printf 'Removed %s\n' "$target"
        ;;
    *) fail "Use make install or make uninstall" ;;
esac
