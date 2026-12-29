"""Application lifecycle: one instance, shared data, clean exit."""

import os
import signal

from gi.repository import Gio, GLib, Gtk

from . import APP_ID
from .core import address, paths, storage
from .core.bookmarks import Bookmarks
from .core.history import History
from .core.settings import Settings
from .ui import secret_clipboard, theme
from .vault import Vault
from .web.blocker import Blocker
from .window import Window

SAVE_SECONDS = 10


class App(Gtk.Application):
    def __init__(self, settings=None):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.settings = settings or Settings()
        self.history = History()
        self.bookmarks = Bookmarks()
        self.vault = Vault()
        self.window = None  # The normal window; private ones are extra.
        self._blocker = Blocker()
        self._session_path = paths.data_dir() / "session.json"
        self._saved_session = None

    def new_engine(self, settings, private):
        """One engine per window: a private window shares no logins."""
        from .web.engine import Engine
        return Engine(settings, self._blocker, private)

    def open_private(self):
        window = Window(self, private=True)
        window.open_tab()
        window.present()

    def setting_changed(self, key):
        """Settings that show at once."""
        if key == "dark_theme":
            theme.apply(self.settings[key])
        elif key in ("vertical_tabs", "bookmarks_bar"):
            for window in self.get_windows():
                if isinstance(window, Window):
                    window.apply_layout()

    def update_filters(self, done):
        from .web import list_update

        def fetched(message, ok):
            if ok:
                self._blocker.reload(lambda: done(message))
            else:
                done(message)

        list_update.update(self.settings["blocklist_url"], fetched)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_prgname(APP_ID)
        theme.install(self.settings["dark_theme"])
        for number in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, self.quit)
        GLib.timeout_add_seconds(SAVE_SECONDS, self._save)
        GLib.idle_add(self._prepare_filters)

    def do_command_line(self, command_line):
        """Runs in the first instance, also for later launches."""
        arguments = command_line.get_arguments()[1:]
        folder = command_line.get_cwd() or "/"
        first = self.window is None
        if first:
            self.window = Window(self)
            self._restore_tabs()
        for text in arguments:
            path = os.path.join(folder, text)
            uri = address.resolve(path if os.path.isfile(path) else text,
                                  self.settings.search_url)
            if uri:
                self.window.open_tab(uri)
        if first and not self.window.tabs.current:
            self.window.open_tab()
        elif not first and not arguments:
            self.window.open_tab()
        self.window.present()
        return 0

    def do_shutdown(self):
        self.vault.lock()
        secret_clipboard.clear()
        self._save_session()
        self.history.flush()
        Gtk.Application.do_shutdown(self)

    def do_window_removed(self, window):
        Gtk.Application.do_window_removed(self, window)
        if window is self.window:
            self.window = None

    def _prepare_filters(self):
        if self.settings["block_ads"]:
            self._blocker.prepare()
        if self.settings["update_filters"]:
            from .web import list_update
            if list_update.is_old():
                self.update_filters(lambda message: None)
        return GLib.SOURCE_REMOVE

    # Tabs from last time

    def _restore_tabs(self):
        if not self.settings["restore_tabs"]:
            self._session_path.unlink(missing_ok=True)
            return
        for item in storage.load(self._session_path, []):
            if isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"]:
                tab = self.window.tabs.open(
                    asleep=(item["url"], str(item.get("title") or item["url"])), background=True)
                if item.get("pinned") is True:
                    self.window.tabs.pin(tab, True)

    def window_closing(self, window):
        if window is self.window:
            self._save_session()

    def _save_session(self):
        if not self.window or not self.settings["restore_tabs"]:
            return
        tabs = [{"url": t.uri, "title": t.title, "pinned": t.pinned}
                for t in self.window.tabs.all() if t.uri]
        if tabs != self._saved_session and storage.save(self._session_path, tabs):
            self._saved_session = tabs

    def _save(self):
        self.history.flush()
        self._save_session()
        return GLib.SOURCE_CONTINUE
