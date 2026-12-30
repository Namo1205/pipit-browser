"""Sites reported for stealing passwords, fraud or harmful programs.

The list is a file of sorted 8-byte hashes. A lookup reads a few bytes from it, so
it needs no memory, and nobody else is asked about the sites the user visits.
"""

import hashlib
import mmap
import os
import time

from . import paths

SIZE = 8
DAY = 24 * 3600
_file = {"changed": None, "list": b""}


def path():
    return paths.data_dir() / "dangerous.bin"


def _hash(host):
    return hashlib.sha256(host.encode()).digest()[:SIZE]


def build(texts):
    """The file's contents for lists with one site in each line."""
    hosts = {line.strip().lower() for text in texts for line in text.splitlines()
             if line.strip() and line[0] not in "#!["}
    return b"".join(sorted({_hash(host) for host in hosts if "." in host}))


def is_old():
    file = path()
    return not file.exists() or time.time() - file.stat().st_mtime > DAY


def state():
    """(number of sites, when the list was made)"""
    try:
        about = path().stat()
        return about.st_size // SIZE, about.st_mtime
    except OSError:
        return 0, 0


def _list():
    """The current file, again after an update."""
    try:
        changed = os.stat(path()).st_mtime_ns
        if changed != _file["changed"]:
            with open(path(), "rb") as stream:
                _file.update(changed=changed,
                             list=mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ))
    except (OSError, ValueError):  # Missing or empty
        _file.update(changed=None, list=b"")
    return _file["list"]


def lists(host):
    """Is this site, or the one it belongs to, on the list?"""
    known, parts = _list(), host.lower().rstrip(".").split(".")
    return bool(known) and any(
        _has(known, _hash(".".join(parts[start:]))) for start in range(len(parts) - 1))


def _has(known, wanted):
    low, high = 0, len(known) // SIZE
    while low < high:
        middle = (low + high) // 2
        found = known[middle * SIZE:(middle + 1) * SIZE]
        if found == wanted:
            return True
        if found < wanted:
            low = middle + 1
        else:
            high = middle
    return False
