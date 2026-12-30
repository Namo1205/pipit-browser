"""Pages kept as apps: a starter in the system's menu for each."""

import configparser
import hashlib
import os
import re
from pathlib import Path

from . import paths

PREFIX = "io.github.Namo1205.Pipit.App."


def _folder():
    base = os.environ.get("XDG_DATA_HOME", "")
    root = Path(base) if os.path.isabs(base) else Path.home() / ".local/share"
    return root / "applications"


def app_id(uri, profile=""):
    """The same page of the same profile is always the same app."""
    return PREFIX + "a" + hashlib.sha256(f"{profile} {uri}".encode()).hexdigest()[:12]


def _line(text):
    """One line without anything that has a meaning in a desktop file."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split()).replace(
        "\\", "\\\\")


def _argument(uri):
    """An address inside the double quotes of an Exec line."""
    uri = re.sub(r'["`$\\\s]', lambda m: f"%{ord(m.group()):02X}", uri)
    return uri.replace("%", "%%")


def create(name, uri, picture, profile="", program="pipit-browser"):
    """Write the starter and return its id. `picture` is the content of a PNG, or None."""
    if not uri.startswith(("https://", "http://")):
        raise ValueError("Only web pages can be apps.")
    identity = app_id(uri, profile)
    icon = "io.github.Namo1205.Pipit"
    if picture:
        file = paths.ensure(paths.data_dir() / "apps") / f"{identity}.png"
        file.write_bytes(picture)
        icon = str(file)
    arguments = f'"--app={_argument(uri)}"' + (f" --profile-id={profile}" if profile else "")
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{identity}.desktop").write_text(
        "[Desktop Entry]\nType=Application\n"
        f"Name={_line(name)[:60] or 'Page'}\nExec={program} {arguments}\nIcon={_line(icon)}\n"
        f"StartupWMClass={identity}\nStartupNotify=true\nTerminal=false\n"
        "Categories=Network;\nX-Pipit-App=true\n", encoding="utf-8")
    return identity


def find(uri, profile=""):
    """The starter's file for this page, or None."""
    file = _folder() / f"{app_id(uri, profile)}.desktop"
    return file if file.exists() else None


def all_of(profile=""):
    """[(name, address)] of the apps of a profile, sorted by name."""
    found = []
    for file in _folder().glob(f"{PREFIX}*.desktop"):
        try:
            line = re.search(r'^Exec=\S+ "--app=([^"]*)"(?: --profile-id=(\w+))?$',
                             file.read_text(encoding="utf-8"), re.MULTILINE)
        except (OSError, UnicodeDecodeError):
            continue
        if line and (line.group(2) or "") == profile:
            found.append((name_of(file.stem), line.group(1).replace("%%", "%")))
    return sorted(found, key=lambda app: app[0].lower())


def name_of(identity):
    """The name in the system's menu, which the user may have chosen."""
    reader = configparser.RawConfigParser(strict=False)
    reader.optionxform = str
    try:
        reader.read(_folder() / f"{identity}.desktop", encoding="utf-8")
        return reader.get("Desktop Entry", "Name").replace("\\\\", "\\")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return ""


def remove(uri, profile=""):
    identity = app_id(uri, profile)
    (_folder() / f"{identity}.desktop").unlink(missing_ok=True)
    (paths.data_dir() / "apps" / f"{identity}.png").unlink(missing_ok=True)
