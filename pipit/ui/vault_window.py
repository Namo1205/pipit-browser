"""Base of the windows for saved passwords and details: locked, or open."""

from gi.repository import Gtk

from ..vault import NEW, OPEN
from .logins import SETUP_TEXT
from .widgets import box, as_dialog, label, text_button


class VaultWindow(Gtk.Window):
    """Subclasses build what is shown when it is open, and fill it in `fill()`."""

    LOCKED = "This is locked"
    OFFER = "Save this safely"

    def __init__(self, parent, vault, title):
        super().__init__(title=title, transient_for=parent, modal=True, default_width=640,
                         default_height=540, destroy_with_parent=True)
        self.parent, self.vault = parent, vault
        self.note = label("", "muted", wrap=True, hexpand=True)
        self._stack = Gtk.Stack()
        self._heading = label("", "big-title")
        self._explain = label("", "muted", wrap=True, max_width_chars=50)
        self._open = text_button("", self._unlock, "suggested-action", halign=Gtk.Align.START)
        self._stack.add_named(box(True, 14, (self._heading, self._explain, self._open),
                                  margin_top=40, margin_start=40, margin_end=40), "locked")
        self._stack.add_named(self.build(), "open")
        self.set_child(box(True, 8, (self._stack, self.note), margin_top=12, margin_bottom=12,
                           margin_start=12, margin_end=12))
        as_dialog(self)
        vault.on_change = self._refresh
        self.connect("close-request", self._on_close)
        self._refresh()

    def build(self):
        raise NotImplementedError

    def fill(self):
        raise NotImplementedError

    def empty(self):
        """Drop what was shown, because it is locked now or closing."""

    def _on_close(self, _window):
        self.vault.on_change = lambda: None
        self.empty()
        return False

    def _refresh(self):
        self.vault.check(self._show)

    def _show(self, state, error):
        self.note.set_text(error)
        if state == OPEN:
            self._stack.set_visible_child_name("open")
            self.fill()
            return
        self.empty()
        new = state == NEW
        self._heading.set_text(self.OFFER if new else self.LOCKED)
        self._explain.set_text(SETUP_TEXT if new else
                               "They lock after 10 minutes without use, and when Pipit closes.")
        self._open.set_label("Choose a main password" if new else "Unlock")
        self._open.set_sensitive(not error)
        self._stack.set_visible_child_name("locked")

    def _unlock(self):
        self.vault.unlock(lambda _opened, error: self.note.set_text(error))
