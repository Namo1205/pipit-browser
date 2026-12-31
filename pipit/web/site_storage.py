"""Which files belong to which site, among what pages stored besides cookies.

WebKit keeps them in storage/SITE/PART. The names are scrambled, but a file "origin" in
each PART says whose it is: first the site in the address bar, then the one that stored it.
"""

import shutil

from ..core import storage
from .hardening import base_domain


def _text(data, at):
    """A text in WebKit's own format, and where it ends."""
    size, narrow = int.from_bytes(data[at:at + 4], "little"), data[at + 4]
    end = at + 5 + size
    if narrow != 1 or end > len(data):
        raise ValueError
    return data[at + 5:end].decode("ascii"), end


def site_of(origin_file):
    """The site in the address bar, or "" if the file says something else."""
    try:
        data = origin_file.read_bytes()
        _scheme, end = _text(data, 0)
        host, _end = _text(data, end)
    except (OSError, ValueError, IndexError):
        return ""
    return base_domain(host) if host else ""


def delete_others(folder, sites, running):
    """Delete all in WebKit's data `folder` except what `sites` stored.

    While WebKit is `running` the empty folders stay: it crashes if they go away.
    """
    kept = {file.parent.parent for file in folder.glob("storage/*/*/origin")
            if site_of(file) in sites} if sites else set()
    if not kept:
        _delete(folder, running)
        return
    kept.add(folder / "storage" / "salt")  # Without it WebKit does not find them again.
    for place in (*folder.iterdir(), *(folder / "storage").iterdir()):
        if place not in kept and place != folder / "storage":
            _delete(place, running)


def _delete(place, running):
    if not place.is_dir():
        place.unlink(missing_ok=True)
    elif running:
        storage.delete_files(place)
    else:
        shutil.rmtree(place, ignore_errors=True)
