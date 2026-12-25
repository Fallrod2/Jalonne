"""Build local Jalonne artifacts from committed files. Never publish or tag."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOP = {"Makefile", "VERSION", "LICENSE", "AGENTS.md", ".gitignore", ".editorconfig",
       ".clang-format", ".gitattributes"}
TREES = {"src", "tests", "docs", "scripts", "packaging", "examples", "completions", "Formula", ".github"}
PROJECT = "https://github.com/Fallrod2/Jalonne"
# Oldest macOS that native archives declare support for.
MACOS_MINIMUM = "13.0"
GIT_CONTEXT = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_INDEX_FILE", "GIT_NAMESPACE",
    "GIT_REPLACE_REF_BASE", "GIT_GRAFT_FILE", "GIT_SHALLOW_FILE",
    "GIT_IMPLICIT_WORK_TREE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS",
    "GIT_PREFIX", "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM",
}
# Inherited settings that change the native binary without appearing in the command.
BUILD_CONTEXT = (
    "CFLAGS", "CPPFLAGS", "LDFLAGS", "MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEFILES",
    "CPATH", "C_INCLUDE_PATH", "LIBRARY_PATH", "COMPILER_PATH", "GCC_EXEC_PREFIX",
    "DEPENDENCIES_OUTPUT", "SUNPRO_DEPENDENCIES", "LD_RUN_PATH", "CCC_OVERRIDE_OPTIONS",
    "MACOSX_DEPLOYMENT_TARGET",
)


# README.md of a native archive. The repository page needs files that are not there.
NATIVE_README = """# Jalonne @VERSION@

This archive holds the `j` program for one platform, with its VERSION and LICENSE files.
The source code, tests, demos and guides are not in it.

## Install

Follow the [installation guide](@DOCS@/distribution.md#verify-and-install-a-native-build)
to check the downloaded archive and install `j`. Jalonne needs Git 2.45 or newer.

## Use

- [Quickstart](@DOCS@/quickstart.md)
- [Command reference](@DOCS@/commands.md)
- [Privacy and saved state](@DOCS@/privacy.md)

## Build and demos

`make`, the tests and the demos need the source archive `jalonne-@VERSION@-source.tar.gz`
from the [release page](@PROJECT@/releases/tag/v@VERSION@).
"""


def native_readme(version):
    docs = f"{PROJECT}/blob/v{version}/docs"
    return (NATIVE_README.replace("@VERSION@", version).replace("@PROJECT@", PROJECT)
            .replace("@DOCS@", docs))


def run(*args, cwd=ROOT, timeout=60):
    return sp.check_output(args, cwd=cwd, timeout=timeout, text=True).strip()


def git(*args, timeout=60, binary=False, stdout=None):
    environment = os.environ.copy()
    for name in list(environment):
        if (name in GIT_CONTEXT or name == "GIT_CONFIG_COUNT" or
                name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))):
            environment.pop(name)
    command = ["git", "--no-replace-objects", "--no-lazy-fetch",
               "-C", str(ROOT), *args]
    if stdout is not None:
        sp.run(command, cwd=ROOT, env=environment, check=True, stdout=stdout,
               timeout=timeout)
        return None
    result = sp.check_output(command, cwd=ROOT, env=environment, timeout=timeout,
                             text=not binary)
    return result if binary else result.strip()


def snapshot(root):
    """Select regular blobs explicitly. Ignore the index, checkout and local files."""
    commit = git("rev-parse", "--verify", "HEAD^{commit}")
    epoch = int(git("show", "-s", "--format=%ct", commit))
    records = git("ls-tree", "-r", "-z", commit, timeout=30, binary=True)
    for record in records.rstrip(b"\0").split(b"\0"):
        meta, raw = record.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        path = Path(raw.decode())
        if path.is_absolute() or ".." in path.parts or path.as_posix() != raw.decode():
            raise ValueError("unsafe tracked path")
        if path.parts[0] not in TREES and not (len(path.parts) == 1 and
                                             (path.name in TOP or path.suffix == ".md")):
            raise ValueError(f"review unexpected top-level entry before packaging: {path}")
        if (kind != "blob" or mode not in ("100644", "100755") or
                set(path.parts) & {"private", ".private", "__pycache__", ".git", "sessions.v1",
                                   "projects.v1", ".lock", "j", "j-mock"} or
                path.name.startswith(".env") or path.suffix in
                {".o", ".lock", ".gcov", ".pyc", ".gcda", ".gcno", ".key", ".pem", ".deb", ".dylib", ".so"}):
            raise ValueError(f"review unsafe release entry: {path}")
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as file:
            git("cat-file", "blob", oid, timeout=30, stdout=file)
        target.chmod(int(mode[-3:], 8))
    version = (root / "VERSION").read_text().strip()
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", version):
        raise ValueError("expected a committed MAJOR.MINOR.PATCH version")
    print(f"Packaging commit {commit} ({version}). Local changes are excluded.")
    return version, epoch


def archive(destination, source, prefix, paths, epoch):
    with destination.open("xb") as output:
        # Different Python releases default to different compression levels.
        with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0,
                           compresslevel=9) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as tar:
                for path in sorted(paths):
                    item = source / path
                    info = tarfile.TarInfo(f"{prefix}/{path.as_posix()}")
                    info.mtime = epoch
                    info.mode = 0o755 if item.stat().st_mode & 0o111 else 0o644
                    info.size = item.stat().st_size
                    with item.open("rb") as file:
                        tar.addfile(info, file)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def deb(root, stage, version, epoch):
    arch = run("dpkg", "--print-architecture")
    package = root / "debian/jalonne-cli"
    binary = package / "usr/bin"
    docs = package / "usr/share/doc/jalonne-cli"
    control = package / "DEBIAN"
    for folder in (binary, docs, control):
        folder.mkdir(parents=True)
    shutil.copyfile(root / "j", binary / "j")
    shutil.copyfile(root / "LICENSE", docs / "copyright")
    deps = run("dpkg-shlibdeps", "-O", "debian/jalonne-cli/usr/bin/j", cwd=root)
    libs = deps.removeprefix("shlibs:Depends=")
    if libs == deps or not libs.startswith("libc6 "):
        raise ValueError("could not determine native libc dependency")
    (control / "control").write_text(f"""Package: jalonne-cli
Version: {version}
Architecture: {arch}
Section: devel
Priority: optional
Maintainer: Jalonne maintainers <145602422+Fallrod2@users.noreply.github.com>
Homepage: {PROJECT}
Depends: git (>= 1:2.45), {libs}
Conflicts: jarvis-cli
Description: offline Git workspace and submission checks
 Inspect local changes, verify advertised revisions and resume projects.
""")
    for path in [package, *package.rglob("*")]:
        path.chmod(0o755 if path.is_dir() or path == binary / "j" else 0o644)
        os.utime(path, (epoch, epoch))
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", package,
        stage / f"jalonne-cli_{version}_{arch}.deb")


def hardening(system, allow_missing):
    """Return the CFLAGS and LDFLAGS for a packaged binary. Each option must link here."""
    # Level 3 is what some distribution compilers already default to. Older
    # glibc treats it as 2. Apple's SDK stops at 2.
    level = 3 if system == "linux" else 2
    compile_flags = [["-fstack-protector-strong"],
                     ["-U_FORTIFY_SOURCE", f"-D_FORTIFY_SOURCE={level}"]]
    link_flags = []
    if system == "linux":
        compile_flags.append(["-fPIE"])
        link_flags = [["-pie"], ["-Wl,-z,relro"], ["-Wl,-z,now"]]
    compiler = shlex.split(os.environ.get("CC", "cc"))
    with tempfile.TemporaryDirectory(prefix="jalonne-probe-") as directory:
        probe = Path(directory) / "probe.c"
        probe.write_text("#include <stdio.h>\nint main(void) { return puts(\"\") < 0; }\n")

        def links(flags):
            return sp.run([*compiler, "-O2", "-Werror", *flags, str(probe),
                           "-o", str(probe.with_suffix(""))],
                          cwd=directory, capture_output=True, timeout=60)

        baseline = links([])
        if baseline.returncode:
            raise ValueError("compiler cannot build a test program: " +
                             baseline.stderr.decode(errors="replace").strip())
        selected, together, missing = [], [], []
        for groups in (compile_flags, link_flags):
            accepted = []
            for group in groups:
                # Keep earlier options: -pie needs -fPIE where PIE is not the default.
                if links([*together, *group]).returncode:
                    missing.append(" ".join(group))
                else:
                    accepted.extend(group)
                    together.extend(group)
            selected.append(accepted)
    if missing and not allow_missing:
        raise ValueError(f"compiler does not support hardening: {', '.join(missing)}. "
                         "Use --allow-missing-hardening to package without it")
    for option in missing:
        print(f"dist: warning: hardening omitted, unsupported: {option}", file=sys.stderr)
    return selected


def controlled_compiler():
    """Drop inherited build settings. Keep the caller's compiler and name it."""
    ignored = [name for name in BUILD_CONTEXT if os.environ.pop(name, "")]
    ignored = [name for name in ignored if name not in ("MAKEFLAGS", "MFLAGS")]
    if ignored:
        print(f"dist: ignoring inherited {', '.join(ignored)}", file=sys.stderr)
    compiler = os.environ.get("CC") or "cc"
    os.environ["CC"] = compiler
    probe = sp.run([*shlex.split(compiler), "--version"], capture_output=True, text=True,
                   timeout=60)
    lines = probe.stdout.splitlines()
    version = lines[0] if probe.returncode == 0 and lines else "version UNKNOWN"
    return f"CC={compiler} ({version})"


def build(root, stage, args):
    version, epoch = snapshot(root)
    os.environ.update(SOURCE_DATE_EPOCH=str(epoch), LC_ALL="C", TZ="UTC")
    compiler = controlled_compiler()
    prefix = f"jalonne-{version}"
    source = stage / f"{prefix}-source.tar.gz"
    archive(source, root, prefix,
            [p.relative_to(root) for p in root.rglob("*") if p.is_file()], epoch)
    if args.formula:
        template = (root / "packaging/jalonne.rb.in").read_text()
        formula = template.replace("@VERSION@", version).replace("@SHA256@", digest(source))
        (stage / "jalonne.rb").write_text(formula)
    system = {"Darwin": "macos", "Linux": "linux"}.get(platform.system())
    arch = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "x86_64"}.get(platform.machine())
    if not system or not arch:
        raise ValueError("native binary packaging needs Linux or macOS on x86_64 or arm64")
    os.environ["MACOSX_DEPLOYMENT_TARGET"] = MACOS_MINIMUM
    cflags, ldflags = hardening(system, args.allow_missing_hardening)
    flags = [f"CFLAGS={' '.join(['-O2', *cflags])}", f"LDFLAGS={' '.join(ldflags)}"]
    print(f"Native build: {compiler}, {', '.join(flags)}", flush=True)
    run("make", "-j1", *flags, "j", cwd=root, timeout=180)
    if version not in run("./j", "--version", cwd=root).split():
        raise ValueError("executable version mismatch")
    # The source archive above keeps the repository README.
    (root / "README.md").write_text(native_readme(version), encoding="utf-8")
    archive(stage / f"{prefix}-{system}-{arch}.tar.gz", root, prefix,
            [Path(name) for name in ("j", "VERSION", "LICENSE", "README.md")], epoch)
    if args.deb:
        if system != "linux":
            raise ValueError("--deb requires a Debian-family build host")
        (root / "debian").mkdir()
        (root / "debian/control").write_text("Source: jalonne-cli\n")
        deb(root, stage, version, epoch)
    sums = "".join(f"{digest(p)}  {p.name}\n" for p in sorted(stage.iterdir()))
    (stage / "SHA256SUMS").write_text(sums)


def main():
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--formula", action="store_true", help="generate a Homebrew formula")
    parser.add_argument("--deb", action="store_true", help="build a native Debian package")
    parser.add_argument("--allow-missing-hardening", action="store_true",
                        help="for old compilers: warn and omit unsupported hardening options")
    args = parser.parse_args()
    output = args.output.absolute()
    if output.is_symlink() or (output.exists() and any(output.iterdir())):
        raise ValueError("select an empty output directory with --output")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jalonne-src-") as source, \
            tempfile.TemporaryDirectory(dir=output.parent, prefix=".jalonne-dist-") as work:
        stage = Path(work) / "artifacts"
        stage.mkdir()
        build(Path(source), stage, args)
        stage.rename(output)
    print(f"Wrote {output}/SHA256SUMS")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sp.SubprocessError) as error:
        sys.exit(f"dist: {error}")
