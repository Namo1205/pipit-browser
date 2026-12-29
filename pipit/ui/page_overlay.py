"""Short messages and link addresses shown over the page."""

from gi.repository import GLib, Gtk

from .widgets import label, short_label

SECONDS = 3


class PageOverlay(Gtk.Overlay):
    def __init__(self, child):
        super().__init__(child=child)
        self._toast = label("", "toast", visible=False, can_target=False,
                            halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        self._link = short_label("", 90, "link-address", visible=False, can_target=False,
                                 halign=Gtk.Align.START, valign=Gtk.Align.END)
        self.add_overlay(self._toast)
        self.add_overlay(self._link)
        self._timer = 0

    def toast(self, text):
        self._toast.set_text(text)
        self._toast.set_visible(True)
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(SECONDS, self._hide)

    def _hide(self):
        self._timer = 0
        self._toast.set_visible(False)
        return GLib.SOURCE_REMOVE

    def show_link(self, uri):
        self._link.set_text(uri)
        self._link.set_visible(bool(uri))
