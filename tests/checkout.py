"""Keep the guide's demo in its own folder and the sources free of CR LF."""
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

BIN = Path(sys.argv[1]).resolve()
ROOT = Path(__file__).resolve().parents[1]
if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")


def run(cwd, *args, **extra):
    proc = sp.run(args, cwd=cwd, env={**env, **extra}, stdin=sp.DEVNULL, capture_output=True,
                  timeout=60)
    assert proc.returncode == 0, (args, proc)
    return proc.stdout


def content(folder):
    return {path.relative_to(folder): path.read_bytes() for path in folder.rglob("*")
            if path.is_file()}


def demo():
    """A folder named work that CDPATH finds is not the one of the demo."""
    guide = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
    block, = [part.split("\n```", 1)[0] for part in guide.split("```sh\n")[1:]
              if "mktemp -d" in part]
    other, root = tmp / "projects/work", tmp / "root"
    other.mkdir(parents=True)
    root.mkdir()
    shutil.copy2(BIN, root / "j")
    run(other, "git", "init", "-b", "main")
    run(other, "git", "commit", "--allow-empty", "-m", "own")
    (other / "draft").write_text("staged\n")
    run(other, "git", "add", "draft")
    before = content(other)
    for shell in filter(None, map(shutil.which, ("sh", "bash", "dash"))):
        shown = run(root, shell, "-c", block, CDPATH=str(other.parent), TMPDIR=str(tmp))
        assert b"Review the new file" in shown, shown
        assert content(other) == before and [*other.parent.iterdir()] == [other], shell
    print("ok the demo of the guide ignores CDPATH")


def line_ends():
    """A clone that converts line ends still has scripts that sh can read."""
    source, clone = tmp / "source", tmp / "clone"
    names = [".gitattributes", "Makefile", "scripts/local-install.sh", "src/main.c", "VERSION"]
    names = [name for name in names if (ROOT / name).exists()]
    for name in names:
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, source / name)
    run(source, "git", "init", "-b", "main")
    run(source, "git", "add", ".")
    run(source, "git", "commit", "-m", "sources")
    run(tmp, "git", "clone", "-c", "core.autocrlf=true", source, clone)
    assert len(names) >= 4
    for name in names:
        assert (clone / name).read_bytes() == (ROOT / name).read_bytes(), name
        assert b"\r\n" not in (clone / name).read_bytes(), name
    print("ok a clone with core.autocrlf=true keeps the line ends of the sources")


with tempfile.TemporaryDirectory(prefix="jalonne-checkout-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_NOSYSTEM="1", LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_CEILING_DIRECTORIES=str(tmp.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    demo()
    line_ends()
