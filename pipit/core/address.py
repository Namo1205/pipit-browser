"""Decide whether address-bar text is a URL or a search."""

import ipaddress
import re
from pathlib import Path
from urllib.parse import quote, quote_plus, unquote, urlsplit

_HOST = re.compile(r"^(\[[0-9a-fA-F:.]+\]|[^\s/?#:@\[\]]+)(?::(\d{1,5}))?(?=[/?#]|$)")
_LABEL = re.compile(r"^(?!-)[\w-]{1,63}(?<!-)$")
# Parts that only tell a site where a visitor came from
_TRACKING = re.compile(
    r"^(utm_\w+|mtm_\w+|pk_(campaign|kwd|source|medium)|fbclid|gclid|gclsrc|dclid|gbraid|wbraid|"
    r"msclkid|yclid|twclid|ttclid|igshid|igsh|mc_[ce]id|mkt_tok|_hsenc|_hsmi|vero_(id|conv)|"
    r"oly_(anon|enc)_id|li_fat_id|rb_clickid|s_cid|srsltid|wickedid|ref_src|ref_url|__s)$")
_SHARED_BY = {"youtu.be": ("si",), "youtube.com": ("si", "pp", "feature"),
              "open.spotify.com": ("si",), "x.com": ("s", "t"), "twitter.com": ("s", "t")}
_FILES = re.compile(r"[^.]\.(pdf|txt|png|jpe?g|gif|webp|avif|svg|mp4|webm|mp3|ogg)$", re.IGNORECASE)


def resolve(text, search_url):
    """Return the URL to open. `search_url` contains `{query}`."""
    text = text.strip()
    if not text:
        return ""
    if text == "about:blank" or re.match(r"^view-source:https?://\S+$", text):
        return text
    if re.match(r"^(https?|file)://\S", text, re.IGNORECASE):
        return text.replace(" ", "%20")
    if text.startswith("/") and Path(text).exists():
        return "file://" + quote(text)
    if not re.search(r"\s", text):
        scheme = _guess_scheme(text)
        if scheme:
            return scheme + text
    return search(text, search_url)


def looks_like_address(text):
    """Would this open as a page, and not as a search?"""
    return bool(text) and not re.search(r"\s", text) and bool(
        re.match(r"^(https?|file)://\S", text, re.IGNORECASE) or _guess_scheme(text))


def _guess_scheme(text):
    match = _HOST.match(text)
    if not match:
        return None
    host, port = match.group(1), match.group(2)
    if port and int(port) > 65535:
        return None
    try:
        ipaddress.ip_address(host.strip("[]"))
        return "http://"
    except ValueError:
        pass
    name = host.rstrip(".").lower()
    labels = name.split(".")
    if not all(_LABEL.match(label) for label in labels):
        return None
    if name == "localhost" or labels[-1] in ("localhost", "local"):
        return "http://" if len(labels) > 1 or name == "localhost" else None
    if len(labels) == 1:
        return "http://" if port else None
    ending = labels[-1]
    if ending.startswith("xn--") or (len(ending) >= 2 and ending.isalpha()):
        return "https://"
    return None


def host_of(uri):
    """Lower-case host of a web URL, or an empty string."""
    try:
        parts = urlsplit((uri or "").removeprefix("blob:"))  # Made by a page of that site
        return (parts.hostname or "") if parts.scheme in ("http", "https") else ""
    except ValueError:
        return ""


def place_of(uri):
    """Whose permissions count for a page: its host, with the port unless it is the usual one
    for encrypted pages. "example.org:8443" may belong to somebody else than "example.org"."""
    host = host_of(uri)
    if not host:
        return ""
    parts = urlsplit(uri.removeprefix("blob:"))
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return ""
    if port == 443 and parts.scheme == "https":
        return host
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def host_in(place):
    """The host of what `place_of` returned."""
    match = re.match(r"^(?:\[(.+)\]|([^:]+)):\d+$", place)
    return (match.group(1) or match.group(2)) if match else place


def same_site(one, other):
    """Do two addresses share scheme, host and port? A page can only change the rest itself."""
    try:
        a, b = urlsplit(one), urlsplit(other)
    except ValueError:
        return False
    return one == other or bool(a.netloc) and (a.scheme, a.netloc) == (b.scheme, b.netloc)


def name_of(uri):
    """What to call a page without a title: its file, its site or the address itself."""
    try:
        file = unquote(urlsplit(uri).path.rpartition("/")[2])
    except ValueError:
        file = ""
    return file if _FILES.search(file) else host_of(uri) or uri


def search(text, search_url):
    return search_url.replace("{query}", quote_plus(" ".join(text.split())))


def without_tracking(uri):
    """The same address without the parts that say who shared it or where it was found."""
    try:
        parts = urlsplit(uri)
    except ValueError:
        return uri
    if parts.scheme not in ("http", "https") or not parts.query:
        return uri
    here = _SHARED_BY.get((parts.hostname or "").removeprefix("www.").removeprefix("m."), ())
    kept = [part for part in parts.query.split("&")
            if not _TRACKING.match(part.partition("=")[0].lower())
            and part.partition("=")[0] not in here]
    return parts._replace(query="&".join(kept)).geturl()


def translated(uri, language):
    """Google's translated copy of a page."""
    return ("https://translate.google.com/translate?sl=auto&tl="
            + quote(language or "en") + "&u=" + quote(uri, safe=""))


def is_insecure(uri):
    """True for plain HTTP, except to this computer."""
    if not (uri or "").lower().startswith("http://"):
        return False
    return host_of(uri) not in ("localhost", "127.0.0.1", "::1")


def needs_encryption(uri):
    """True for plain HTTP to the internet. Home-network devices are exempt."""
    if not is_insecure(uri):
        return False
    return not is_at_home(host_of(uri))


def is_at_home(host):
    """Is this a device in the user's own network, such as a router?"""
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return "." not in host or host.endswith((".local", ".localhost", ".home.arpa", ".lan"))


def encrypted(uri):
    """The https:// form of an http:// address."""
    parts = urlsplit(uri)
    netloc = parts.netloc[:-3] if parts.netloc.endswith(":80") else parts.netloc
    return parts._replace(scheme="https", netloc=netloc).geturl()
