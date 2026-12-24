"""Fixture trees that are cheap to create and to compare byte for byte."""
import os


def empty_template(parent):
    """Make a Git template without sample hooks, which every comparison would read."""
    info = os.path.join(str(parent), "template", "info")
    os.makedirs(info)
    open(os.path.join(info, "exclude"), "w").close()
    return os.path.dirname(info)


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
