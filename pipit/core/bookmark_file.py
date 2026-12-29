"""Read and write the bookmark HTML file that other browsers use."""

import html
from html.parser import HTMLParser

from .bookmarks import tree


class _Reader(HTMLParser):
    """Folders are <H3>name</H3> followed by a <DL> with their contents."""

    def __init__(self):
        super().__init__()
        self.items, self._url, self._text = [], None, ""
        self._heading = None   # Name of the folder whose <DL> comes next
        self._open = []        # One entry per <DL>: a folder name, or "" for none
        self._is_bar = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self._url, self._text = attrs.get("href") or "", ""
        elif tag == "h3":
            self._text = ""
            self._is_bar = attrs.get("personal_toolbar_folder", "").lower() == "true"
        elif tag == "dl":
            self._open.append(self._heading or "")
            self._heading = None

    def handle_data(self, data):
        self._text += data

    def handle_endtag(self, tag):
        if tag == "a" and self._url is not None:
            if self._url.startswith(("http://", "https://")):
                self.items.append({"url": self._url, "title": self._text.strip() or self._url,
                                   "folder": [name for name in self._open if name]})
            self._url = None
        elif tag == "h3":
            self._heading = "" if self._is_bar else self._text.strip()
        elif tag == "dl" and self._open:
            self._open.pop()


def read(text):
    reader = _Reader()
    reader.feed(text)
    reader.close()
    return reader.items


def _lines(items, folder, indent):
    for entry in tree(items, folder):
        if isinstance(entry, tuple):
            yield f"{indent}<DT><H3>{html.escape(entry[0])}</H3>"
            yield f"{indent}<DL><p>"
            yield from _lines(entry[1], (*folder, entry[0]), indent + "    ")
            yield f"{indent}</DL><p>"
        else:
            yield (f'{indent}<DT><A HREF="{html.escape(entry["url"])}">'
                   f'{html.escape(entry["title"])}</A>')


def write(items):
    return "\n".join(["<!DOCTYPE NETSCAPE-Bookmark-file-1>",
                      '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
                      "<TITLE>Bookmarks</TITLE>", "<H1>Bookmarks</H1>", "<DL><p>",
                      *_lines(items, (), "    "), "</DL><p>", ""])
