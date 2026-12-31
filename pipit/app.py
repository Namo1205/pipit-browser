"""Application lifecycle: one instance, its profiles, clean exit."""

import os
import signal

from gi.repository import Gio, GLib, Gtk

from . import APP_ID, background, x11
from .core import address, dangerous, memory, web_app
from .core.profiles import GUEST, Profiles
from .meter import Meter
from .profile import Profile
from .tabs import session
from .ui import secret_clipboard, theme
from .updates import Updates, is_installed
from .web import helper
from .web.blocker import Blocker
from .window import Window

SAVE_SECONDS = 10
DANGERS_SECONDS = 3600  # Between looks whether the list of dangerous sites is old
LAYOUT = ("vertical_tabs", "bookmarks_bar", "side_rail", "side_right", "home_button",
          "toolbar_buttons")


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
        self.meter = None
        self.limits_known = set()  # Sites whose limits the user has seen: see core/limits.py
        self.restart = False  # Start again after quitting, with the same tabs
        self._tidier = None
        self._notes = {}  # Notifications of pages that are shown: id -> (tab, notification)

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
        return used and used.front or next(
            (p.front for p in self._used.values() if p.front), None)

    def normal_window(self, profile):
        """Bring one to the front, or open one without a tab."""
        window = profile.front or self.open_window(profile, empty=True)
        window.present()
        return window

    def open_window(self, profile, private=False, empty=False):
        """`empty` leaves out the first tab, for the caller to add one."""
        window = Window(self, profile, private)
        if not private:
            first = not profile.front
            profile.windows.insert(0, window)
            if first:
                self._restore(profile, window)
        if not empty and not window.tabs.current:
            window.open_tab()
        window.present()
        return window

    def open_web_app(self, profile, uri):
        """A page kept as an app, in its own window. See ui/install_app.py."""
        for window in profile.windows:
            if window.web_app == uri:
                window.present()
                return
        window = Window(self, profile, web_app=uri)
        profile.windows.append(window)
        window.tabs.open(uri)
        identity = web_app.app_id(uri, profile.id)
        window.set_title(web_app.name_of(identity) or address.host_of(uri))
        window.present()
        x11.set_class(window, identity)

    def open_guest(self):
        """A window that knows nothing of any profile and leaves nothing behind."""
        self.profiles.forget_guest()
        guest = Profile({"id": GUEST, "name": "Guest", "colour": 5, "keyring": ""},
                        self._blocker, self.settings)
        guest.guest = True
        return self.open_window(guest, private=True)

    def _restore(self, profile, window):
        """The windows from last time, or else the pages to start with."""
        windows, properly = profile.last_session()
        if windows and (profile.settings["restore_tabs"] or "--reopen" in self._arguments):
            self._reopen(profile, windows, window)
            return
        if windows and not properly:
            profile.lost = windows
        for number, text in enumerate(profile.settings["startup_pages"]):
            uri = address.resolve(text, profile.settings.search_url)
            tab = window.tabs.open(asleep=(uri, uri), background=True, wait=True)
            if not number:
                window.tabs.show(tab)

    def _reopen(self, profile, windows, window=None):
        for about in windows:
            window = window or self.open_window(profile, empty=True)
            session.restore(window.tabs, about)
            window = None

    def closed_window(self, profile):
        return profile.closed_windows[-1] if profile.closed_windows else None

    def reopen_window(self, profile):
        if profile.closed_windows:
            self._reopen(profile, [profile.closed_windows.pop()])

    def show_profile(self, profile_id):
        """Bring a profile to the front, opening it if needed."""
        profile = self.profile(profile_id)
        if profile.front:
            profile.front.present()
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
        if window in window.profile.windows:
            window.profile.window_closed(window)

    def do_window_removed(self, window):
        Gtk.Application.do_window_removed(self, window)
        if not isinstance(window, Window):
            return
        if window.profile.guest:
            self.profiles.forget_guest()
        elif not window.profile.windows:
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
            profile.end()
            self.profiles.remove(profile_id)
            done("")

        profile.vault.delete_all(deleted)

    def browser_windows(self):
        return [window for window in self.get_windows() if isinstance(window, Window)]

    def page_loaded(self):
        """WebKit may have left a process behind. See web/processes.py."""
        if not self._tidier:
            from .web.processes import Tidier
            self._tidier = Tidier(
                lambda: [view for window in self.browser_windows() for view in window.views()],
                lambda: len({window.used_engine for window in self.browser_windows()} - {None}))
        self._tidier.soon()

    def sound_changed(self):
        """A tab started or stopped to play."""
        for window in self.browser_windows():
            window.toolbar.sound.update()

    # Notifications from pages

    def show_notification(self, tab, notification):
        """A click on it brings the tab to the front."""
        key = f"page-{notification.get_id()}"
        self._notes[key] = tab, notification
        note = Gio.Notification.new(notification.get_title() or "Pipit")
        # The site is always named, so that a page cannot pose as something else.
        note.set_body("\n".join(filter(None, (
            address.host_of(tab.uri), notification.get_body()))))
        note.set_default_action_and_target("app.show-note", GLib.Variant("s", key))
        self.send_notification(key, note)
        notification.connect("closed", lambda _n: self._drop_note(key))

    def _drop_note(self, key):
        if self._notes.pop(key, None):
            self.withdraw_notification(key)

    def _show_note(self, _action, key):
        tab, notification = self._notes.pop(key.get_string(), (None, None))
        if tab and tab in tab.browser.tabs.order:
            tab.browser.tabs.show(tab)
            tab.browser.present()
            notification.clicked()

    def window_message(self, window):
        """What the bar above the page should say about Pipit itself, or None."""
        profile = window.profile
        if window.private:
            return None
        if not profile.lost:
            return self._ask_about_logins(window) if profile.settings.asks_about_logins else None
        count = sum(len(about["tabs"]) for about in profile.lost)

        def answer(again):
            lost, profile.lost = profile.lost, []
            if again:
                empty = [tab for tab in window.tabs.all() if not tab.uri]
                session.restore(window.tabs, lost[0])
                for tab in empty:
                    window.tabs.close(tab)
                self._reopen(profile, lost[1:])
            window.refresh()

        return (f"Pipit was not closed properly last time. {count} "
                f"{'tab was' if count == 1 else 'tabs were'} open.",
                (("Forget them", lambda: answer(False)), ("Open again", lambda: answer(True))))

    @staticmethod
    def _ask_about_logins(window):
        """Once, for those who had Pipit when logins always ended with it."""
        def answer(stay):
            window.settings["stay_signed_in"] = stay
            if window.used_engine:
                window.engine.cookies_wanted_changed()
            for other in window.profile.windows:
                other.refresh()

        return ("New: Pipit can keep you signed in to websites after you close it, as other "
                "browsers do.",
                (("Sign out when I close", lambda: answer(False)),
                 ("Stay signed in", lambda: answer(True))))

    # Settings and updates

    def setting_changed(self, key):
        """Settings that show at once."""
        if key in ("theme", "accent"):
            theme.apply(self.settings["theme"], self.settings["accent"])
        elif key in LAYOUT:
            for window in self.browser_windows():
                window.apply_layout()
        elif key == "warn_dangerous":
            self._refresh_dangers()
        elif key == "focus_outline":
            self.scripts_changed()
        elif key == "swipe_back":
            for window in self.browser_windows():
                for view in window.views():
                    view.get_settings().set_enable_back_forward_navigation_gestures(
                        window.settings[key])

    def scripts_changed(self, profile=None):
        """Pages that are open use them from their next load."""
        from .web import view_factory
        for window in self.browser_windows():
            if profile in (None, window.profile) and window.used_engine:
                for view in window.views():
                    view_factory.dress(window.engine, view.get_user_content_manager())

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

    def _refresh_dangers(self):
        """Once a day, in a process of its own. Only the installed program does this."""
        if self.settings["warn_dangerous"] and is_installed() and dangerous.is_old():
            helper.run("pipit.web.update_dangers")
        return GLib.SOURCE_CONTINUE

    def _show_update(self):
        for window in self.browser_windows():
            window.show_update()

    def restart_updated(self):
        self.restart = True
        self.quit()

    # Starting and quitting

    def do_startup(self):
        Gtk.Application.do_startup(self)
        background.take_over_garbage()
        GLib.set_prgname(APP_ID)
        theme.install(self.settings["theme"], self.settings["accent"])
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, self.quit)
        GLib.timeout_add_seconds(SAVE_SECONDS, self._save)
        GLib.idle_add(self._prepare_filters)
        # What was only needed to start is free by then.
        GLib.timeout_add_seconds(6, lambda: memory.give_back() and False,
                                 priority=GLib.PRIORITY_LOW)
        GLib.timeout_add_seconds(30, lambda: self._refresh_dangers() and False)
        GLib.timeout_add_seconds(DANGERS_SECONDS, self._refresh_dangers)
        action = Gio.SimpleAction.new("show-note", GLib.VariantType.new("s"))
        action.connect("activate", self._show_note)
        self.add_action(action)
        self.meter = Meter(self._memory_wanted, self._show_memory)
        self.updates.start()

    def _memory_wanted(self):
        return bool(self.settings["memory_goal"]) or any(
            window.is_active() and window.side.shows_memory for window in self.browser_windows())

    def _show_memory(self):
        for window in self.browser_windows():
            window.show_memory()

    _arguments = ()

    def do_command_line(self, command_line):
        """Runs in the first instance, also for later launches."""
        self._arguments = command_line.get_arguments()[1:]
        options = [text for text in self._arguments if text.startswith("--")]
        texts = [text for text in self._arguments if not text.startswith("--")]
        profile, page = self.profile(self.profiles.last), ""
        for option in options:
            name, _, value = option.partition("=")
            wanted = (self.profiles.named(value) if name == "--profile" else
                      self.profiles.get(value) if name == "--profile-id" else None)
            if wanted:
                profile = self.profile(wanted["id"])
            elif name == "--app" and value.startswith(("https://", "http://")):
                page = value
            elif name not in ("--new-window", "--private", "--reopen", "--guest", "--kiosk"):
                command_line.printerr_literal(f"Pipit does not know {option}\n")
                return 1
        if page:
            self.open_web_app(profile, page)
            return 0
        uris = [uri for uri in (self._resolve(text, command_line.get_cwd() or "/", profile)
                                for text in texts) if uri]
        private, kiosk = "--private" in options, "--kiosk" in options
        fresh = private or kiosk or "--new-window" in options or not profile.front
        if "--guest" in options:
            fresh, window = True, self.open_guest()
        else:
            window = self.open_window(profile, private, bool(uris)) if fresh else profile.front
        for uri in uris:
            window.open_tab(uri)
        if kiosk:
            window.start_kiosk()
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

    def ask_quit(self):
        """Close all windows, but not in the middle of a download."""
        busy = next((w for w in self.browser_windows() if w.active_downloads()), None)
        if busy:
            busy.ask("Stop downloads and quit?", "Unfinished downloads will be lost.", "Quit",
                     self.quit)
        else:
            self.quit()

    def do_shutdown(self):
        for profile in self._used.values():
            profile.vault.lock()  # First, whatever may go wrong after it
        for key in list(self._notes):
            self._drop_note(key)
        for profile in self._used.values():
            profile.save_session(closing=True, keep=self.restart)
            profile.close()
            profile.end()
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
        background.look_for_garbage()
        return GLib.SOURCE_CONTINUE
