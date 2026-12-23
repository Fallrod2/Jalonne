"""Rebuild two copies, check the artifacts, then install into disposable prefixes."""
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def run(*args, fail=False, cwd=ROOT, extra_env=None):
    proc = sp.run(args, cwd=cwd, env={**env, **(extra_env or {})},
                  timeout=180, capture_output=True)
    if bool(proc.returncode) != fail:
        raise AssertionError((args, proc.returncode, proc.stderr.decode(errors="replace")))
    return proc.stdout


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_hardened(binary):
    def readelf(option):
        return run("readelf", option, "-W", binary).decode()

    assert re.search(r"Type:\s+DYN", readelf("-h")), "not position independent"
    segments = readelf("-l")
    assert "GNU_RELRO" in segments, "no RELRO"
    assert re.search(r"GNU_STACK.*\sRW\s", segments), "executable stack"
    dynamic = readelf("-d")
    assert re.search(r"\(FLAGS_1\).*\bPIE\b", dynamic), "not a PIE executable"
    assert re.search(r"\(BIND_NOW\)|\(FLAGS(_1)?\).*\b(BIND_)?NOW\b", dynamic), "lazy binding"
    symbols = readelf("-s")
    assert "__stack_chk_fail" in symbols, "no stack protector"
    assert re.search(r"__\w+_chk@", symbols), "no FORTIFY"


with tempfile.TemporaryDirectory(prefix="jalonne-packaging-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C")
    # Keep the caller's compiler and temporary directory. Without TMPDIR,
    # dpkg-deb writes to /tmp even where only another directory is writable.
    for name in ("CC", "TMPDIR"):
        if os.getenv(name):
            env[name] = os.environ[name]

    # Package one complete disposable clone while hostile repository context
    # points Git elsewhere. Replacements and local checkout state must not
    # influence the reviewed HEAD snapshot.
    real_status = run("git", "--no-optional-locks", "status", "--porcelain=v1", "-z",
                      "--untracked-files=all")
    real_refs = run("git", "for-each-ref", "--format=%(refname)%00%(objectname)")

    def checkout_files():
        result = {}
        for path in ROOT.rglob("*"):
            name = path.relative_to(ROOT)
            if name.parts[0] == ".git" or not (path.is_symlink() or path.is_file()):
                continue
            result[name.as_posix()] = (path.lstat().st_mode,
                                      os.readlink(path) if path.is_symlink() else path.read_bytes())
        return result

    real_files = checkout_files()
    clone, foreign = tmp / "hostile clone", tmp / "foreign checkout"
    run("git", "clone", "--no-local", ROOT, clone)
    # Exercise the implementation under test before its eventual commit while
    # retaining the clone's committed tree as the packaging source of truth.
    shutil.copyfile(ROOT / "scripts/dist.py", clone / "scripts/dist.py")
    expected_commit = run("git", "--no-replace-objects", "-C", clone,
                          "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    expected_version = run("git", "--no-replace-objects", "-C", clone,
                           "show", "HEAD:VERSION").decode().strip()
    expected_readme = run("git", "--no-replace-objects", "-C", clone,
                          "show", "HEAD:README.md")
    expected_paths = run("git", "--no-replace-objects", "-C", clone,
                         "ls-tree", "-r", "--name-only", "-z", "HEAD").decode().split("\0")[:-1]
    replace_marker = ("PRIVATE_REPLACED_" + "README_MARKER").encode()
    replacement = sp.run(["git", "-C", clone, "hash-object", "-w", "--stdin"],
                         cwd=clone, env=env, input=replace_marker + b"\n",
                         capture_output=True, check=True, timeout=30).stdout.strip().decode()
    original = run("git", "--no-replace-objects", "-C", clone,
                   "rev-parse", "HEAD:README.md").decode().strip()
    run("git", "-C", clone, "replace", original, replacement)
    assert replace_marker in run("git", "-C", clone, "show", "HEAD:README.md")

    run("git", "clone", "--no-local", clone, foreign)
    foreign_marker = ("PRIVATE_FOREIGN_" + "README_MARKER").encode()
    (foreign / "README.md").write_bytes(foreign_marker + b"\n")
    run("git", "-C", foreign, "add", "README.md")
    run("git", "-C", foreign, "-c", "user.name=Fixture", "-c",
        "user.email=test@example.invalid", "commit", "-m", "foreign")
    foreign_head = run("git", "-C", foreign, "rev-parse", "HEAD").decode().strip()
    assert foreign_head != expected_commit

    hostile_output = tmp / "hostile output"
    override_keys = ("GIT_DIR", "GIT_WORK_TREE", "GIT_OBJECT_DIRECTORY",
                     "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_REPLACE_REF_BASE")
    inherited = {key: os.environ.get(key) for key in override_keys}
    announced = run(sys.executable, "-B", "scripts/dist.py", "--output", hostile_output,
                    cwd=clone, extra_env={"GIT_DIR": str(foreign / ".git"),
                                         "GIT_WORK_TREE": str(foreign)})
    assert f"Packaging commit {expected_commit} ({expected_version}).".encode() in announced
    assert foreign_head.encode() not in announced
    hostile_prefix = f"jalonne-{expected_version}"
    hostile_source = hostile_output / f"{hostile_prefix}-source.tar.gz"
    with tarfile.open(hostile_source) as tar:
        members = [member for member in tar if member.isfile()]
        assert {member.name for member in members} == {
            f"{hostile_prefix}/{name}" for name in expected_paths}
        readme = tar.extractfile(f"{hostile_prefix}/README.md").read()
        assert readme == expected_readme
        for member in members:
            data = tar.extractfile(member).read()
            assert replace_marker not in data and foreign_marker not in data
    assert replace_marker not in announced and foreign_marker not in announced
    assert {key: os.environ.get(key) for key in override_keys} == inherited
    assert run("git", "--no-replace-objects", "-C", clone, "rev-parse", "HEAD").decode().strip() == expected_commit
    assert run("git", "--no-optional-locks", "status", "--porcelain=v1", "-z",
               "--untracked-files=all") == real_status
    assert run("git", "for-each-ref", "--format=%(refname)%00%(objectname)") == real_refs
    assert checkout_files() == real_files
    print("ok distribution ignores replacement refs and inherited repository overrides")

    dist = [sys.executable, "-B", "scripts/dist.py", "--formula"]
    deb = all(shutil.which(x) for x in ("dpkg", "dpkg-deb", "dpkg-shlibdeps"))
    if deb:
        dist.append("--deb")
    first = tmp / "output with spaces"
    second = tmp / "second"
    run(*dist, "--output", first)
    run(*dist, "--output", second)
    run(*dist, "--output", first, fail=True)
    sums = (first / "SHA256SUMS").read_text().splitlines()
    for folder in (first, second):
        assert (folder / "SHA256SUMS").read_text().splitlines() == sums
        assert {file.name for file in folder.iterdir()} == {
            line.split("  ")[1] for line in sums} | {"SHA256SUMS"}
        for line in sums:
            sha, name = line.split("  ")
            assert digest(folder / name) == sha
            if name.endswith(".tar.gz"):
                # gzip header through XFL. No filename, zero time and maximum
                # compression even when the host defaults to a faster level.
                with (folder / name).open("rb") as stream:
                    assert stream.read(9) == bytes.fromhex("1f 8b 08 00 00 00 00 00 02"), name
    version = run("git", "show", "HEAD:VERSION").decode().strip()
    prefix = f"jalonne-{version}"
    source = first / f"{prefix}-source.tar.gz"
    native, = (p for p in first.glob("*.tar.gz") if p != source)
    formula = (first / "jalonne.rb").read_text().splitlines()
    project = "https://github.com/Fallrod2/Jalonne"
    assert "class Jalonne < Formula" in formula
    assert f'  homepage "{project}"' in formula
    assert f'  url "{project}/releases/download/v{version}/{source.name}"' in formula
    assert f'  sha256 "{digest(source)}"' in formula
    with tarfile.open(source) as tar:
        committed = run("git", "ls-tree", "-r", "--name-only", "-z", "HEAD").decode()
        assert {member.name for member in tar} == {
            prefix + "/" + path for path in committed.split("\0") if path}
        for member in tar:
            assert member.isfile() and member.uid == member.gid == 0
            assert Path(member.name).name not in ("j", "j-mock", "sessions.v1", ".env")
            dest = tmp / member.name
            assert dest.resolve().is_relative_to(tmp / prefix)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tar.extractfile(member).read())
    print("ok byte-identical builds, SHA-256 manifest and Homebrew source pin")

    if sys.platform.startswith("linux"):
        with tarfile.open(native) as tar:
            packaged = tmp / "packaged j"
            packaged.write_bytes(tar.extractfile(f"{prefix}/j").read())
        assert_hardened(packaged)
        print("ok packaged binary is PIE with full RELRO, stack protector and FORTIFY")

    # A compiler lacking one option must not package unless the caller accepts that.
    def wrapped_compiler(name, rejection, *options):
        compiler = tmp / name
        compiler.write_text(f"#!/bin/sh\n{rejection}\nexec {env.get('CC', 'cc')} \"$@\"\n")
        compiler.chmod(0o755)
        output = tmp / f"{name} output"
        proc = sp.run([sys.executable, "-B", "scripts/dist.py", "--output", output, *options],
                      cwd=ROOT, env={**env, "CC": str(compiler)}, timeout=180,
                      capture_output=True)
        return proc, output

    reject = 'for arg; do [ "$arg" != -fstack-protector-strong ] || exit 1; done'
    proc, output = wrapped_compiler("old-cc", reject)
    assert proc.returncode and not output.exists()
    assert b"does not support hardening: -fstack-protector-strong" in proc.stderr
    assert b"--allow-missing-hardening" in proc.stderr
    proc, output = wrapped_compiler("allowed-cc", reject, "--allow-missing-hardening")
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    assert b"hardening omitted, unsupported: -fstack-protector-strong" in proc.stderr
    assert (output / "SHA256SUMS").is_file()
    print("ok packaging fails on a missing hardening option unless explicitly allowed")

    # Where PIE is not the default, -pie only links together with -fPIE.
    proc, output = wrapped_compiler("no-default-pie-cc",
                                    'case " $* " in *" -pie "*) case " $* " in '
                                    '*" -fPIE "*) ;; *) exit 1 ;; esac ;; esac')
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    print("ok linker options are probed with the accepted compiler options")

    checkout = tmp / prefix
    shutil.copyfile(ROOT / "scripts/local-install.sh", checkout / "scripts/local-install.sh")
    staging = tmp / "package root"
    installed = staging / "usr/local/bin/j"
    make = ["make", "PREFIX=/usr/local", f"DESTDIR={staging}"]
    run(*make, "install", cwd=checkout)
    assert version.encode() in run(installed, "--version")
    run("make", "check-format", cwd=checkout)
    run(installed, "spec", "validate", "examples/c.rules", cwd=checkout)
    if sys.platform.startswith("linux"):
        run(sys.executable, "-B", "scripts/demo.py", "--check", cwd=checkout)
        print("ok demo replay and preview from the source archive")
    run(*make, "install", fail=True, cwd=checkout)
    run(*make, "uninstall", cwd=checkout)
    assert not installed.exists()
    installed.write_text("unrelated")
    run(*make, "install", fail=True, cwd=checkout)
    run(*make, "uninstall", fail=True, cwd=checkout)
    assert installed.read_text() == "unrelated"
    installed.unlink()
    installed.symlink_to(checkout / "j")
    run(*make, "install", fail=True, cwd=checkout)
    run(*make, "uninstall", fail=True, cwd=checkout)
    assert installed.is_symlink()
    print("ok source rebuild, staged install, removal and command collisions")

    # Run the documented upgrade commands against an older, different binary.
    section = (ROOT / "docs/distribution.md").read_text().split(
        "### Upgrade a 0.5.0 source install to 0.6.0\n")[1].split("\n## ")[0]
    inspect, replace, rollback = (part.split("```")[0] for part in section.split("```sh\n")[1:])
    home = tmp / "upgrade home"
    installed = home / ".local/bin/j"
    backup = installed.with_name("j-0.5.0")
    make = ["make", f"PREFIX={home / '.local'}"]

    def documented(*blocks, fail=False):
        return run("sh", "-c", "set -e\n" + "".join(blocks), fail=fail, cwd=checkout,
                   extra_env={"HOME": str(home)})

    run("make", "clean", cwd=checkout)
    run(*make, "VERSION=0.5.0", "install", cwd=checkout)
    old_binary = installed.read_bytes()
    run("make", "clean", cwd=checkout)
    run("make", cwd=checkout)
    for action in ("install", "uninstall"):
        refused = sp.run([*make, action], cwd=checkout, env=env, timeout=180, capture_output=True)
        assert refused.returncode and b"docs/distribution.md" in refused.stderr
        assert installed.read_bytes() == old_binary

    backup.write_text("unrelated backup")
    documented(inspect, replace, fail=True)
    assert backup.read_text() == "unrelated backup" and installed.read_bytes() == old_binary
    backup.unlink()
    assert b"Jalonne 0.5.0" in documented(inspect)
    documented(inspect, replace)
    assert backup.read_bytes() == old_binary
    assert run(installed, "--version").decode().strip() == f"Jalonne {version}"
    documented(inspect, rollback)
    assert installed.read_bytes() == old_binary and not backup.exists()

    unrelated = b"#!/bin/sh\necho unrelated\n"
    installed.write_bytes(unrelated)
    installed.chmod(0o755)
    documented(inspect, replace, fail=True)
    assert installed.read_bytes() == unrelated and not backup.exists()
    installed.unlink()
    installed.symlink_to(checkout / "j")
    documented(inspect, replace, fail=True)
    assert installed.is_symlink() and not backup.exists()
    print("ok documented 0.5.0 upgrade, rollback and refusal of unrelated commands")

    if deb:
        package, = first.glob("*.deb")
        assert package.name.startswith(f"jalonne-cli_{version}_")
        assert run("dpkg-deb", "-f", package, "Package").strip() == b"jalonne-cli"
        assert run("dpkg-deb", "-f", package, "Conflicts").strip() == b"jarvis-cli"
        assert run("dpkg-deb", "-f", package, "Version").decode().strip() == version
        run("dpkg-deb", "--extract", package, tmp / "debian")
        assert version.encode() in run(tmp / "debian/usr/bin/j", "--version")
        assert_hardened(tmp / "debian/usr/bin/j")
        print("ok Debian package metadata and extracted binary")

    dest = tmp / "user prefix"
    installer = [sys.executable, "-B", ROOT / "scripts/install.py", "--prefix", dest]
    binary = dest / "bin/j"
    run(*installer, native, "--sha256", "0" * 64, fail=True)
    assert not dest.exists()
    alias = tmp / "alias"
    alias.symlink_to(tmp)
    run(*installer[:-1], alias / "new", native, "--sha256", digest(native), fail=True)
    assert not (tmp / "new").exists()
    run(*installer, native, "--sha256", digest(native))
    assert version.encode() in run(binary, "--version")
    assert binary.stat().st_mode & 0o777 == 0o755
    binary.write_text("existing executable")
    run(*installer, native, "--sha256", digest(native), fail=True)
    assert binary.read_text() == "existing executable"
    run(*installer, native, "--sha256", digest(native), "--replace")
    assert version.encode() in run(binary, "--version")
    binary.unlink()
    binary.symlink_to(source)
    run(*installer, native, "--sha256", digest(native), "--replace", fail=True)
    assert binary.is_symlink()
    binary.unlink()
    legacy = tmp / native.name.replace("jalonne-", "jarvis-")
    shutil.copyfile(native, legacy)
    run(*installer, legacy, "--sha256", digest(legacy), fail=True)
    assert not binary.exists()
    with tarfile.open(native) as src, tarfile.open(legacy, "w:gz") as dst:
        for member in src:
            data = src.extractfile(member)
            member.name = member.name.replace("jalonne-", "jarvis-", 1)
            dst.addfile(member, data)
    run(*installer, legacy, "--sha256", digest(legacy))
    assert version.encode() in run(binary, "--version")
    binary.unlink()
    print("ok legacy archive and rejection of mismatched directory names")

    fake = tmp / native.name
    with tarfile.open(fake, "w:gz") as tar:
        entry = tarfile.TarInfo("../outside")
        entry.size = 1
        tar.addfile(entry, io.BytesIO(b"x"))
    run(*installer, fake, "--sha256", digest(fake), fail=True, cwd=tmp)
    assert not binary.exists() and not (tmp / "outside").exists()
    print("ok native install, explicit update and refusal of wrong hashes, links and paths")
