"""Find in page."""

from gi.repository import Gdk, Gtk

from .widgets import icon_button, label

MOST = 1000


class FindBar(Gtk.Box):
    def __init__(self, window):
        super().__init__(spacing=6, visible=False, halign=Gtk.Align.END)
        self.add_css_class("find-bar")
        self._window = window
        self.controller = None  # WebKit's, of the page being searched
        self._signals = ()
        self.entry = Gtk.Entry(placeholder_text="Find in page", width_chars=26)
        self.entry.connect("changed", lambda _e: self.search())
        self.entry.connect("activate", lambda _e: self.step())
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.entry.add_controller(keys)
        self.count = label("", width_chars=10)
        self._case = Gtk.ToggleButton(label="Aa", has_frame=False, tooltip_text="Match capitals",
                                      focus_on_click=False)
        self._case.connect("toggled", lambda _b: self.search())
        for widget in (self.entry, self.count, self._case,
                       icon_button("up", "Previous (Shift+Enter)", lambda: self.step(False)),
                       icon_button("down", "Next (Enter)", self.step),
                       icon_button("close", "Close (Esc)", self.close)):
            self.append(widget)

    def open(self):
        if not self._window.tabs.current.view:
            return
        self.set_visible(True)
        self.entry.grab_focus()
        self.entry.select_region(0, -1)
        self.search()

    def close(self):
        if self.get_visible():
            self.set_visible(False)
            self.count.set_text("")
            self._let_go()
            self._window.focus_page()

    def search(self):
        from gi.repository import WebKit
        view, text = self._window.tabs.current.view, self.entry.get_text()
        controller = view.get_find_controller() if view else None
        if controller is not self.controller:
            self._let_go()
            self.controller = controller
            if controller:
                self._signals = (
                    controller.connect("found-text", lambda _c, n: self._show_count(n)),
                    controller.connect("failed-to-find-text", lambda _c: self._show_count(0)))
        if not controller:
            return
        if text:
            options = WebKit.FindOptions.WRAP_AROUND
            if not self._case.get_active():
                options |= WebKit.FindOptions.CASE_INSENSITIVE
            controller.search(text, options, MOST)
        else:
            controller.search_finish()
            self._show_count(0)

    def step(self, forward=True):
        if self.controller and self.controller.get_search_text():
            self.controller.search_next() if forward else self.controller.search_previous()

    def _let_go(self):
        controller, self.controller = self.controller, None
        if controller:
            for signal in self._signals:
                controller.disconnect(signal)
            controller.search_finish()

    def _show_count(self, count):
        self.count.set_text("" if not self.entry.get_text() else "Not found" if not count else
                            "1 match" if count == 1 else f"{count} matches")

    def _on_key(self, _controller, key, _code, state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and state & Gdk.ModifierType.SHIFT_MASK:
            self.step(False)
            return True
        return False
