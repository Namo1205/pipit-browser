"""What the address bar offers while the user types. Everything comes from this computer."""

from typing import NamedTuple

from . import address, calc

# Short words in front of a search, such as `w pipit`. The user can add others.
KEYWORDS = {
    "w": ("Wikipedia", "https://en.wikipedia.org/w/index.php?search=%s"),
    "yt": ("YouTube", "https://www.youtube.com/results?search_query=%s"),
    "g": ("Google", "https://www.google.com/search?q=%s"),
    "d": ("DuckDuckGo", "https://duckduckgo.com/?q=%s"),
    "map": ("Google Maps", "https://www.google.com/maps/search/%s"),
    "img": ("Google Images", "https://www.google.com/search?udm=2&q=%s"),
    "gh": ("GitHub", "https://github.com/search?q=%s"),
    "tr": ("Google Translate", "https://translate.google.com/?sl=auto&text=%s"),
}
ACTIONS = (  # Title, action of the window, and other words that lead to it
    ("Settings", "settings", "options preferences configure"),
    ("Clear data", "clear-data", "delete history cookies cache"),
    ("Clear everything and close all tabs", "clear-all", "delete panic"),
    ("New private window", "new-private", "incognito secret"),
    ("Downloads", "show-downloads", "files"),
    ("History", "show-history", "visited"),
    ("Bookmarks", "show-bookmarks", "favourites favorites"),
    ("Read later", "show-later", "reading list"),
    ("Passwords", "show-passwords", "logins"),
    ("Addresses and cards", "show-details", "autofill payment"),
    ("Memory", "show-memory", "ram task manager"),
    ("Print", "print", "paper"),
    ("Save as PDF", "save-pdf", "export"),
    ("Take a screenshot", "screenshot", "picture capture"),
    ("Translate this page", "translate", "language"),
    ("Reading view", "reading", "article"),
    ("Read this page aloud", "read-aloud", "speak voice listen"),
    ("Split view", "split", "side by side"),
    ("Mini player", "mini-player", "picture in picture video pip"),
    ("Safety check", "safety-check", "security"),
    ("Import from another browser", "import-data", "chrome firefox"),
    ("What Pipit can do", "help", "shortcuts keyboard"),
    ("Developer tools", "inspect", "console"),
)
PLACES = {  # A word in front that looks in one place only
    "@tabs": ("tab", "Look only in your open tabs"),
    "@bookmarks": ("bookmark", "Look only in your bookmarks"),
    "@history": ("history", "Look only in the pages you visited"),
    "@later": ("later", "Look only in what you want to read later"),
}
MOST = 8


class Suggestion(NamedTuple):
    kind: str      # go, search, sum, action, place, tab, bookmark, history, later or online
    title: str
    detail: str
    value: object  # An address, an action's name, a tab, or the answer of a sum


def keyword_search(text, own):
    """(name, address) if the text starts with a keyword. `own` are the user's: {word: url}."""
    word, _space, rest = text.strip().partition(" ")
    word, rest = word.lower(), rest.strip()
    if not rest:
        return None
    if word in own:
        url = own[word]
        return address.host_of(url), address.search(rest, _template(url))
    if word in KEYWORDS:
        name, url = KEYWORDS[word]
        return name, address.search(rest, _template(url))
    return None


def _template(url):
    return url.replace("{", "%7B").replace("}", "%7D").replace("%s", "{query}")


def resolve(text, search_url, own):
    """Like address.resolve, and understands keywords."""
    found = keyword_search(text, own)
    return found[1] if found else address.resolve(text, search_url)


def place_of(text):
    """(kind, the rest) if the text starts with one of PLACES, or (None, the text)."""
    word, _space, rest = text.strip().partition(" ")
    kind = PLACES.get(word.lower(), (None,))[0]
    return kind, rest.strip() if kind else text


def _matches(words, *texts):
    text = " ".join(texts).lower()
    return all(word in text for word in words)


def suggest(text, engine, search_url, own=(), tabs=(), bookmarks=(), history=(), later=(),
            site=""):
    """Up to MOST suggestions. The first is what the Enter key opens: see `usual`.

    `tabs` lists (title, address, tab); `bookmarks`, `history` and `later` list dictionaries
    with url and title. The history comes sorted, see History.find. `site` is a known one
    that the address bar has completed the text to.
    """
    text = text.strip()
    words = text.lower().split()
    if not words:
        return []
    only, rest = place_of(text)
    if only:
        return _own_things(rest.lower().split(), only, tabs, bookmarks, history, later)[:MOST + 2]
    keyword = keyword_search(text, dict(own))
    found = []
    if keyword:
        found.append(Suggestion("search", text.partition(" ")[2].strip(), f"Search {keyword[0]}",
                                keyword[1]))
    elif address.looks_like_address(text):
        found.append(Suggestion("go", text, "Open this address",
                                address.resolve(text, search_url)))
    else:
        found.append(Suggestion("search", text, f"Search with {engine}",
                                address.search(text, search_url)))
    if site:
        found.insert(0, Suggestion("go", site, "Open this address",
                                   address.resolve(site, search_url)))
    answer = calc.evaluate(text)
    if answer:
        found.insert(0 if text.startswith("=") else 1,
                     Suggestion("sum", answer, "Copy this result", answer))
    found += [Suggestion("action", title, "In Pipit", name) for title, name, more in ACTIONS
              if len(text) >= 3 and any(part.startswith(text.lower())
                                        for part in (title.lower(), *title.lower().split(),
                                                     *more.split()))][:2]
    if len(words) == 1 and text.startswith("@"):
        found = [Suggestion("place", word, detail, word + " ")
                 for word, (_kind, detail) in PLACES.items() if word.startswith(words[0])] + found
    things = _own_things(words, None, tabs, bookmarks, history, later)
    # A site whose name starts with the text is most likely what is meant.
    start = text.lower().removeprefix("https://").removeprefix("www.")
    things.sort(key=lambda s: not address.host_of(s.detail).removeprefix("www.").startswith(start))
    return (found + things)[:MOST]


def usual(found):
    """Where in these suggestions the one is that the Enter key stands for."""
    return next((n for n, item in enumerate(found) if item.kind != "place"), -1)


def _own_things(words, only, tabs, bookmarks, history, later):
    """The user's tabs and pages that match, a few of each kind, or as many of the `only` one."""
    found, seen = [], set()
    if only in (None, "tab"):
        for title, url, tab in tabs:
            if _matches(words, title, url):
                found.append(Suggestion("tab", title, url, tab))
                seen.add(url)
    for kind, items, most in (("bookmark", bookmarks, 3), ("later", later, 3),
                              ("history", history, 6)):
        if only not in (None, kind):
            continue
        count = 0
        for item in items:
            if item["url"] not in seen and _matches(words, item["title"], item["url"]):
                found.append(Suggestion(kind, item["title"], item["url"], item["url"]))
                seen.add(item["url"])
                count += 1
                if count == (MOST + 2 if only else most):
                    break
    return found


def complete(text, hosts):
    """The rest of the first known site that starts with the text, or an empty text."""
    start = text.lower()
    if len(start) < 2 or any(c in start for c in " /:?#"):
        return ""
    for host in hosts:
        for name in (host.removeprefix("www."), host):
            if name.startswith(start) and name != start:
                return name[len(start):]
    return ""
