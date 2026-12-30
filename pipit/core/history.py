"""Browsing history. Changes stay in memory until `flush()`."""

import time
from collections import Counter

from . import paths, storage
from .address import host_of

LIMIT = 5000


class History:
    def __init__(self, path=None, limit=LIMIT):
        self.path = path or paths.data_dir() / "history.json"
        self.limit = limit
        self.dirty = False
        self._items = [
            {"url": i["url"], "title": str(i.get("title") or i["url"]), "time": i["time"]}
            for i in storage.load(self.path, [])
            if isinstance(i, dict) and isinstance(i.get("url"), str)
            and isinstance(i.get("time"), (int, float))
        ][-limit:]

    def add(self, url, title):
        if not url.startswith(("http://", "https://")):
            return
        if "@" in url.split("/", 3)[2]:
            return  # A user name or password is part of the address.
        if self._items and self._items[-1]["url"] == url:
            self._items.pop()
        self._items.append({"url": url, "title": title or url, "time": int(time.time())})
        del self._items[:-self.limit]
        self.dirty = True

    def add_all(self, items):
        """Merge pages from another browser. Returns how many were added."""
        known = {item["url"] for item in self._items}
        new = [i for i in items if i["url"].startswith(("http://", "https://"))
               and "@" not in i["url"].split("/", 3)[2] and i["url"] not in known]
        self._items[:] = sorted(self._items + new, key=lambda i: i["time"])[-self.limit:]
        self.dirty = True
        self.flush()
        return len(new)

    def set_title(self, url, title):
        """Titles often arrive after the page has loaded."""
        for item in reversed(self._items[-20:]):
            if item["url"] == url:
                if title and item["title"] != title:
                    item["title"] = title
                    self.dirty = True
                return

    def recent(self, query="", count=200):
        """Newest first, one entry per URL."""
        words = query.lower().split()
        found, seen = [], set()
        for item in reversed(self._items):
            text = (item["title"] + " " + item["url"]).lower()
            if item["url"] in seen or not all(word in text for word in words):
                continue
            seen.add(item["url"])
            found.append(item)
            if len(found) == count:
                break
        return found

    def find(self, text, count=20):
        """Pages that match, those visited often and lately first."""
        words = text.lower().split()
        found, now = {}, time.time()
        for item in self._items:
            url = item["url"]
            if url not in found and not all(
                    word in f"{item['title']} {url}".lower() for word in words):
                continue
            age = max(now - item["time"], 0) / 86400  # Days
            _old, score = found.get(url, (None, 0))
            found[url] = item, score + 1 / (1 + age / 7)
        best = sorted(found.values(), key=lambda pair: -pair[1])[:count]
        return [item for item, _score in best]

    def hosts(self):
        """Sites, the most visited first."""
        visits = Counter(host_of(item["url"]) for item in self._items)
        return [host for host, _count in visits.most_common(500) if host]

    def top(self, count):
        """The most visited sites: [{"name", "url"}], one per host."""
        visits, pages = Counter(), {}
        for item in self._items:
            host = host_of(item["url"])
            if host and not host.startswith("duckduckgo.") and "/search?" not in item["url"]:
                visits[host] += 1
                pages.setdefault(host, Counter())[item["url"]] += 1
        return [{"name": host.removeprefix("www."), "url": pages[host].most_common(1)[0][0]}
                for host, _ in visits.most_common(count)]

    def remove(self, url):
        self._items = [item for item in self._items if item["url"] != url]
        self.dirty = True

    def remove_host(self, host):
        self._items = [item for item in self._items if host_of(item["url"]) != host]
        self.dirty = True

    def remove_since(self, when):
        """Forget what was visited after a moment. 0 forgets everything."""
        self._items = [item for item in self._items if item["time"] < when]
        self.dirty = True
        self.flush()

    def hosts_since(self, when):
        return {host_of(item["url"]) for item in self._items if item["time"] >= when} - {""}

    def urls(self):
        return {item["url"] for item in self._items}

    def clear(self):
        self._items = []
        self.dirty = True
        self.flush()

    def flush(self):
        if self.dirty and storage.save(self.path, self._items):
            self.dirty = False


class NoHistory(History):
    """For private windows: reads the normal history and records nothing."""

    def __init__(self, history):
        self._items = history._items
        self.dirty = False

    def add(self, url, title):
        pass

    def set_title(self, url, title):
        pass

    def remove(self, url):
        pass

    def remove_host(self, host):
        pass

    def flush(self):
        pass
