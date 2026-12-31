"""One profile in use: its data, its logins and its windows."""

import gc
import time
from functools import cached_property

from gi.repository import GLib

from .core import address, paths, storage
from .core.bookmarks import Bookmarks
from .core.history import History
from .core.icons import Icons
from .core.lists import DownloadLog, PutAway, ReadingList, Shortcuts
from .core.scripts import Scripts
from .core.settings import Settings
from .tabs import session
from .vault import Vault

CLOSED_WINDOWS = 5
TIDY_MS = 100
TRACES = ("history", "downloads", "logins", "cache", "sites")  # What clear_data knows


class Profile:
    def __init__(self, about, blocker, first_settings=None):
        """`first_settings` holds the shared settings; None for the first profile."""
        self.id, self.name, self.colour = about["id"], about["name"], about["colour"]
        self._config, self._data = paths.config_dir(self.id), paths.data_dir(self.id)
        self.settings = Settings(self._config / "settings.json", first_settings)
        self.history = History(self._data / "history.json")
        self.bookmarks = Bookmarks(self._data / "bookmarks.json")
        self.icons = Icons(self._data / "icons")
        self.vault = Vault(about["keyring"])
        self.windows = []         # Not the private ones; the most recently used first
        self.guest = False        # Deleted when its window closes
        self.closed_windows = []  # Their tabs, the last one at the end
        self.lost = []            # Windows from before a crash, until the user answers
        self._blocker = blocker
        self._engine = None
        self._session_path = self._data / "windows.json"
        self._saved_session = None

    @property
    def front(self):
        """Its normal window used most recently, or None."""
        return next((window for window in self.windows if not window.web_app), None)

    # Read when they are first needed

    @cached_property
    def scripts(self):
        return Scripts(self._data / "scripts.json")

    @cached_property
    def reading_list(self):
        return ReadingList(self._data / "reading.json")

    @cached_property
    def put_away(self):
        return PutAway(self._data / "groups.json")

    @cached_property
    def download_log(self):
        return DownloadLog(self._data / "downloads.json")

    @cached_property
    def shortcuts(self):
        return Shortcuts(self._data / "shortcuts.json")

    @property
    def picture_file(self):
        """The user's own picture for the start page."""
        return self._data / "start-picture.jpg"

    # The web engine

    def new_engine(self, settings, private):
        from .web.engine import Engine
        return Engine(settings, self._blocker, self._data, paths.cache_dir(self.id),
                      self.scripts, private)

    @property
    def engine(self):
        """Shared by the normal windows, so that they share logins. A private
        window makes one of its own."""
        if self._engine is None:
            self._engine = self.new_engine(self.settings, False)
        return self._engine

    # The windows from last time

    def last_session(self):
        """(descriptions of the windows, was Pipit closed properly?)"""
        old = self._data / "session.json"  # Until version 1.6.2: only a list of tabs
        if old.exists():
            tabs = storage.load(old, [])
            old.unlink(missing_ok=True)
            return ([{"tabs": tabs}] if tabs else []), True
        stored = storage.load(self._session_path, {})
        windows = stored.get("windows")
        return ([w for w in windows if isinstance(w, dict) and w.get("tabs")]
                if isinstance(windows, list) else []), stored.get("open") is not True

    def save_session(self, closing=False, keep=False):
        """Also while running, so that the tabs can be opened again after a crash.

        `keep` is for a restart, whatever the settings say.
        """
        if not self.front:
            return
        if closing and not (keep or self.settings["restore_tabs"]):
            self._session_path.unlink(missing_ok=True)
            self._saved_session = None
            return
        windows = [session.describe(window.tabs) for window in reversed(self.windows)
                   if not window.web_app]
        state = {"open": not closing, "windows": [w for w in windows if w["tabs"]]}
        if state != self._saved_session and storage.save(self._session_path, state):
            self._saved_session = state

    def window_closed(self, window):
        """Its tabs are still there."""
        about = session.describe(window.tabs)
        if not window.web_app:
            if about["tabs"]:
                self.closed_windows = [*self.closed_windows, about][-CLOSED_WINDOWS:]
            self.save_session(closing=sum(not w.web_app for w in self.windows) == 1)
        self.windows.remove(window)

    # Pages to read later, also without a connection

    def later_file(self, name):
        return self._data / "later" / f"{name}.mhtml"

    def keep_for_later(self, tab, done):
        """Add a page to the list, with a copy if it is open now."""
        from gi.repository import Gio
        item = self.reading_list.put(tab.uri, tab.title)
        if not tab.view or tab.loading:
            return
        name = item["copy"] or f"{time.time_ns():x}"
        file = self.later_file(name)
        paths.ensure(file.parent)

        def saved(view, result):
            try:
                view.save_to_file_finish(result)
                self.reading_list.mark(item, copy=name)
                done()
            except GLib.Error as error:
                print(f"pipit: this page could not be kept: {error.message}")

        from gi.repository import WebKit
        tab.view.save_to_file(Gio.File.new_for_path(str(file)), WebKit.SaveMode.MHTML,
                              None, saved)

    def kept_copy(self, uri):
        """The page to read later whose copy has this address, or None."""
        folder, _slash, name = uri.rpartition("/")
        if not folder or folder != (self._data / "later").as_uri():
            return None
        return next((item for item in self.reading_list.all()
                     if item["copy"] and f"{item['copy']}.mhtml" == name), None)

    def drop_later(self, item):
        if item["copy"]:
            self.later_file(item["copy"]).unlink(missing_ok=True)
        self.reading_list.remove(item)

    # Saving and closing

    def save(self):
        self.history.flush()
        self.save_session()

    def clear_data(self, done, kinds=TRACES, seconds=0, private_engine=None):
        """Forget what was visited, ever or in the last seconds. `done(ok)`."""
        since = time.time() - seconds if seconds else 0
        hosts = self.history.hosts_since(since) | {
            address.host_of(tab.uri) for window in self.windows for tab in window.tabs.all()} - {""}
        if "history" in kinds:
            self.history.remove_since(since)
            self.closed_windows.clear()
        if "downloads" in kinds:
            self.download_log.remove_since(since)
        if "sites" in kinds:
            self.settings.forget_all_sites()
        self.keep_needed_icons()
        stored = [kind for kind in kinds if kind in ("logins", "cache")]
        engines = [e for e in (private_engine, self.engine) if e] if stored else []

        def cleared(ok):
            if ok and engines:
                engine = engines.pop()  # A private window forgets everything, whatever the time.
                engine.clear_data(cleared, stored if len(stored) == 1 else (),
                                  0 if engine is private_engine else seconds, hosts)
            else:
                done(ok)

        cleared(True)

    def close(self):
        """After the last window: end the logins, as when the browser quits."""
        self.vault.lock()
        self.history.flush()
        self.keep_needed_icons()
        if self._engine:
            self._engine.save_cookies_now()
            if not self.settings["stay_signed_in"]:
                from .web.engine import delete_saved_logins
                self.end()
                delete_saved_logins(self._data, paths.cache_dir(self.id),
                                    self.settings.signed_in_sites)
                # Until the old session is gone, a new window would get a temporary one.
                GLib.timeout_add(TIDY_MS, lambda: gc.collect() and False)

    def end(self):
        """For good: when Pipit quits or the profile is removed."""
        if self._engine:
            self._engine.end()
            self._engine = None

    def keep_needed_icons(self):
        self.icons.keep_only({b["url"] for b in self.bookmarks.all()} | self.history.urls()
                             | {s["url"] for s in self.shortcuts.all()})
