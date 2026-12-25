"""Commands of the guides, and sources free of CR LF."""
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


def instructions():
    """The commands for what no rule can check end their lines with the plain name."""
    guide = (ROOT / "docs/rules.md").read_text(encoding="utf-8")
    part = guide.split("## What a checklist cannot check\n")[1].split("\n## ")[0]
    commands = [line.strip() for line in part.splitlines() if line.startswith("    git ")]
    repo = tmp / "instructions"
    folder = "rendu \u00e9t\u00e9/b\u00e2timent"
    (repo / folder).mkdir(parents=True)
    (repo / folder / "tool\u00e9").write_bytes(b"\0" * 9)
    (repo / "AUTHORS").write_text("login\n")
    run(repo, "git", "init", "-b", "main")
    run(repo, "git", "add", ".")
    run(repo, "git", "commit", "-m", "hand in")
    run(repo, "git", "tag", "handin-1.0")
    shown = [run(repo, "sh", "-c", command).decode().splitlines() for command in commands]
    files, folders, sizes, binary, text, tags = shown
    name = f"{folder}/tool\u00e9"
    assert files == ["AUTHORS", name], files
    assert folders == [folder.split("/")[0], folder], folders
    assert [line.split(None, 3)[3].split("\t") for line in sizes] == [
        ["6", "AUTHORS"], ["9", name]], sizes
    assert binary == ["1\t0\tAUTHORS", f"-\t-\t{name}"], binary
    assert text == ["login"] and tags == ["handin-1.0"], (text, tags)
    print("ok the commands of the rules guide show names as they are")


with tempfile.TemporaryDirectory(prefix="jalonne-checkout-") as directory:
    tmp = Path(directory).resolve()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_NOSYSTEM="1", LC_ALL="C",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_CEILING_DIRECTORIES=str(tmp.parent),
               GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
               GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
    demo()
    line_ends()
    instructions()
