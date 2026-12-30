"""Bar that offers a newer version of Pipit, and says once what is in it."""

from gi.repository import Gtk

from .. import __version__
from ..updates import DONE, FAILED, READY, RELEASES, WEBSITE, WORKING
from .widgets import box, clear, label


class UpdateBar(Gtk.Box):
    def __init__(self, window, app):
        super().__init__(spacing=8, visible=False)
        self.add_css_class("update-bar")
        self._window, self._app = window, app
        self.text = label("", hexpand=True, wrap=True)
        self.buttons = box(spacing=8)
        self.append(self.text)
        self.append(self.buttons)

    def show_state(self):
        updates = self._app.updates
        fresh = updates.fresh and not (updates.shown or self._window.private)
        self.set_visible(updates.shown or fresh)
        clear(self.buttons)
        if fresh:
            self._fill(f"Pipit is now version {__version__}.", (
                ("Close", updates.welcomed), ("See what it can do", self._show_help)))
        if not updates.shown:
            return
        news = f"{RELEASES}/tag/v{updates.version}"
        text, buttons = {
            READY: (f"Pipit {updates.version} is available.", (
                ("What is new", lambda: self._window.open_tab(news)),
                ("Later", updates.later), ("Update", updates.install))),
            WORKING: ("Updating Pipit. Ubuntu asks for your password.", ()),
            DONE: (f"Pipit {updates.version} is installed. It starts with your tabs.", (
                ("Later", updates.later), ("Restart now", self._restart))),
            FAILED: (updates.error, (
                ("Later", updates.later),
                ("Open the website", lambda: self._window.open_tab(WEBSITE)))),
        }[updates.state]
        self._fill(text, buttons)

    def _fill(self, text, buttons):
        self.text.set_text(text)
        for name, action in buttons:
            button = Gtk.Button(label=name, focus_on_click=False)
            button.connect("clicked", lambda _b, run=action: run())
            self.buttons.append(button)
        if buttons:
            button.add_css_class("suggested-action")

    def _show_help(self):
        self._window.activate_action("win.help")
        self._app.updates.welcomed()

    def _restart(self):
        if any(window.active_downloads() for window in self._app.browser_windows()):
            self._window.ask("Stop downloads and restart?", "Unfinished downloads will be lost.",
                             "Restart", self._app.restart_updated)
        else:
            self._app.restart_updated()
