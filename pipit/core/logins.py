"""Rules for saved logins: which site they belong to, and reading exports."""

import csv
import io
import secrets
import string
from typing import NamedTuple
from urllib.parse import urlsplit

_LOOPBACK = ("localhost", "127.0.0.1", "::1")
_SYMBOLS = "-_.!@#%+="
_AMBIGUOUS = "Il1O0"
LENGTH = 20


_SIGN_IN_NAMES = ("accounts", "account", "login", "signin", "auth", "sso", "id")


def is_sign_in_host(host):
    """Is this address only for signing in, as accounts.google.com is?"""
    first, _, rest = host.partition(".")
    return first in _SIGN_IN_NAMES and "." in rest


def asks_another_site(uri):
    """Does a site send its visitors here to sign in, as with "Sign in with Google"?"""
    try:
        parts = urlsplit(uri)
        host = parts.hostname or ""
    except ValueError:
        return False
    path, query = parts.path.lower(), parts.query.lower()
    if any(word in path for word in ("logout", "signout", "sign-out", "log-out", "sign_out")):
        return False
    if "prompt=none" in query:  # Only looks whether somebody is signed in already.
        return False
    return (is_sign_in_host(host) or "/oauth" in path
            or any(name in f"&{query}" for name in ("&client_id=", "&samlrequest=")))


class Key(NamedTuple):
    origin: str
    username: str


def origin_of(uri):
    """`https://host[:port]`, or "" where passwords are neither saved nor filled.

    Only encrypted sites count, and this computer itself for developers.
    """
    try:
        parts = urlsplit(uri)
        host, port = (parts.hostname or "").rstrip("."), parts.port
        if not host.isascii():
            host = host.encode("idna").decode()
    except ValueError:  # Includes UnicodeError.
        return ""
    if not host or parts.scheme != "https" and not (
            parts.scheme == "http" and host in _LOOPBACK):
        return ""
    if ":" in host:
        host = f"[{host}]"
    usual = 443 if parts.scheme == "https" else 80
    return f"{parts.scheme}://{host}" + (f":{port}" if port and port != usual else "")


def new_password(length=LENGTH):
    """A random password with every kind of character sites ask for."""
    kinds = [[c for c in kind if c not in _AMBIGUOUS] for kind in (
        string.ascii_lowercase, string.ascii_uppercase, string.digits, _SYMBOLS)]
    everything = [c for kind in kinds for c in kind]
    while True:
        password = "".join(secrets.choice(everything) for _ in range(length))
        if all(any(c in kind for c in password) for kind in kinds):
            return password


def write_export(passwords):
    """{Key: password} as the CSV file that browsers import."""
    file = io.StringIO()
    rows = csv.writer(file)
    rows.writerow(("name", "url", "username", "password"))
    for key in sorted(passwords):
        rows.writerow((urlsplit(key.origin).hostname, key.origin + "/", key.username,
                       passwords[key]))
    return file.getvalue()


def read_export(text):
    """Read the CSV file other browsers export: ({Key: password}, skipped).

    Raises ValueError if it is some other file.
    """
    rows = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""))
    try:
        names = [name.strip().lower() for name in next(rows, [])]
        columns = [names.index(name) for name in ("url", "username", "password")]
        found, skipped = {}, 0
        for row in rows:
            if not row:
                continue
            url, username, password = (
                row[c] if c < len(row) else "" for c in columns)
            origin = origin_of(url)
            if not origin and url.lower().startswith("http://"):
                origin = origin_of("https" + url[4:])  # Only ever filled when encrypted.
            if origin and password:
                found[Key(origin, username)] = password
            else:
                skipped += 1
        return found, skipped
    except (ValueError, csv.Error):
        raise ValueError("This is not a password file exported by a browser.") from None
