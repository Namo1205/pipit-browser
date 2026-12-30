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


PROGRAMS = frozenset((  # Packages, scripts, programs of Windows, and pages that can run scripts
    "deb udeb rpm run bin out elf appimage snap flatpakref flatpakrepo flatpak iso iso9660 img "
    "fd qd sqsh remmina oxt apk desktop service "
    "sh bash zsh csh ksh fish py pyc pyw pyz pl rb php lua tcl jar jnlp js mjs "
    "exe msi msix bat cmd com ps1 vbs vbe wsf hta scr pif msp chm hlp gadget inf cpl lnk url reg "
    "html htm xhtml xht shtml mhtml mht svg").split())


def is_program(name):
    """Could opening this file change the computer?"""
    return os.path.splitext(name)[1][1:].lower() in PROGRAMS


def kind(name):
    """The ending of a file that may open by itself, such as "pdf". Empty for programs."""
    ending = os.path.splitext(name)[1][1:].lower()
    return ending if ending.isalnum() and len(ending) <= 10 and not is_program(name) else ""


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
