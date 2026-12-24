"""Git and SSH come from absolute PATH entries only. No network is used."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")


def script(path, text):
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    path.chmod(0o700)


with tempfile.TemporaryDirectory(prefix="jalonne-path-") as directory:
    tmp = Path(directory).resolve()
    project, remote, marker, seen = tmp / "work", tmp / "origin.git", tmp / "marker", tmp / "seen"
    git, system = shutil.which("git"), os.environ["PATH"]
    system = os.pathsep.join(p for p in system.split(os.pathsep) if p.startswith("/"))
    env = dict(PATH=system, HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", LC_ALL="C", REAL_GIT=git, MARKER=str(marker))

    def setup(*args):
        sp.run([git, *map(str, args)], env=env, cwd=tmp, check=True, capture_output=True,
               timeout=15)

    def run(path, *args, cwd=project):
        values = {k: v for k, v in env.items() if k != "PATH"}
        if path is not None:
            values["PATH"] = path
        result = sp.run([binary, *args], env=values, cwd=cwd, stdin=sp.DEVNULL,
                        capture_output=True, timeout=30)
        assert not marker.exists(), (path, args, "a program of the project ran")
        return result

    def checks(result):
        return {c["id"]: (c["status"], c["detail"]) for c in json.loads(result.stdout)["checks"]}

    # The project holds its own programs at the top level and in a folder.
    setup("init", "-b", "main", project)
    for folder in (project, project / "bin"):
        for name in ("git", "ssh"):
            script(folder / name, '#!/bin/sh\necho ran >> "$MARKER"\nexec "$REAL_GIT" "$@"\n')
    setup("-C", project, "add", ".")
    setup("-C", project, "-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
          "commit", "-m", "fixture")
    setup("clone", "--bare", project, remote)
    setup("-C", project, "remote", "add", "origin", remote)
    setup("-C", project, "fetch", "origin")
    setup("-C", project, "branch", "--set-upstream-to=origin/main")

    none = tmp / "none"
    none.mkdir()
    commands = (("departure", "--json"), ("doctor", "--json"), ("receipt", "--offline", "--json"),
                ("receipt", "--json"), ("pause",), ("sweep", "--json"),
                ("departure", "--project", "work", "--json"))
    assert run(system, "pause").returncode == 0  # Doctor and sweep read this state.
    expected = {}
    for args in commands:
        expected[args] = run(system, *args)
        assert expected[args].returncode == (2 if "--offline" in args else 0), args
    for path in (f":{system}", f"{none}::{system}", f"{system}:", f".:{system}", f"bin:{system}",
                 f"./bin/:{system}", f"../work:{system}", f":.:bin::{system}:.:"):
        for args in commands:
            result = run(path, *args)
            assert (result.returncode, result.stderr) == \
                (expected[args].returncode, expected[args].stderr), (path, args)
            if "--json" in args and "sweep" not in args:
                assert checks(result) == checks(expected[args]), (path, args)
    print("ok relative and empty PATH entries are skipped")

    # Without an absolute entry that holds Git, it is missing as usual.
    for path in ("", ":", ".", "bin", f"{none}:", f"{none}:.", f":{none}:bin", str(none)):
        result = run(path, "doctor", "--json")
        assert result.returncode == 1 and checks(result)["git"][0] == "FAIL", path
        result = run(path, "departure", "--json")
        assert result.returncode == 2, path
        assert checks(result) == checks(run(str(none), "departure", "--json")), path
        assert run(path, "pause").returncode, path
    # An unset PATH means the system's default one, never the current folder.
    # The Git of macOS can be older than the required 2.45.
    default = shutil.which("git", path=os.confstr("CS_PATH"))
    found = default and not sp.run([default, "--no-lazy-fetch", "version"], env=env,
                                   capture_output=True, timeout=30).returncode
    result = run(None, "departure", "--json")
    assert result.returncode == (0 if found else 2), result.stdout
    print("ok missing Git and unset PATH")

    # Git receives the same entries in order. A script without #! still starts, except
    # with musl, whose execvp has no such fallback.
    tools = tmp / "tools"
    libc = sp.run(["ldd"], capture_output=True).stderr if shutil.which("ldd") else b""
    start = "#!/bin/sh\n" if b"musl" in libc else ""
    script(tools / "git", start + f'printf "%s\\n" "$PATH" >> "{seen}"\nexec "$REAL_GIT" "$@"\n')
    for path in (f":{none}:.:{tools}:bin:{system}:", f"{none}:{tools}:{system}"):
        for args in (("departure", "--json"), ("departure", "--project", "work", "--json")):
            seen.unlink(missing_ok=True)
            assert run(path, *args).returncode == 0
            assert set(seen.read_text().splitlines()) == {f"{none}:{tools}:{system}"}, path

    # A wrapper reached through a symlink still sees the name git.
    wrapper = tmp / "wrapper"
    wrapper.mkdir()
    script(wrapper / "dispatch", '#!/bin/sh\n[ "${0##*/}" = git ] || exit 1\nexec "$REAL_GIT" "$@"\n')
    (wrapper / "git").symlink_to("dispatch")
    for args in (("departure", "--json"), ("departure", "--project", "work", "--json")):
        assert run(f".:{wrapper}:{system}", *args).returncode == 0, args

    # SSH follows the same rule, whether or not another one is installed.
    setup("-C", project, "remote", "set-url", "origin", "ssh://fixture.invalid/origin.git")
    result = run(f"{tools}:.:bin:", "receipt", "--json")
    assert result.returncode == 2
    assert checks(result)["remote_commit"] == ("UNKNOWN", "remote unavailable")
    script(tools / "ssh", f'#!/bin/sh\nexec "$REAL_GIT" upload-pack "{remote}"\n')
    result = run(f":.:bin:{tools}:", "receipt", "--json")
    assert result.returncode == 0 and checks(result)["remote_commit"][0] == "PASS"
    # An absolute entry stays the user's choice, even inside the project.
    chosen = project / "bin"
    values = dict(env, PATH=f"{chosen}:{system}")
    assert sp.run([binary, "departure"], env=values, cwd=project, capture_output=True,
                  timeout=30).returncode == 0
    assert marker.exists()
    print("ok child PATH, SSH and absolute entries")
