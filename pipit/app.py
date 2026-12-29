"""Application lifecycle: one instance, its profiles, clean exit."""

import os
import signal

from gi.repository import Gio, GLib, Gtk

from . import APP_ID
from .core import address
from .core.profiles import Profiles
from .profile import Profile
from .ui import secret_clipboard, theme
from .updates import Updates
from .web.blocker import Blocker
from .window import Window

SAVE_SECONDS = 10


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.profiles = Profiles()
        self.profiles.sweep()
        self._blocker = Blocker()
        self._used = {}  # Profiles opened since the start, by id
        self.settings = self.profile("").settings  # Of the first profile, with the shared ones
        self.updates = Updates(self.settings, self._show_update)
        self.restart = False  # Start again after quitting, with the same tabs

    # Profiles and windows

    def profile(self, profile_id):
        if profile_id not in self._used:
            self._used[profile_id] = Profile(
                self.profiles.get(profile_id), self._blocker,
                self._used[""].settings if profile_id else None)
        return self._used[profile_id]

    @property
    def front(self):
        """The normal window used most recently, or None."""
        used = self._used.get(self.profiles.last)
        if used and used.windows:
            return used.windows[0]
        return next((p.windows[0] for p in self._used.values() if p.windows), None)

    def open_window(self, profile, private=False, empty=False):
        """`empty` leaves out the first tab, for the caller to add one."""
        window = Window(self, profile, private)
        if not private:
            if not profile.windows:
                profile.restore_tabs(window, "--reopen" in self._arguments)
            profile.windows.append(window)
        if not empty and not window.tabs.current:
            window.open_tab()
        window.present()
        return window

    def show_profile(self, profile_id):
        """Bring a profile to the front, opening it if needed."""
        profile = self.profile(profile_id)
        if profile.windows:
            profile.windows[0].present()
        else:
            self.open_window(profile)

    def window_active(self, window):
        """Remember which profile and window were used last."""
        windows = window.profile.windows
        if window in windows:
            windows.remove(window)
            windows.insert(0, window)
            self.profiles.last = window.profile.id

    def window_closing(self, window):
        """Called while its tabs are still there."""
        profile = window.profile
        if window in profile.windows:
            profile.save_tabs()
            profile.windows.remove(window)

    def do_window_removed(self, window):
        Gtk.Application.do_window_removed(self, window)
        if isinstance(window, Window) and not window.profile.windows:
            window.profile.close()

    def change_profile(self, profile_id, name, colour):
        self.profiles.change(profile_id, name, colour)
        if profile_id in self._used:
            self._used[profile_id].name, self._used[profile_id].colour = name, colour
        for window in self.browser_windows():
            window.show_profile()

    def remove_profile(self, profile_id, done):
        """Delete a profile with its passwords. `done(error)`."""
        profile = self.profile(profile_id)

        def deleted(_ok, error):
            if error:
                done(error)
                return
            if self.front in (None, *profile.windows):
                self.show_profile("")
            for window in self.browser_windows():
                if window.profile is profile:
                    window.force_close()
            self._used.pop(profile_id)
            self.profiles.remove(profile_id)
            done("")

        profile.vault.delete_all(deleted)

    def browser_windows(self):
        return [window for window in self.get_windows() if isinstance(window, Window)]

    # Settings and updates

    def setting_changed(self, key):
        """Settings that show at once."""
        if key == "dark_theme":
            theme.apply(self.settings[key])
        elif key in ("vertical_tabs", "bookmarks_bar"):
            for window in self.browser_windows():
                window.apply_layout()

    def bookmarks_changed(self, profile):
        for window in self.browser_windows():
            if window.profile is profile:
                window.show_bookmarks_bar()

    def update_filters(self, done):
        from .web import list_update

        def fetched(message, ok):
            if ok:
                self._blocker.reload(lambda: done(message))
            else:
                done(message)

        list_update.update(self.settings["blocklist_url"], fetched)

    def _show_update(self):
        for window in self.browser_windows():
            window.show_update()

    def restart_updated(self):
        self.restart = True
        self.quit()

    # Starting and quitting

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_prgname(APP_ID)
        theme.install(self.settings["dark_theme"])
        for number in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, self.quit)
        GLib.timeout_add_seconds(SAVE_SECONDS, self._save)
        GLib.idle_add(self._prepare_filters)
        self.updates.start()

    _arguments = ()

    def do_command_line(self, command_line):
        """Runs in the first instance, also for later launches."""
        self._arguments = command_line.get_arguments()[1:]
        options = [text for text in self._arguments if text.startswith("--")]
        texts = [text for text in self._arguments if not text.startswith("--")]
        profile = self.profile(self.profiles.last)
        for option in options:
            name, _, value = option.partition("=")
            wanted = self.profiles.named(value) if name == "--profile" else None
            if wanted:
                profile = self.profile(wanted["id"])
            elif name not in ("--new-window", "--private", "--reopen"):
                command_line.printerr_literal(f"Pipit does not know {option}\n")
                return 1
        uris = [uri for uri in (self._resolve(text, command_line.get_cwd() or "/", profile)
                                for text in texts) if uri]
        private = "--private" in options
        fresh = private or "--new-window" in options or not profile.windows
        window = self.open_window(profile, private, bool(uris)) if fresh else profile.windows[0]
        for uri in uris:
            window.open_tab(uri)
        if not fresh and not uris:
            window.open_tab()
        window.present()
        self._arguments = ()
        return 0

    @staticmethod
    def _resolve(text, folder, profile):
        path = os.path.join(folder, text)
        return address.resolve(path if os.path.isfile(path) else text,
                               profile.settings.search_url)

    def do_shutdown(self):
        for profile in self._used.values():
            profile.save_tabs(once=self.restart)
            profile.close()
        secret_clipboard.clear()
        Gtk.Application.do_shutdown(self)

    def _prepare_filters(self):
        if self.settings["block_ads"]:
            self._blocker.prepare()
        if self.settings["update_filters"]:
            from .web import list_update
            if list_update.is_old():
                self.update_filters(lambda message: None)
        return GLib.SOURCE_REMOVE

    def _save(self):
        for profile in self._used.values():
            profile.save()
        return GLib.SOURCE_CONTINUE
