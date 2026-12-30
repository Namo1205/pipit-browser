"""Small lists that are saved with every change: reading, downloads, groups and shortcuts."""

import time

from . import storage

_WEB = ("http://", "https://")


def _text(item, key, longest=500):
    value = item.get(key)
    return value[:longest] if isinstance(value, str) else ""


def _number(item, key):
    value = item.get(key)
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


class KeptList:
    """Dictionaries in a file, the newest first. `clean` returns a checked one or None."""

    MOST = 500

    def __init__(self, path):
        self.path = path
        found = (self.clean(i) for i in storage.load(path, []) if isinstance(i, dict))
        self._items = [item for item in found if item][:self.MOST]

    @staticmethod
    def clean(item):
        raise NotImplementedError

    def all(self):
        return list(self._items)

    def add(self, item):
        item = self.clean(item)
        if item:
            self._items = [item, *self._items][:self.MOST]
            self.save()
        return item

    def remove(self, item):
        if item in self._items:
            self._items.remove(item)
            self.save()

    def remove_since(self, when):
        """Forget what was added after a moment. 0 forgets everything."""
        kept = [item for item in self._items if item["time"] < when]
        if kept != self._items:
            self._items = kept
            self.save()

    def clear(self):
        self._items = []
        self.save()

    def save(self):
        return storage.save(self.path, self._items)


class ReadingList(KeptList):
    """Pages to read later: {"url", "title", "time", "read", "copy"}.

    `copy` is the name of a file with the page, to read it without a connection.
    """

    @staticmethod
    def clean(item):
        url = _text(item, "url", 4000)
        copy = _text(item, "copy")
        return {"url": url, "title": _text(item, "title") or url, "time": _number(item, "time"),
                "read": item.get("read") is True,
                "copy": copy if copy.isalnum() else ""} if url.startswith(_WEB) else None

    def find(self, url):
        return next((item for item in self._items if item["url"] == url), None)

    def put(self, url, title):
        """Add a page, or bring it to the front again as not read."""
        old = self.find(url)
        if old:
            self._items.remove(old)
        return self.add({**(old or {}), "url": url, "title": title or url,
                         "time": int(time.time()), "read": False})

    def mark(self, item, **changes):
        if item in self._items:
            item.update(changes)
            self.save()


class PutAway(KeptList):
    """Groups of tabs kept for later: {"name", "colour", "time", "tabs": [{"url", "title"}]}."""

    MOST = 100

    @staticmethod
    def clean(item):
        tabs = [{"url": _text(tab, "url", 4000), "title": _text(tab, "title")}
                for tab in item.get("tabs") or () if isinstance(tab, dict)]
        tabs = [tab for tab in tabs if tab["url"]]
        return {"name": _text(item, "name", 40), "colour": int(_number(item, "colour")),
                "time": _number(item, "time"), "tabs": tabs} if tabs else None


class DownloadLog(KeptList):
    """Finished downloads: {"url", "path", "time", "size", "state", "error"}."""

    MOST = 300

    @staticmethod
    def clean(item):
        path, state = _text(item, "path", 4000), _text(item, "state")
        return {"url": _text(item, "url", 4000), "path": path, "time": _number(item, "time"),
                "size": _number(item, "size"), "error": _text(item, "error"), "state": state} \
            if path and state in ("done", "failed", "cancelled") else None


class Shortcuts(KeptList):
    """Sites the user chose for the start page: {"url", "title"}. Kept in their order."""

    MOST = 24

    @staticmethod
    def clean(item):
        url = _text(item, "url", 4000)
        return {"url": url, "title": _text(item, "title", 60) or url} if url else None

    def put(self, item, old=None):
        """At the end, or in place of an old one."""
        item = self.clean(item)
        if item and old in self._items:
            self._items[self._items.index(old)] = item
        elif item and len(self._items) < self.MOST:
            self._items.append(item)
        self.save()

    def move(self, item, offset):
        place = self._items.index(item)
        self._items.insert(min(max(place + offset, 0), len(self._items) - 1),
                           self._items.pop(place))
        self.save()

    def replace(self, items):
        self._items = [item for item in map(self.clean, items) if item][:self.MOST]
        self.save()
