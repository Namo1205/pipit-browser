"""Read bookmarks and history that other browsers keep on this computer.

Their files are only read. Passwords are not touched: those files are
encrypted, and the browser itself has to export them.
"""

import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from . import paths
from .address import host_of
from .history import LIMIT

_CHROMIUM = (
    ("Chrome", ".config/google-chrome"),
    ("Chromium", ".config/chromium"),
    ("Chromium", "snap/chromium/common/chromium"),
    ("Chromium", ".var/app/org.chromium.Chromium/config/chromium"),
    ("Chrome", ".var/app/com.google.Chrome/config/google-chrome"),
    ("Brave", ".config/BraveSoftware/Brave-Browser"),
    ("Brave", "snap/brave/current/.config/BraveSoftware/Brave-Browser"),
    ("Brave", ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser"),
    ("Edge", ".config/microsoft-edge"),
    ("Vivaldi", ".config/vivaldi"),
    ("Opera", ".config/opera"),
)
_FIREFOX = (
    ("Firefox", ".mozilla/firefox"),
    ("Firefox", ".config/mozilla/firefox"),
    ("Firefox", "snap/firefox/common/.mozilla/firefox"),
    ("Firefox", ".var/app/org.mozilla.firefox/.mozilla/firefox"),
    ("LibreWolf", ".librewolf"),
)
# Where the top folders go: the other browser's bar becomes the bar here.
_CHROMIUM_ROOTS = (("bookmark_bar", []), ("other", ["Other bookmarks"]),
                   ("synced", ["Mobile bookmarks"]))
_FIREFOX_ROOTS = (("toolbar_____", []), ("menu________", ["Bookmarks menu"]),
                  ("unfiled_____", ["Other bookmarks"]), ("mobile______", ["Mobile bookmarks"]))
_EPOCH_1601 = 11_644_473_600  # Seconds from Chromium's year 1601 to 1970


class Profile(NamedTuple):
    name: str
    folder: Path
    firefox: bool


def find(home=None):
    """Profiles that hold bookmarks or history."""
    home, found = Path(home or Path.home()), []
    for name, folder in _CHROMIUM:
        root = home / folder
        for profile in (root, root / "Default", *sorted(root.glob("Profile *"))):
            if (profile / "Bookmarks").is_file() or (profile / "History").is_file():
                extra = f" ({profile.name})" if profile.name.startswith("Profile ") else ""
                found.append(Profile(name + extra, profile, False))
    for name, folder in _FIREFOX:
        for file in sorted((home / folder).glob("*/places.sqlite")):
            found.append(Profile(name, file.parent, True))
    names = [p.name for p in found]
    return [p._replace(name=f"{p.name} ({p.folder.name})")
            if names.count(p.name) > 1 and p.firefox else p for p in found]


def read(profile):
    """(bookmarks, history), shaped like Pipit's own. May take a second."""
    if profile.firefox:
        rows = _query(profile.folder / "places.sqlite", (
            "SELECT b.id, b.parent, b.type, b.guid, b.title, p.url FROM moz_bookmarks b "
            "LEFT JOIN moz_places p ON b.fk = p.id ORDER BY b.position",
            "SELECT url, title, last_visit_date / 1000000 FROM moz_places "
            f"WHERE last_visit_date > 0 AND hidden = 0 ORDER BY 3 DESC LIMIT {LIMIT}"))
        bookmarks = _firefox_bookmarks(rows[0])
        history = rows[1]
    else:
        bookmarks = _chromium_bookmarks(profile.folder / "Bookmarks")
        history = _query(profile.folder / "History", (
            f"SELECT url, title, last_visit_time / 1000000 - {_EPOCH_1601} FROM urls "
            f"WHERE last_visit_time > 0 AND hidden = 0 ORDER BY 3 DESC LIMIT {LIMIT}",))[0]
    return ([b for b in bookmarks if b["url"].startswith(("http://", "https://"))],
            [{"url": u, "title": t or u, "time": when} for u, t, when in history])


def icons(profile, urls):
    """{address: PNG data} for the sites of `urls`, as far as the browser has them."""
    hosts = {host_of(url) for url in urls}
    if profile.firefox:
        file, question = "favicons.sqlite", (
            "SELECT p.page_url, i.data FROM moz_pages_w_icons p "
            "JOIN moz_icons_to_pages l ON l.page_id = p.id JOIN moz_icons i ON i.id = l.icon_id "
            "WHERE wanted(p.page_url) AND i.width BETWEEN 16 AND 256 ORDER BY abs(i.width - 32)")
    else:
        file, question = "Favicons", (
            "SELECT m.page_url, b.image_data FROM icon_mapping m "
            "JOIN favicon_bitmaps b ON b.icon_id = m.icon_id "
            "WHERE wanted(m.page_url) AND b.width BETWEEN 16 AND 256 "
            "ORDER BY abs(b.width - 32)")
    best = {}
    rows, = _query(profile.folder / file, (question,), lambda url: host_of(url) in hosts)
    for url, data in rows:
        if isinstance(data, bytes):
            best.setdefault(host_of(url), (url, data))
    return dict(best.values())


def _firefox_bookmarks(rows):
    inside = {}
    for number, parent, kind, guid, title, url in rows:
        inside.setdefault(parent, []).append((number, kind, guid, title, url))
    found = []

    def walk(number, folder):
        for child, kind, _guid, title, url in inside.get(number, ()):
            if kind == 1 and url:
                found.append({"url": url, "title": title or url, "folder": folder})
            elif kind == 2:
                walk(child, [*folder, title or "Folder"])

    roots = {guid: number for number, _parent, _kind, guid, _title, _url in rows}
    for guid, folder in _FIREFOX_ROOTS:
        if guid in roots:
            walk(roots[guid], folder)
    return found


def _chromium_bookmarks(file):
    found = []

    def walk(node, folder):
        for child in node.get("children") or ():
            if child.get("type") == "folder":
                walk(child, [*folder, str(child.get("name") or "Folder")])
            elif isinstance(child.get("url"), str):
                found.append({"url": child["url"], "folder": folder,
                              "title": str(child.get("name") or child["url"])})

    if file.is_file():
        roots = json.loads(file.read_text(encoding="utf-8"))["roots"]
        for name, folder in _CHROMIUM_ROOTS:
            if isinstance(roots.get(name), dict):
                walk(roots[name], folder)
    return found


def _query(file, questions, wanted=None):
    """Ask a private copy, because a running browser locks its own file."""
    if not file.is_file():
        return [[] for _ in questions]
    cache = paths.ensure(paths.cache_dir())
    with tempfile.TemporaryDirectory(prefix="import", dir=cache) as folder:
        copy = Path(folder) / "copy.sqlite"
        shutil.copyfile(file, copy)
        log = file.with_name(file.name + "-wal")  # The most recent changes
        if log.is_file():
            shutil.copyfile(log, copy.with_name(copy.name + "-wal"))
        with closing(sqlite3.connect(copy)) as database:
            if wanted:
                database.create_function("wanted", 1, wanted)
            return [database.execute(question).fetchall() for question in questions]
