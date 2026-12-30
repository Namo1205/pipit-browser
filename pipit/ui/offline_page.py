"""Shown while there is no connection. The page itself opens once there is one again."""

from gi.repository import Gio, Gtk

from .discard import discard
from .error_page import ErrorPage
from .widgets import text_button


def is_online():
    return Gio.NetworkMonitor.get_default().get_network_available()


class OfflinePage(ErrorPage):
    def __init__(self, reload):
        super().__init__("There is no connection",
                         "Check your wireless network or the cable. This page opens by itself as "
                         "soon as you are connected again.", ("Try again", reload))
        self._reload, self._handler = reload, 0
        self._play = text_button("Play while you wait", self._start, "flat",
                                 halign=Gtk.Align.CENTER, margin_top=16)
        self.append(self._play)
        self.connect("map", lambda _p: self._watch())
        self.connect("unmap", lambda _p: self._rest())

    def _watch(self):
        """Only while it can be seen: a tab in the background waits until you return."""
        if is_online():
            self._reload()
        elif not self._handler:
            self._handler = Gio.NetworkMonitor.get_default().connect(
                "network-changed", lambda _m, online: online and self._reload())

    def _rest(self):
        if self._handler:
            Gio.NetworkMonitor.get_default().disconnect(self._handler)
            self._handler = 0

    def _start(self):
        from .game import Hop
        self.remove(self._play)
        discard(self._play)
        game = Hop()
        self.append(game)
        game.grab_focus()
