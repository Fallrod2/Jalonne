"""Compare the check IDs in the sources with the documented tables."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {"PASS", "FAIL", "WARNING", "SKIPPED", "UNKNOWN"}
REFERENCES = {
    "docs/departure.md": ("departure.c",),
    "docs/specifications/receipt.md": ("receipt.c", "rules.c", "lfs.c"),
    "docs/doctor.md": ("doctor.c",),
}


def emitted(name):
    """IDs are literals passed after the report, or listed once in ids[]."""
    text = (ROOT / "src" / name).read_text(encoding="utf-8")
    found = set(re.findall(r'\(&?r,\s*"([a-z_]+)"', text))
    for values in re.findall(r"\bids\[\] = \{([^}]*)\}", text):
        found.update(re.findall(r'"([a-z_]+)"', values))
    assert found, f"no check ID recognized in {name}"
    return found


if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
for document, sources in REFERENCES.items():
    rows = re.findall(r"^\| `([a-z_]+)` \| ([A-Z, ]+) \|",
                      (ROOT / document).read_text(encoding="utf-8"), re.M)
    documented = [key for key, _ in rows]
    assert len(documented) == len(set(documented)), f"{document}: duplicate row"
    assert all(set(states.split(", ")) <= STATUSES for _, states in rows), document
    source = set().union(*map(emitted, sources))
    assert source == set(documented), (
        f"{document}: add rows for {sorted(source - set(documented))}, "
        f"remove rows for {sorted(set(documented) - source)}")
    print("ok", document, "lists", len(rows), "check IDs")
