"""The list of profiles: who uses this browser, or for what.

Each is {"id", "name", "colour", "keyring"}. The first one has the id "" and
cannot be removed. Everything else about a profile is in its own folders.
"""

import re
import secrets
import shutil

from . import paths, storage

COLOURS = 6  # Number of tints in style.css
FIRST_KEYRING = "Pipit passwords"
NAME_LENGTH = 30
GUEST = "guest"  # Folder of a guest window, deleted when it closes
PLACES = (paths.config_dir, paths.data_dir, paths.cache_dir)


def _clean(name):
    return " ".join(str(name).split())[:NAME_LENGTH]


class Profiles:
    def __init__(self, path=None):
        self.path = path or paths.config_dir() / "profiles.json"
        stored = storage.load(self.path, {})
        self._items = [{"id": "", "name": "Personal", "colour": 0, "keyring": FIRST_KEYRING}]
        for item in stored.get("profiles") or ():
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            about = {"id": item["id"], "name": _clean(item.get("name") or "Profile"),
                     "colour": item["colour"] % COLOURS
                     if isinstance(item.get("colour"), int) else 0,
                     "keyring": str(item.get("keyring") or FIRST_KEYRING)}
            if not about["id"]:
                self._items[0].update(name=about["name"], colour=about["colour"])
            elif re.fullmatch("[0-9a-f]{8}", about["id"]):  # It becomes a folder name.
                self._items.append(about)
        self._removed = [i for i in stored.get("removed") or ()
                         if isinstance(i, str) and re.fullmatch("[0-9a-f]{8}", i)]
        self._last = stored.get("last")

    def all(self):
        return [dict(item) for item in self._items]

    def get(self, profile_id):
        """One profile, or None."""
        return next((dict(i) for i in self._items if i["id"] == profile_id), None)

    def named(self, name):
        return next((dict(i) for i in self._items if i["name"].lower() == name.lower()), None)

    @property
    def last(self):
        """The id of the profile used most recently."""
        return self._last if self.get(self._last) else ""

    @last.setter
    def last(self, profile_id):
        if profile_id != self.last:
            self._last = profile_id
            self._save()

    def problem(self, name, profile_id=None):
        """Why this name cannot be used, or nothing."""
        if not _clean(name):
            return "Type a name first."
        other = self.named(_clean(name))
        return "Another profile has this name." if other and other["id"] != profile_id else ""

    def add(self, name, colour):
        new = {"id": secrets.token_hex(4), "name": _clean(name), "colour": colour % COLOURS}
        # Named once: a new name for the profile must not lose its passwords.
        new["keyring"] = f"{FIRST_KEYRING} for {new['name']} ({new['id']})"
        self._items.append(new)
        self._save()
        return dict(new)

    def change(self, profile_id, name, colour):
        for item in self._items:
            if item["id"] == profile_id:
                item.update(name=_clean(name), colour=colour % COLOURS)
        self._save()

    def remove(self, profile_id):
        """Forget a profile and delete its files. The first one stays."""
        if not profile_id or not self.get(profile_id):
            return
        self._items = [i for i in self._items if i["id"] != profile_id]
        self._removed.append(profile_id)
        self._save()
        for place in PLACES:  # The empty folders go at the next start.
            storage.delete_files(place(profile_id))

    @staticmethod
    def forget_guest():
        for place in PLACES:
            shutil.rmtree(place(GUEST), ignore_errors=True)

    def sweep(self):
        """At the start: delete what a removed profile still wrote while it closed."""
        self.forget_guest()
        for profile_id in self._removed:
            for place in PLACES:
                shutil.rmtree(place(profile_id), ignore_errors=True)
        if self._removed:
            self._removed = []
            self._save()

    def _save(self):
        storage.save(self.path, {"profiles": self._items, "removed": self._removed,
                                 "last": self.last})
