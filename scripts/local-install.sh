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
case "$1" in
    install)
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
