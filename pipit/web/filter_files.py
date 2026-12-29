"""Which filter lists are in use, and what their compiled form is called.

No WebKit here, so an idle browser can check without loading it.
"""

import gzip
import hashlib
from pathlib import Path

from ..core import paths

VERSION = "1"  # Change when filterlist.py produces different rules.
BUNDLED = Path(__file__).parent.parent / "data" / "filters"
SOURCES = {
    "easylist.txt": "https://easylist.to/easylist/easylist.txt",
    "easyprivacy.txt": "https://easylist.to/easylist/easyprivacy.txt",
}
EXTRA = "extra.txt"


def updated_dir():
    return paths.data_dir() / "filters"


def compiled_dir():
    return paths.cache_dir() / "filters"


def files():
    """The newest copy of each list."""
    found = []
    for name in (*SOURCES, EXTRA):
        for path in (updated_dir() / (name + ".gz"), BUNDLED / (name + ".gz")):
            if path.exists():
                found.append(path)
                break
    return found


def read(path):
    return gzip.decompress(path.read_bytes()).decode("utf-8", "replace")


def identifier():
    digest = hashlib.sha256(VERSION.encode())
    for path in files():
        digest.update(path.read_bytes())
    return "filters-" + digest.hexdigest()[:16]


def is_compiled(name):
    return any(compiled_dir().glob("*" + name))
