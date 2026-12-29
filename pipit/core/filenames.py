"""Safe names for downloaded files."""

import os
import re
import unicodedata


def sanitise(name):
    """Remove path parts, control and direction-changing characters."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = re.sub(r"\s+", " ", name).strip().lstrip(".").strip()
    if not name:
        return "download"
    stem, extension = split(name)
    room = 200 - len(extension.encode())
    return stem.encode()[:room].decode(errors="ignore") + extension


def split(name):
    """Split off the extension, keeping pairs such as `.tar.gz` together."""
    stem, extension = os.path.splitext(name)
    if stem.lower().endswith(".tar"):
        stem, extension = stem[:-4], stem[-4:] + extension
    if len(extension.encode()) > 20:
        return name, ""
    return stem, extension


def unique(folder, name, taken=()):
    """Path in `folder` that neither exists nor appears in `taken`."""
    name = sanitise(name)
    stem, extension = split(name)
    path, number = os.path.join(folder, name), 0
    while os.path.lexists(path) or path in taken:
        number += 1
        path = os.path.join(folder, f"{stem} ({number}){extension}")
    return path
