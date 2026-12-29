"""Download newer filter lists, only when the user has asked for it."""

import gzip
import os
import threading
import time

from gi.repository import GLib

from ..core import blockrules, paths
from ..core.filterlist import Rules
from . import filter_files

MAX_BYTES = 12_000_000
WEEK = 7 * 24 * 3600


def is_old():
    path = filter_files.updated_dir() / "easylist.txt.gz"
    return not path.exists() or time.time() - path.stat().st_mtime > WEEK


def update(extra_url, done):
    """Fetch in a thread, then call `done(message, ok)` on the main thread."""
    def work():
        try:
            wanted = dict(filter_files.SOURCES)
            if extra_url:
                wanted[filter_files.EXTRA] = extra_url
            texts = {name: _fetch(url) for name, url in wanted.items()}
            for name, text in texts.items():
                _store(name, text)
            if not extra_url:
                (filter_files.updated_dir() / (filter_files.EXTRA + ".gz")).unlink(missing_ok=True)
            result = ("Updated", True)
        except Exception as error:  # Any network or file error is reported.
            result = (str(error)[:60] or "Failed", False)
        GLib.idle_add(lambda: done(*result) and False)

    threading.Thread(target=work, daemon=True).start()


def _fetch(url):
    from urllib.request import Request, urlopen
    if not url.startswith("https://"):
        raise ValueError("The extra list needs an https:// address")
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as reply:
        if not reply.geturl().startswith("https://"):
            raise ValueError("Redirected to an unsafe address")
        body = reply.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("List is too large")
    text = body.decode("utf-8", "replace")
    rules = Rules()
    rules.add_list(text)
    if not rules.result() and not blockrules.parse(text):
        raise ValueError("No rules found in the list")
    return text


def _store(name, text):
    path = paths.ensure(filter_files.updated_dir()) / (name + ".gz")
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(text.encode(), mtime=0))
    os.replace(temporary, path)
