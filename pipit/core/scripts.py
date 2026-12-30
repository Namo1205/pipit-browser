"""The user's own scripts and styles for web pages.

Each is {"name", "kind", "sites", "code", "on"}, where the kind is "script" or
"style" and the sites are patterns such as `https://*.example.org/*`.
"""

import re

from . import paths, storage

KINDS = ("script", "style")
EVERYWHERE = "*"
MOST = 500_000  # Characters in one script
_HEADER = re.compile(r"==User(?:Script|Style)==(.*?)==/User(?:Script|Style)==", re.DOTALL)
_DOCUMENT = re.compile(r"@-moz-document\s+([^{]+)\{")
_PLACE = re.compile(r"""(domain|url-prefix|url)\(\s*["']?([^"')]+?)["']?\s*\)""")
_LINE = re.compile(r"^[\s/*]*@([\w-]+)[ \t]+(.+?)\s*$", re.MULTILINE)


def _unwrap(code):
    """(sites, css) of a style whose rules are wrapped in the sites they are for."""
    sites, css, place = [], [], 0
    while match := _DOCUMENT.search(code, place):
        css.append(code[place:match.start()])
        depth, end = 1, match.end()
        while end < len(code) and depth:
            depth += {"{": 1, "}": -1}.get(code[end], 0)
            end += 1
        css.append(code[match.end():end - 1])
        place = end
        for kind, text in _PLACE.findall(match.group(1)):
            whole = text if text.count("/") > 2 else text + "/"
            sites.append(whole + "*" if kind == "url-prefix" else text)
    return sites, "".join([*css, code[place:]])


def plain_css(code):
    """A style without the lines that WebKit does not know."""
    return _unwrap(code)[1]


def about(code):
    """What a script says about itself: {"name", "sites", "grant", "run-at"}."""
    header = _HEADER.search(code)
    found = {}
    for key, value in _LINE.findall(header.group(1)) if header else ():
        found.setdefault(key, []).append(value)
    sites = [pattern(text) for text in (
        *found.get("match", ()), *found.get("include", ()), *_unwrap(code)[0])]
    return {"name": found.get("name", [""])[0][:80], "sites": [s for s in sites if s],
            "grant": [g for g in found.get("grant", ()) if g != "none"],
            "run-at": found.get("run-at", [""])[0]}


def pattern(text):
    """One in WebKit's form for what a user or script wrote, or '' if it is unusable."""
    text = text.strip()
    if text in ("*", "*://*/*", "<all_urls>", "http*://*", "http*://*/*"):
        return EVERYWHERE
    match = re.match(r"^(\*|https?|http\*)://(\*|(?:\*\.)?[\w.-]+)(/\S*)?$", text)
    if match:
        scheme, host, path = match.groups()
        return f"{'*' if '*' in scheme else scheme}://{host}{path or '/*'}"
    if re.match(r"^(\*\.)?[\w-]+(\.[\w-]+)+$", text):  # Just a site
        return f"*://{text if text.startswith('*.') else '*.' + text}/*"
    return ""


def shown(text):
    """A pattern as the user would write it."""
    if text == EVERYWHERE:
        return text
    short = text.removeprefix("*://").removesuffix("/*")
    return short.removeprefix("*.") if text.startswith("*://*.") and "/" not in short else text


class Scripts:
    def __init__(self, path=None):
        self.path = path or paths.data_dir() / "scripts.json"
        self._items = []
        for item in storage.load(self.path, []):
            if isinstance(item, dict) and item.get("kind") in KINDS \
                    and isinstance(item.get("code"), str):
                self._items.append(self._clean(item))

    @staticmethod
    def _clean(item):
        sites = [pattern(s) for s in item.get("sites") or () if isinstance(s, str)]
        return {"name": str(item.get("name") or "Without a name")[:80], "kind": item["kind"],
                "sites": [s for s in sites if s], "code": item["code"][:MOST],
                "on": item.get("on") is not False}

    def all(self):
        return [dict(item) for item in self._items]

    def put(self, item, place=None):
        """Add one, or replace the one at `place`. The name and sites may come from the code."""
        said = about(item["code"])
        item = self._clean({**item, "name": item.get("name") or said["name"],
                            "sites": item.get("sites") or said["sites"]})
        if place is None:
            self._items.append(item)
        else:
            self._items[place] = item
        storage.save(self.path, self._items)
        return dict(item)

    def remove(self, place):
        del self._items[place]
        storage.save(self.path, self._items)
