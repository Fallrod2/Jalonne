"""Use the short checks only for edits to existing, non-executable guides."""
import os
import subprocess


# Keep guides with examples run by tests (quickstart, distribution, shell, etc.)
# on the full path. New documents also get the full checks until reviewed.
GUIDES = {
    b"CONTRIBUTING.md", b"ROADMAP.md", b"docs/architecture.md", b"docs/ci.md",
    b"docs/commands.md", b"docs/configuration.md", b"docs/doctor.md",
    b"docs/fr/README.md", b"docs/privacy.md", b"docs/specifications/changes.md",
    b"docs/specifications/codes.md", b"docs/specifications/local-check.md",
    b"docs/specifications/receipt.md", b"docs/testing.md", b"docs/workspace.md",
}


def guides_only(event, merge, base, head):
    if event != "pull_request" or not all((merge, base, head)):
        return False
    # Compare exactly what checkout built, including changes from every PR commit.
    parents = subprocess.check_output(["git", "rev-list", "--parents", "-1", "HEAD"])
    if parents.decode("ascii").split() != [merge, base, head]:
        return False
    diff = subprocess.check_output([
        "git", "diff-tree", "-r", "--raw", "--no-renames", "-z", "HEAD^1", "HEAD",
    ])
    fields = diff.split(b"\0")
    if len(fields) < 3 or len(fields) % 2 == 0 or fields[-1]:
        return False
    for i in range(0, len(fields) - 1, 2):
        meta = fields[i].split()
        if (len(meta) != 5 or meta[:2] != [b":100644", b"100644"] or
                meta[4] != b"M" or fields[i + 1] not in GUIDES):
            return False
    return True


if __name__ == "__main__":
    docs = guides_only(os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_SHA"],
                       os.environ["BASE_SHA"], os.environ["HEAD_SHA"])
    print("docs_only=true" if docs else "docs_only=false")
