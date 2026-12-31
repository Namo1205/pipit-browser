"""Memory used by a process and everything it started: PSS, swapped PSS and graphics buffers."""

import ctypes
import gc
import os
from pathlib import Path

WEB_PROCESS = "WebKitWebProces"  # The kernel cuts names off here.
PROC = "/proc"
GRAPHICS_DEVICES = "/dev/dri/"
OWN_MEMORY = ("vram", "stolen", "local")  # Of the graphics chip: no other program could use it.


def amount(megabytes):
    """With a space that does not break the line."""
    return f"{megabytes:.0f}\u00a0MB" if megabytes < 1000 else f"{megabytes / 1000:.1f}\u00a0GB"


def give_back():
    """Free what Python no longer needs, and hand unused memory back to the system."""
    gc.collect()
    ctypes.CDLL(None).malloc_trim(0)


def descendants(pid):
    found = [pid]
    for children in Path(f"/proc/{pid}/task").glob("*/children"):
        try:
            for child in children.read_text().split():
                found += descendants(int(child))
        except OSError:
            pass
    return found


def _name(pid):
    try:
        return Path(f"/proc/{pid}/comm").read_text().strip()
    except OSError:
        return ""  # Ended meanwhile.


def child_named(pid, name):
    """The newest process of this name that `pid` started itself, or 0."""
    found = 0
    for children in Path(f"/proc/{pid}/task").glob("*/children"):
        try:
            found = max([found, *(int(child) for child in children.read_text().split()
                                  if _name(child) == name)])
        except OSError:
            pass  # That thread has ended.
    return found


def web_processes(pid):
    """The page processes started by this one, oldest first."""
    return sorted((p for p in descendants(pid) if _name(p) == WEB_PROCESS), key=started)


def memory_mb(pid):
    total = 0
    for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
        if line.startswith(("Pss:", "SwapPss:")):
            total += int(line.split()[1])
    return total / 1024


def _graphics_file(text):
    """(user of the chip, MB of RAM, MB shared with others) from a file in fdinfo, or None."""
    values = dict(line.split(":", 1) for line in text.splitlines() if line.startswith("drm-"))
    if "drm-client-id" not in values:
        return None

    def size(kind, without=()):
        total = 0
        for name, value in values.items():
            if name.startswith(kind) and not name.removeprefix(kind).startswith(without):
                number, *unit = value.split()
                total += int(number) * {"KiB": 1 / 1024, "MiB": 1}.get(*unit or ("",), 1 / 1024**2)
        return total

    ram = (size("drm-resident-", OWN_MEMORY)
           or size("drm-memory-", OWN_MEMORY))  # The name some drivers used until Linux 6.10
    return (values.get("drm-pdev"), values["drm-client-id"]), ram, size("drm-shared-")


def graphics_mb(processes):
    """{process: MB of RAM in buffers of the graphics chip}, which no other figure contains.

    On most laptops the chip has no memory of its own. The first process shows what the others
    paint, in the same buffers: they are counted for those others only.
    """
    found, shared, seen = {}, {}, set()
    for process in processes:
        try:
            files = os.listdir(f"{PROC}/{process}/fd")
        except OSError:
            continue  # Ended meanwhile.
        for number in files:
            try:
                if not os.readlink(f"{PROC}/{process}/fd/{number}").startswith(GRAPHICS_DEVICES):
                    continue
                entry = _graphics_file(Path(f"{PROC}/{process}/fdinfo/{number}").read_text())
            except (OSError, ValueError, IndexError):
                continue
            if entry and entry[0] not in seen:
                seen.add(entry[0])
                found[process] = found.get(process, 0) + entry[1]
                shared[process] = shared.get(process, 0) + entry[2]
    first = processes[0] if processes else None
    if first in found:
        others = sum(mb for process, mb in shared.items() if process != first)
        found[first] = max(found[first] - others, 0)
    return found


def own_mb(pid):
    """What only this process uses. Much quicker to read."""
    total = 0
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith(("RssAnon:", "RssShmem:", "VmSwap:")):
            total += int(line.split()[1])
    return total / 1024


def worked_ms(pid):
    """How long the main thread has been running on a processor."""
    return int(Path(f"/proc/{pid}/schedstat").read_text().split()[0]) / 1e6


def woken(pid):
    """How often the main thread was given something to do."""
    return int(Path(f"/proc/{pid}/schedstat").read_text().split()[2])


def busy_seconds(pid):
    """Processor time used by all of a process."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError):
        return 0


def started(pid):
    """When the process began, in clock ticks since the computer started; 0 if it ended."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19])
    except (OSError, IndexError):
        return 0


def report(pid):
    """Return (total, [(name, pid, MB)]) for a process tree."""
    rows, processes = [], descendants(pid)
    graphics = graphics_mb(processes)
    for process in processes:
        try:
            rows.append((_name(process), process,
                         memory_mb(process) + graphics.get(process, 0)))
        except OSError:
            pass  # Ended meanwhile.
    return sum(row[2] for row in rows), rows
