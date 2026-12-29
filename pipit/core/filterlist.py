"""Translate Adblock Plus lists, such as EasyList, into WebKit filter rules.

WebKit runs these rules inside the engine. Anything it cannot express is left
out: a missed ad is better than a broken page.
"""

import re

_DOMAIN_RULE = re.compile(r"^\|\|([a-z0-9][a-z0-9.-]*\.[a-z0-9-]+)\^$")
_COSMETIC = re.compile(r"^([^#/|@]*)(#@#|##)(.+)$")
_PSEUDO = re.compile(r":+([a-z-]+)")
_ALLOWED_PSEUDO = {
    "not", "has", "is", "first-child", "last-child", "only-child", "nth-child", "empty",
    "first-of-type", "last-of-type", "nth-of-type", "nth-last-child", "nth-last-of-type",
    "before", "after", "root", "checked", "hover", "focus",
}
_TYPES = {
    "script": "script", "image": "image", "stylesheet": "style-sheet", "font": "font",
    "media": "media", "xmlhttprequest": "fetch", "websocket": "websocket", "ping": "ping",
    "other": "other",
}
_START = r"^[^:]+://+([^:/]+\.)?"
_SELECTORS_PER_RULE = 100


class Rules:
    """Collects rules from any number of lists. `result()` returns them all."""

    def __init__(self):
        self.domains = set()        # Blocked when loaded by another site
        self._exempt = set()
        self._block, self._allow = [], []
        self._generic, self._by_site = {}, {}
        self._unhide = {}           # selector -> domains where it must stay visible
        self._no_generic = []

    def add_list(self, text):
        for line in text.splitlines():
            line = line.strip()
            if not line or line[0] in "![" or not line.isascii():
                continue
            cosmetic = _COSMETIC.match(line)
            if cosmetic:
                self._add_cosmetic(*cosmetic.groups())
            elif "#?#" not in line and "#$#" not in line and "#%#" not in line:
                self._add_network(line)

    # Hiding parts of a page

    def _add_cosmetic(self, sites, kind, selector):
        if any(p not in _ALLOWED_PSEUDO for p in _PSEUDO.findall(_unquoted(selector))):
            return
        if "{" in selector or "\\" in selector or "+js" in selector or selector.startswith("^"):
            return
        names = [s.strip().lower() for s in sites.split(",") if s.strip()]
        if any("*" in name for name in names):
            names = [n for n in names if "*" not in n]
            if not names:
                return
        only = tuple(sorted(n for n in names if not n.startswith("~")))
        other = {n[1:] for n in names if n.startswith("~")}
        if kind == "#@#":
            self._unhide.setdefault(selector, set()).update(only)
        elif only:
            for name in only:
                self._by_site.setdefault(name, set()).add(selector)
        else:
            self._generic.setdefault(selector, set()).update(other)

    # Blocking requests

    def _add_network(self, line):
        allow = line.startswith("@@")
        pattern, _, options = line[2 * allow:].partition("$")
        if pattern.startswith("/") and pattern.endswith("/") and len(pattern) > 1:
            return  # A regular expression in a dialect WebKit lacks.
        trigger = {}
        names = [o for o in options.split(",") if o]
        plain = _DOMAIN_RULE.match(pattern)
        if plain and not allow and set(names) <= {"third-party"}:
            self.domains.add(plain.group(1))
            return
        types, without = set(), set()
        for name in names:
            if name in ("third-party", "~third-party"):
                trigger["load-type"] = ["first-party" if name[0] == "~" else "third-party"]
            elif name in _TYPES:
                types.add(_TYPES[name])
            elif name[0] == "~" and name[1:] in _TYPES:
                without.add(_TYPES[name[1:]])
            elif name in ("subdocument", "~subdocument"):
                if name[0] != "~":
                    types.add("subdocument")
            elif name.startswith("domain="):
                if not _add_sites(trigger, name[7:].split("|")):
                    return
            elif allow and name in ("generichide", "elemhide", "ghide", "ehide"):
                self._no_generic.append(_regex(pattern))
                return
            else:
                return
        regex = _regex(pattern)
        if not regex or (regex == ".*" and "if-domain" not in trigger):
            return
        trigger["url-filter"] = regex
        frames = "subdocument" in types
        types.discard("subdocument")
        target = self._allow if allow else self._block
        if types or not frames:
            # Never match pages the user opens, only what pages load.
            chosen = types or set(_TYPES.values()) - without
            target.append({**trigger, "resource-type": sorted(chosen)})
        if frames or not types:
            target.append({**trigger, "resource-type": ["document"],
                           "load-context": ["child-frame"]})

    def result(self):
        rules = [_rule({"url-filter": _START + re.escape(d) + "[:/]",
                        "load-type": ["third-party"]}, "block")
                 for d in _without_subdomains(self.domains)]
        rules += [_rule(trigger, "block") for trigger in self._block]
        rules += [_rule(trigger, "ignore-previous-rules") for trigger in self._allow]
        # Hiding comes later so that the exceptions above do not cancel it.
        shared, limited = [], []
        for selector, other in sorted(self._generic.items()):
            other = other | self._unhide.get(selector, set())
            (limited if other else shared).append((selector, other))
        for start in range(0, len(shared), _SELECTORS_PER_RULE):
            part = shared[start:start + _SELECTORS_PER_RULE]
            rules.append(_hide(", ".join(s for s, _ in part), {}))
        for selector, other in limited:
            rules.append(_hide(selector, {"unless-domain": _stars(other)}))
        rules += [_rule({"url-filter": regex, "resource-type": ["document"]},
                        "ignore-previous-rules") for regex in self._no_generic if regex]
        for site, selectors in sorted(self._by_site.items()):
            kept = sorted(s for s in selectors if site not in self._unhide.get(s, ()))
            if kept:
                rules.append(_hide(", ".join(kept), {"if-domain": _stars([site])}))
        return rules


def _unquoted(selector):
    return re.sub(r"\"[^\"]*\"|'[^']*'|\[[^\]]*\]", "", selector)


def _stars(domains):
    return sorted("*" + d for d in domains)


def _rule(trigger, action):
    return {"trigger": trigger, "action": {"type": action}}


def _hide(selector, extra):
    return {"trigger": {"url-filter": ".*", **extra},
            "action": {"type": "css-display-none", "selector": selector}}


def _add_sites(trigger, names):
    names = [n.lower() for n in names if "*" not in n and "/" not in n]
    only = [n for n in names if not n.startswith("~")]
    other = [n[1:] for n in names if n.startswith("~")]
    if only:
        trigger["if-domain"] = _stars(only)
    elif other:
        trigger["unless-domain"] = _stars(other)
    return bool(only or other)


def _regex(pattern):
    """WebKit's small regular-expression dialect for one address pattern."""
    start = end = ""
    if pattern.startswith("||"):
        start, pattern = _START, pattern[2:]
    elif pattern.startswith("|"):
        start, pattern = "^", pattern[1:]
    if pattern.endswith("|"):
        end, pattern = "$", pattern[:-1]
    if "|" in pattern:
        return None
    pattern = re.sub(r"\*+", "*", pattern)
    if not start:
        pattern = pattern.lstrip("*")
    if not end:
        pattern = pattern.rstrip("*")
    body = "".join(".*" if c == "*" else "[^a-z0-9_.%-]" if c == "^" else
                   "\\" + c if c in ".+?$(){}[]\\/" and c != "/" else c for c in pattern)
    return start + body + end or ".*"


def _without_subdomains(domains):
    for domain in sorted(domains):
        labels = domain.split(".")
        if not any(".".join(labels[i:]) in domains for i in range(1, len(labels) - 1)):
            yield domain
