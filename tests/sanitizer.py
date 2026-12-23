"""Prove that a sanitizer build fails on findings, even with an empty environment."""
import os
from pathlib import Path
import shlex
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

# Each program would otherwise exit successfully or with an ordinary j status.
FAULTS = {
    "undefined behavior": """#include <limits.h>
int main(void) { volatile int big = INT_MAX, sum = big + 1; (void)sum; return 0; }
""",
    "address error": """#include <stdlib.h>
int main(void) { volatile char *p = malloc(1); free((void *)p); return p[0] & 0; }
""",
}

# Pass the CC, CFLAGS and LDFLAGS that the sanitizer build itself uses.
cc, cflags, ldflags = (shlex.split(os.environ.get(name, "")) for name in ("CC", "CFLAGS", "LDFLAGS"))
with tempfile.TemporaryDirectory(prefix="jalonne-sanitizer-") as directory:
    for name, code in FAULTS.items():
        source, binary = Path(directory) / "fault.c", Path(directory) / "fault"
        source.write_text(code)
        sp.run([*(cc or ["cc"]), *cflags, source, *ldflags, "-o", binary],
               cwd=ROOT, check=True, timeout=120)
        proc = sp.run([binary], env={}, capture_output=True, timeout=30)
        assert proc.returncode == 86, (name, proc.returncode, proc.stderr.decode(errors="replace"))
        print("ok sanitizer finding is fatal:", name)
