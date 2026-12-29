"""Memory used by a process and everything it started: PSS plus swapped PSS."""

from pathlib import Path


def descendants(pid):
    found = [pid]
    for children in Path(f"/proc/{pid}/task").glob("*/children"):
        try:
            for child in children.read_text().split():
                found += descendants(int(child))
        except OSError:
            pass
    return found


def memory_mb(pid):
    total = 0
    for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
        if line.startswith(("Pss:", "SwapPss:")):
            total += int(line.split()[1])
    return total / 1024


def report(pid):
    """Return (total, [(name, pid, MB)]) for a process tree."""
    rows = []
    for process in descendants(pid):
        try:
            name = Path(f"/proc/{process}/comm").read_text().strip()
            rows.append((name, process, memory_mb(process)))
        except OSError:
            pass  # Ended meanwhile.
    return sum(row[2] for row in rows), rows
