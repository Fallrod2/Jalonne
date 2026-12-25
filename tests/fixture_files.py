"""Fixture trees that are cheap to create and to compare byte for byte."""
import os
import re


def empty_template(parent):
    """Make a Git template without sample hooks, which every comparison would read."""
    info = os.path.join(str(parent), "template", "info")
    os.makedirs(info)
    open(os.path.join(info, "exclude"), "w").close()
    return os.path.dirname(info)


def same_advice(plain, checks):
    """Compare the JSON checks of departure with its plain report, advice included."""
    rows = []
    for line in plain.splitlines():
        if re.match(r"(PASS|FAIL|WARNING|SKIPPED|UNKNOWN) ", line):
            rows.append([*line.split()[:2], []])
        elif line.startswith(" " * 9):
            rows[-1][2].append(line[9:])
    found = [[c["status"], c["id"], c["hint"].split("\n") if "hint" in c else []] for c in checks]
    assert found == rows, (found, rows)
    assert all(set(c) <= {"id", "status", "detail", "hint"} for c in checks), checks


def contents(root, links=False):
    """Map relative names of regular files to bytes, and with links, symlinks to targets."""
    found, folders = {}, [""]
    while folders:
        folder = folders.pop()
        try:
            entries = os.scandir(os.path.join(str(root), folder))
        except PermissionError:  # As Path.rglob does.
            continue
        with entries:
            for entry in entries:
                name = folder + entry.name
                if entry.is_symlink():
                    if links:
                        found[name] = os.readlink(entry.path)
                elif entry.is_dir():
                    folders.append(name + "/")
                elif entry.is_file():
                    with open(entry.path, "rb", buffering=0) as stream:
                        found[name] = stream.read()
    return found
