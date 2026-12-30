"""Window to delete traces: which ones, and from how long ago."""

from gi.repository import Gtk

from .widgets import box, as_dialog, label, text_button

HOUR = 3600
TIMES = (("The last hour", HOUR), ("The last day", 24 * HOUR), ("The last week", 7 * 24 * HOUR),
         ("The last four weeks", 28 * 24 * HOUR), ("Everything", 0))
KINDS = (
    ("history", "Visited pages", "Also from the address bar and the start page.", True),
    ("logins", "Logins and what sites stored", "Signs you out of the sites you used in that "
     "time.", True),
    ("cache", "Stored files", "Pages load a little slower the next time.", True),
    ("downloads", "The list of downloads", "The files themselves stay.", False),
    ("sites", "Choices for single sites", "Page size, permissions, blocking and staying signed "
     "in. Always all of them.", False),
)


class ClearData(Gtk.Window):
    def __init__(self, parent):
        super().__init__(title="Clear data", transient_for=parent, modal=True, resizable=False,
                         destroy_with_parent=True)
        self._parent = parent
        self.time = Gtk.DropDown.new_from_strings([text for text, _seconds in TIMES])
        content = box(True, 14, (
            label("Bookmarks, saved passwords and pages to read later are always kept.",
                  "muted", wrap=True, max_width_chars=44),
            box(spacing=16, children=(label("Delete from", hexpand=True), self.time))),
            margin_top=20, margin_bottom=20, margin_start=24, margin_end=24)
        self.checks = {}
        for kind, title, detail, on in KINDS:
            check = Gtk.CheckButton(active=on, child=box(True, 0, (
                label(title), label(detail, "muted", "small", wrap=True, max_width_chars=40)),
                margin_start=8))
            check.connect("toggled", lambda _c: self._update())
            self.checks[kind] = check
            content.append(check)
        self.button = text_button("Delete", self.accept, "destructive-action",
                                  halign=Gtk.Align.END)
        content.append(self.button)
        self.set_child(content)
        self.set_default_widget(self.button)
        as_dialog(self)

    def _kinds(self):
        return [kind for kind, check in self.checks.items() if check.get_active()]

    def _update(self):
        self.button.set_sensitive(bool(self._kinds()))

    def accept(self):
        self.button.set_sensitive(False)
        self.button.set_label("Deleting…")

        def done(ok):
            self._parent.toast("Deleted" if ok else "Not everything was deleted, try again")
            self.close()

        self._parent.clear_data(done, kinds=self._kinds(),
                                seconds=TIMES[self.time.get_selected()][1])
