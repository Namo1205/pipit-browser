"""Find in page."""

from gi.repository import Gdk, Gtk


class FindBar(Gtk.Box):
    """Calls `search(text)`, `step(forward)` and `closed()`."""

    def __init__(self, search, step, closed):
        super().__init__(spacing=6, visible=False, halign=Gtk.Align.END)
        self.add_css_class("find-bar")
        self._step, self._closed = step, closed
        self.entry = Gtk.Entry(placeholder_text="Find in page", width_chars=26)
        self.entry.connect("changed", lambda e: search(e.get_text()))
        self.entry.connect("activate", lambda _e: step(True))
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.entry.add_controller(keys)
        self._count = Gtk.Label(width_chars=10)
        self.append(self.entry)
        self.append(self._count)
        for icon, tip, action in (
                ("go-up-symbolic", "Previous (Shift+Enter)", lambda _b: step(False)),
                ("go-down-symbolic", "Next (Enter)", lambda _b: step(True)),
                ("window-close-symbolic", "Close (Esc)", lambda _b: self.close())):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip, has_frame=False)
            button.connect("clicked", action)
            self.append(button)

    def open(self):
        self.set_visible(True)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def close(self):
        if self.get_visible():
            self.set_visible(False)
            self._count.set_text("")
            self._closed()

    def show_count(self, count):
        if not self.entry.get_text():
            self._count.set_text("")
        else:
            self._count.set_text("Not found" if not count else
                                 "1 match" if count == 1 else f"{count} matches")

    def _on_key(self, _controller, key, _code, state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and state & Gdk.ModifierType.SHIFT_MASK:
            self._step(False)
            return True
        return False
