"""Check staged Jalonne candidates. Never publish or tag."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

from dist import MACOS_MINIMUM, PROJECT

ROOT = Path(__file__).resolve().parents[1]
# Highest glibc symbol version a staged Linux executable may require.
GLIBC_MAXIMUM = "2.34"
PLATFORMS = ("linux-arm64", "linux-x86_64", "macos-arm64", "macos-x86_64")
# Runners that also stage a Debian package, with its architecture name.
DEBIAN = {"linux-arm64": "arm64", "linux-x86_64": "amd64"}
FORMULA = "jalonne.rb"


def inspect(*command):
    return sp.check_output(command, env={**os.environ, "LC_ALL": "C"}, text=True, timeout=60)


def floor(system, binary):
    """Fail unless the executable proves it meets the documented minimum."""
    if system == "macos":
        found = set()
        command = None
        for line in inspect("otool", "-l", str(binary)).splitlines():
            fields = line.split()
            if len(fields) != 2:
                continue
            if fields[0] == "cmd":
                command = fields[1]
            elif ((command, fields[0]) == ("LC_BUILD_VERSION", "minos") or
                  (command, fields[0]) == ("LC_VERSION_MIN_MACOSX", "version")):
                found.add(fields[1])
        if found != {MACOS_MINIMUM}:
            raise ValueError(f"expected macOS minimum {MACOS_MINIMUM}, found {sorted(found)}")
        print(f"macOS minimum {MACOS_MINIMUM}")
        return
    names = re.findall(r"Name: (GLIBC_\S+)", inspect("readelf", "-V", "-W", str(binary)))
    if not names:
        raise ValueError("no glibc version requirements found")
    versions = []
    for name in names:
        # Unnumbered requirements such as GLIBC_ABI_DT_RELR have an unknown floor.
        if not re.fullmatch(r"GLIBC_[0-9]+(\.[0-9]+)+", name):
            raise ValueError(f"unrecognized glibc requirement {name}")
        versions.append(tuple(map(int, name[6:].split("."))))
    highest = ".".join(map(str, max(versions)))
    if max(versions) > tuple(map(int, GLIBC_MAXIMUM.split("."))):
        raise ValueError(f"requires glibc {highest}, above the {GLIBC_MAXIMUM} ceiling")
    print(f"glibc requirement {highest}, ceiling {GLIBC_MAXIMUM}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def staged(version, platform):
    """Return the files one staging runner must provide, besides SHA256SUMS."""
    names = {f"jalonne-{version}-source.tar.gz", f"jalonne-{version}-{platform}.tar.gz", FORMULA}
    if platform in DEBIAN:
        names.add(f"jalonne-cli_{version}_{DEBIAN[platform]}.deb")
    return names


def manifest(candidates, output):
    """Merge one directory per staging runner into a single checked file set."""
    version = (ROOT / "VERSION").read_text().strip()
    source = f"jalonne-{version}-source.tar.gz"
    selected, seen = {}, set()
    folders = sorted(candidates.iterdir())
    if len(folders) != len(PLATFORMS):
        raise ValueError(f"expected {len(PLATFORMS)} candidate directories, found {len(folders)}")
    for folder in folders:
        names = {path.name for path in folder.iterdir()}
        found = [name for name in PLATFORMS if f"jalonne-{version}-{name}.tar.gz" in names]
        if len(found) != 1 or names != staged(version, found[0]) | {"SHA256SUMS"}:
            raise ValueError(f"unexpected files for version {version} in {folder.name}")
        if found[0] in seen:
            raise ValueError(f"duplicate platform {found[0]}")
        seen.add(found[0])
        files = staged(version, found[0])
        sums = (folder / "SHA256SUMS").read_text().splitlines()
        if sorted(sums) != sorted(f"{digest(folder / name)}  {name}" for name in files):
            raise ValueError(f"SHA256SUMS does not match the files in {folder.name}")
        for name in sorted(files):
            # Only the source archive and the formula come from several runners.
            if name in selected and digest(selected[name]) != digest(folder / name):
                for item in folders:
                    if (item / name).is_file():
                        print(f"{digest(item / name)}  {item.name}/{name}", file=sys.stderr)
                raise ValueError(f"{name} differs between runners")
            selected.setdefault(name, folder / name)
    formula = selected[FORMULA].read_text().splitlines()
    if (f'  url "{PROJECT}/releases/download/v{version}/{source}"' not in formula or
            f'  sha256 "{digest(selected[source])}"' not in formula):
        raise ValueError("formula does not pin the selected source archive")
    output.mkdir()
    for name, path in selected.items():
        shutil.copyfile(path, output / name)
    sums = "".join(f"{digest(output / name)}  {name}\n" for name in sorted(selected))
    (output / "SHA256SUMS").write_text(sums)
    print(sums, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("floor", help="check the minimum platform of an executable")
    check.add_argument("system", choices=("linux", "macos"))
    check.add_argument("binary", type=Path)
    merge = commands.add_parser("manifest", help="compare candidates and write one manifest")
    merge.add_argument("candidates", type=Path)
    merge.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "floor":
        floor(args.system, args.binary)
    else:
        manifest(args.candidates, args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sp.SubprocessError) as error:
        sys.exit(f"release: {error}")
