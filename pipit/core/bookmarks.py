"""Bookmarks in folders, saved as soon as they change.

Each is {"url", "title", "folder"}, where the folder is a list of names from
the outside in. An empty list means the bookmarks bar itself.
"""

from . import paths, storage
from .address import host_of


def _folder(value):
    return [name for name in value if isinstance(name, str) and name] \
        if isinstance(value, list) else []


def tree(items, folder=()):
    """What is directly in a folder, in order: bookmarks, and (name, items inside)."""
    entries, inside, depth = [], {}, len(folder)
    for item in items:
        path = item["folder"]
        if path[:depth] != list(folder):
            continue
        if len(path) == depth:
            entries.append(item)
        else:
            if path[depth] not in inside:
                inside[path[depth]] = []
                entries.append((path[depth], inside[path[depth]]))
            inside[path[depth]].append(item)
    return entries


class Bookmarks:
    def __init__(self, path=None):
        self.path = path or paths.data_dir() / "bookmarks.json"
        self._items = [
            {"url": item["url"], "title": str(item.get("title") or item["url"]),
             "folder": _folder(item.get("folder"))}
            for item in storage.load(self.path, [])
            if isinstance(item, dict) and isinstance(item.get("url"), str)
        ]

    def all(self):
        return list(self._items)

    def folders(self):
        """Every folder that holds something, outer ones first."""
        found = {tuple(item["folder"][:n]) for item in self._items
                 for n in range(1, len(item["folder"]) + 1)}
        return [list(path) for path in sorted(found, key=lambda p: [n.lower() for n in p])]

    def __contains__(self, url):
        return any(item["url"] == url for item in self._items)

    def _save(self):
        storage.save(self.path, self._items)

    def has_host(self, host):
        return any(host_of(item["url"]) == host for item in self._items)

    def find(self, url):
        """The first bookmark for this address, or None."""
        return next((item for item in self._items if item["url"] == url), None)

    def add(self, url, title):
        """Add a page to the bar and return the bookmark."""
        self._items.append({"url": url, "title": title or url, "folder": []})
        self._save()
        return self._items[-1]

    def add_all(self, items):
        """Add those not yet present. Returns (added, moved).

        A bookmark that lies loose here but in a folder there moves into the
        folder. This repairs imports from before folders were kept.
        """
        new = [{"url": i["url"], "title": i["title"], "folder": _folder(i.get("folder"))}
               for i in items]
        places = {}
        for item in new:
            places.setdefault(item["url"], []).append(item["folder"])
        moved = 0
        for item in self._items:
            wanted = places.get(item["url"], [[]])
            if not item["folder"] and [] not in wanted:
                taken = [i["folder"] for i in self._items if i["url"] == item["url"]]
                free = [folder for folder in wanted if folder not in taken]
                if free:
                    item["folder"] = free[0]
                    moved += 1
        known = {(item["url"], *item["folder"]) for item in self._items}
        added = 0
        for item in new:
            key = (item["url"], *item["folder"])
            if key not in known:
                known.add(key)
                self._items.append(item)
                added += 1
        self._save()
        return added, moved

    def change(self, item, **new):
        """Set url, title or folder. `item` is one of those returned by `all`."""
        if item not in self._items:
            return item
        changed = {**item, **new}
        changed["folder"] = _folder(changed["folder"])
        self._items[self._items.index(item)] = changed
        self._save()
        return changed

    def place(self, item, before):
        """Put a bookmark in front of an entry of the same folder's `tree`; None means last."""
        first = before[1][0] if isinstance(before, tuple) else before
        if item not in self._items or item == first:
            return
        self._items.remove(item)
        spot = self._items.index(first) if first in self._items else len(self._items)
        self._items.insert(spot, item)
        self._save()

    def remove(self, url, folder=None):
        """From one folder, or everywhere."""
        self._items = [item for item in self._items if item["url"] != url
                       or folder is not None and item["folder"] != folder]
        self._save()
