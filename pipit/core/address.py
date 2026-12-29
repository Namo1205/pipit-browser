"""Decide whether address-bar text is a URL or a search."""

import ipaddress
import re
from pathlib import Path
from urllib.parse import quote, quote_plus, urlsplit

_HOST = re.compile(r"^(\[[0-9a-fA-F:.]+\]|[^\s/?#:@\[\]]+)(?::(\d{1,5}))?(?=[/?#]|$)")
_LABEL = re.compile(r"^(?!-)[\w-]{1,63}(?<!-)$")


def resolve(text, search_url):
    """Return the URL to open. `search_url` contains `{query}`."""
    text = text.strip()
    if not text:
        return ""
    if text == "about:blank":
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
        parts = urlsplit(uri or "")
        return (parts.hostname or "") if parts.scheme in ("http", "https") else ""
    except ValueError:
        return ""


def search(text, search_url):
    return search_url.replace("{query}", quote_plus(" ".join(text.split())))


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
    host = host_of(uri)
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host and not host.endswith((".local", ".localhost"))


def encrypted(uri):
    """The https:// form of an http:// address."""
    parts = urlsplit(uri)
    netloc = parts.netloc[:-3] if parts.netloc.endswith(":80") else parts.netloc
    return parts._replace(scheme="https", netloc=netloc).geturl()
