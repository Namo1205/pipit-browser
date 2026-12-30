"""Fetch the list of dangerous sites, in a process of its own to save memory.

Run with: python3 -m pipit.web.update_dangers
"""

import os
import sys
from urllib.request import Request, urlopen

from ..core import dangerous, paths

_FOLDER = "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/"
SOURCES = (_FOLDER + "tif.mini-onlydomains.txt", _FOLDER + "fake-onlydomains.txt")
MAX_BYTES = 20_000_000
FEWEST = 1000  # Fewer sites than this cannot be the real list.


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as reply:
        body = reply.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES or not reply.geturl().startswith("https://"):
            raise ValueError("Unexpected answer")
    return body.decode("utf-8", "replace")


def main():
    os.nice(10)
    try:
        contents = dangerous.build([fetch(url) for url in SOURCES])
        if len(contents) < FEWEST * dangerous.SIZE:
            raise ValueError("The list is too short")
        target = paths.ensure(paths.data_dir()) / dangerous.path().name
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(contents)
        os.replace(temporary, target)
        return 0
    except (OSError, ValueError) as error:
        print(f"pipit: the list of dangerous sites was not updated: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
