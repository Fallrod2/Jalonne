"""Install a local Jalonne native archive after checking an independent SHA-256."""
import argparse
import errno
import gzip
import hashlib
import io
import os
from pathlib import Path
import platform
import re
import secrets
import shlex
import shutil
import stat
import sys
import tarfile

LIMIT = 16 * 1024 * 1024
LINK_LIMIT = 8
# Hold a folder without needing to read it, as src/store.c does.
HOLD = (getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY)) |
        os.O_DIRECTORY | os.O_NOFOLLOW)
# os.replace is not listed in os.supports_dir_fd. It uses the same call as rename.
RELATIVE = {os.link, os.mkdir, os.open, os.readlink, os.rename, os.stat, os.unlink}


def payload(archive, expected):
    raw_system, raw_machine = platform.system(), platform.machine()
    system = {"Darwin": "macos", "Linux": "linux"}.get(raw_system)
    arch = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "x86_64"}.get(raw_machine)
    expected_name = (f"jalonne-<version>-{system}-{arch}.tar.gz"
                     if system and arch else "jalonne-<version>-<os>-<arch>.tar.gz")
    reported = f"{raw_system} {raw_machine}"
    if system == "macos" and arch == "x86_64":
        raise ValueError(
            f"Python reports {reported}; no native archive exists for macOS x86_64 "
            "(expected jalonne-<version>-macos-arm64.tar.gz on Apple Silicon). "
            "Try a native arm64 Python on Apple Silicon, or build from source on an Intel Mac")
    match = re.fullmatch(r"(jalonne|jarvis)-([0-9]+\.[0-9]+\.[0-9]+)-" + f"{system}-{arch}" +
                         r"\.tar\.gz", archive.name)
    if not match or not system or not arch:
        if archive.name.endswith(".tar"):
            raise ValueError(
                f"expected {expected_name} for {reported}: the browser unpacked the .tar.gz "
                "archive into a .tar file; download it again without automatic unpacking")
        raise ValueError(
            f"use the unrenamed native archive {expected_name} for this platform ({reported})")
    if not re.fullmatch("[0-9a-fA-F]{64}", expected):
        raise ValueError("supply an independently trusted 64-character SHA-256 digest")
    if not archive.is_file():
        raise ValueError("a local regular archive is required")
    with archive.open("rb") as file:
        data = file.read(LIMIT + 1)
    if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != expected.lower():
        raise ValueError("archive too large or SHA-256 mismatch")
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("archive expands beyond size limit")
    prefix = f"{match[1]}-{match[2]}/"
    allowed = {prefix + item for item in ("j", "VERSION", "LICENSE", "README.md")}
    # No archive-controlled paths or permissions are ever used on disk.
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for member in tar:
            if member.name not in allowed or not member.isfile() or not 0 < member.size <= LIMIT:
                raise ValueError("unexpected archive member")
            allowed.remove(member.name)
        if allowed:
            raise ValueError("incomplete archive")
        if tar.extractfile(prefix + "VERSION").read().strip() != match[2].encode():
            raise ValueError("version mismatch")
        return tar.extractfile(prefix + "j").read()


def advise(target):
    """Say when a PATH search would not run the installed file. Change nothing."""
    def same(first, second):
        try:
            return os.path.samefile(first, second)
        except OSError:
            return False

    found = shutil.which("j")
    if found and same(found, target):
        return
    entries = os.environ.get("PATH", "").split(os.pathsep)
    if not any(entry and same(entry, target.parent) for entry in entries):
        print(f"Note: {target.parent} is not on your PATH.")
    if found:
        print(f"Note: j currently runs {found}, not the file just installed.")
    print("Shell aliases and functions are not checked. "
          'See "Put j on your PATH" in docs/distribution.md.')


def at(path, call, *args, **options):
    """Run a call relative to a held folder. Name the full path if it fails."""
    try:
        return call(*args, **options)
    except OSError as error:
        raise OSError(error.errno, error.strerror, str(path)) from None


def hold_folders(folder):
    """Create folder and return its physical path and an open descriptor. Each
    step starts from the folder already held, so a replaced parent cannot redirect
    it. A link above folder is followed under the same rule as above saved state
    (docs/decisions/002)."""
    current, rest = Path(folder.anchor), list(folder.parts[1:])
    links, configured, link = 0, len(folder.parts), None

    def refuse(message, path):
        """Suggest the physical prefix. Another account may have chosen the
        target, so never print control characters from it."""
        physical = os.path.realpath(folder.parent)
        if physical != str(folder.parent) and os.path.isdir(path) and physical.isprintable():
            message += f". If you trust where it leads, pass --prefix {shlex.quote(physical)}"
        raise ValueError(message)

    held = os.open(current, HOLD)
    try:
        while rest:
            name = rest.pop(0)
            # True while name comes from a link target, not from the prefix.
            target = len(rest) >= configured
            path = current / name
            if name == "..":  # only a target can still contain it
                refuse(f"the symbolic link {link} has a target containing '..'", link)
            try:
                info = at(path, os.stat, name, dir_fd=held, follow_symlinks=False)
            except FileNotFoundError:
                if target:
                    raise ValueError(
                        f"the symbolic link {link} leads to a missing directory") from None
                try:
                    at(path, os.mkdir, name, 0o755, dir_fd=held)
                except FileExistsError:
                    pass
                info = at(path, os.stat, name, dir_fd=held, follow_symlinks=False)
            if not stat.S_ISLNK(info.st_mode):
                if not stat.S_ISDIR(info.st_mode):
                    raise ValueError(f"{path} is not a directory")
                try:
                    following = at(path, os.open, name, HOLD, dir_fd=held)
                except OSError as error:
                    if error.errno not in (errno.ELOOP, errno.ENOENT, errno.ENOTDIR):
                        raise
                    raise ValueError(f"{path} changed during the check. "
                                     "Nothing was installed") from None
                os.close(held)
                current, held = path, following
                continue
            if not rest:
                raise ValueError(f"refusing the symbolic link {path}. "
                                 "Pass a --prefix whose bin directory is not a link")
            holder = os.fstat(held)
            if (links == LINK_LIMIT or info.st_uid not in (0, os.geteuid()) or
                    holder.st_uid != 0 or holder.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
                refuse(f"refusing the symbolic link {path}", path)
            links, link = links + 1, path
            if not target:
                configured = len(rest)
            destination = Path(at(path, os.readlink, name, dir_fd=held))
            if destination.is_absolute():
                current = Path(destination.anchor)
                destination = destination.relative_to(current)
                following = os.open(current, HOLD)
                os.close(held)
                held = following
            rest[:0] = destination.parts
        return current, held
    except BaseException:
        os.close(held)
        raise


def write(binary, folder, held, shown, replace):
    """Install j in the held folder. Use folder and shown only for messages and to
    see whether the requested path still leads to the held folder."""
    def moved():
        try:
            return not os.path.samestat(os.stat(shown.parent), os.fstat(held))
        except OSError:
            return True

    try:
        info = at(folder / "j", os.stat, "j", dir_fd=held, follow_symlinks=False)
    except FileNotFoundError:
        info = None
    if info and stat.S_ISLNK(info.st_mode):
        raise ValueError("refusing to replace a symlink")
    if info:
        if not replace:
            raise ValueError("j already exists. Verify ownership and pass --replace to update")
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise ValueError("refusing to replace an unowned or special file")
    name = f".jalonne-{secrets.token_hex(8)}"
    file = at(folder / name, os.open, name,
              os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=held)
    pending = True
    try:
        with open(file, "wb") as stream:
            stream.write(binary)
            stream.flush()
            os.fchmod(stream.fileno(), 0o755)
            os.fsync(stream.fileno())
        if moved():
            raise ValueError(f"{shown.parent} changed since it was checked. Nothing was installed")
        if replace:
            at(shown, os.replace, name, "j", src_dir_fd=held, dst_dir_fd=held)
            pending = False
        else:
            at(shown, os.link, name, "j", src_dir_fd=held, dst_dir_fd=held,
               follow_symlinks=False)
    finally:
        if pending:
            at(folder / name, os.unlink, name, dir_fd=held)
    if moved():
        raise ValueError(f"{shown.parent} changed during the installation. "
                         "j was written to the folder that was checked, not to its replacement")


def install(binary, prefix, replace):
    folder = prefix.expanduser().absolute() / "bin"
    if ".." in folder.parts:
        raise ValueError("use a prefix without parent traversal")
    if not RELATIVE <= os.supports_dir_fd:
        raise ValueError("this Python cannot write relative to an open folder. "
                         "Use another Python 3.9 or newer")
    # Write in the folder that was checked. Report the path the user asked for.
    shown = folder / "j"
    folder, held = hold_folders(folder)
    try:
        write(binary, folder, held, shown, replace)
    finally:
        os.close(held)
    print(f"Installed {shown}. Run it with --version to check the installation.")
    advise(shown)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True, help="trusted digest for this exact archive")
    parser.add_argument("--prefix", type=Path, default=Path("~/.local"))
    parser.add_argument("--replace", action="store_true", help="replace an existing user-owned j")
    args = parser.parse_args()
    install(payload(args.archive, args.sha256), args.prefix, args.replace)


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, ValueError, tarfile.TarError) as error:
        sys.exit(f"install: {error}")
