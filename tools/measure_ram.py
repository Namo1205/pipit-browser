#!/usr/bin/env python3
"""Memory used by a running Pipit: PSS plus swapped PSS of every process.

Usage: tools/measure_ram.py [PID]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipit.core.memory import memory_mb, report  # noqa: E402, F401


def find():
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            arguments = (folder / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if b"python" in arguments[0] and any(
                a.endswith(b"run.py") or a == b"pipit" or a.endswith(b"/pipit-browser")
                for a in arguments[1:3]):
            return int(folder.name)
    sys.exit("Pipit is not running.")


if __name__ == "__main__":
    total, rows = report(int(sys.argv[1]) if len(sys.argv) > 1 else find())
    for name, pid, size in sorted(rows, key=lambda row: -row[2]):
        if size >= 1:
            print(f"{size:7.1f} MB  {name} ({pid})")
    print(f"{total:7.1f} MB  total, {len(rows)} processes")
