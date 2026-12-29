"""Small pictures of sites, for the bookmarks bar and the start page.

One PNG file per host. Only hosts in the bookmarks or history are kept.
"""

import hashlib
import os
import time

from . import paths
from .address import host_of

PNG = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 200_000
OLD = 7 * 24 * 3600


class Icons:
    def __init__(self, folder):
        self.folder = folder
        self._stored = set()  # Hosts checked since the start

    def path(self, url):
        """Where the icon of this page's site is, or None."""
        file = self._file(host_of(url))
        return file if file and file.is_file() else None

    def wants(self, url):
        """Is a new icon needed? Asks for each host once per start."""
        host = host_of(url)
        if not host or host in self._stored:
            return False
        file = self._file(host)
        return not file.is_file() or time.time() - file.stat().st_mtime > OLD

    def store(self, url, data):
        """True if the icon was new."""
        host = host_of(url)
        if not host or not data.startswith(PNG) or len(data) > MAX_BYTES:
            return False
        self._stored.add(host)
        file = self._file(host)
        try:
            paths.ensure(self.folder)
            temporary = file.with_suffix(".tmp")
            temporary.write_bytes(data)
            os.replace(temporary, file)
        except OSError as error:
            print(f"pipit: could not keep a site icon: {error}")
            return False
        return True

    def keep_only(self, urls):
        """Delete the icons of all other sites."""
        wanted = {self._file(host).name for host in map(host_of, urls) if host}
        for file in self.folder.glob("*.*"):
            if file.name not in wanted:
                file.unlink(missing_ok=True)
        self._stored.clear()

    def _file(self, host):
        if not host:
            return None
        return self.folder / (hashlib.sha256(host.encode()).hexdigest()[:32] + ".png")
