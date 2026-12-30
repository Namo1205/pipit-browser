"""One profile in use: its data, its logins and its windows."""

from .core import paths, storage
from .core.bookmarks import Bookmarks
from .core.history import History
from .core.icons import Icons
from .core.settings import Settings
from .vault import Vault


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
        self.windows = []  # Normal ones, the most recently used first
        self._blocker = blocker
        self._engine = None
        self._session_path = self._data / "session.json"
        self._saved_session = None

    # The web engine

    def new_engine(self, settings, private):
        from .web.engine import Engine
        return Engine(settings, self._blocker, self._data, paths.cache_dir(self.id), private)

    @property
    def engine(self):
        """Shared by the normal windows, so that they share logins. A private
        window makes one of its own."""
        if self._engine is None:
            self._engine = self.new_engine(self.settings, False)
        return self._engine

    # Tabs from last time

    def restore_tabs(self, window, once=False):
        """`once` is for a restart, whatever the settings say."""
        if not self.settings["restore_tabs"] and not once:
            self._session_path.unlink(missing_ok=True)
            self._saved_session = None
            return
        for item in storage.load(self._session_path, []):
            if isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"]:
                tab = window.tabs.open(
                    asleep=(item["url"], str(item.get("title") or item["url"])), background=True)
                if item.get("pinned") is True:
                    window.tabs.pin(tab, True)

    def save_tabs(self, once=False):
        if not self.windows or not (self.settings["restore_tabs"] or once):
            return
        tabs = [{"url": t.uri, "title": t.title, "pinned": t.pinned}
                for window in reversed(self.windows) for t in window.tabs.all() if t.uri]
        if tabs != self._saved_session and storage.save(self._session_path, tabs):
            self._saved_session = tabs

    # Saving and closing

    def save(self):
        self.history.flush()
        self.save_tabs()

    def close(self):
        """After the last window: end the logins, as when the browser quits."""
        self.vault.lock()
        self.history.flush()
        self.keep_needed_icons()
        if self._engine:
            self._engine.save_cookies_now()
            if not self.settings["stay_signed_in"]:
                from .web.engine import delete_saved_logins
                self._engine.end()
                self._engine = None
                delete_saved_logins(self._data, paths.cache_dir(self.id))

    def keep_needed_icons(self):
        self.icons.keep_only({b["url"] for b in self.bookmarks.all()} | self.history.urls())
