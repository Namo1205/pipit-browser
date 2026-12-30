"""Panel with pages to read later."""

from gi.repository import Gtk

from ..core import address
from .side import SidePanel
from .widgets import box, clear, icon_button, label, scrolled, short_label, site_icon


class Panel(SidePanel):
    TITLE = "Read later"

    def __init__(self, window):
        super().__init__(window)
        self.tools.append(icon_button("add", "Add this page", lambda: window.read_later(
            [window.tabs.current])))
        self._rows = box(True, 1)
        self.append(label("Pipit keeps a copy, so they also open without a connection.",
                          "muted", "small", wrap=True, max_width_chars=34))
        self.append(scrolled(self._rows, vexpand=True))
        self.fill()

    def fill(self):
        clear(self._rows)
        items = self.window.reading_list.all()
        for title, read in (("To read", False), ("Read", True)):
            part = [item for item in items if item["read"] is read]
            if part:
                self._rows.append(label(title, "section", margin_top=8, margin_bottom=2))
            for item in part:
                self._rows.append(self._row(item))
        if not items:
            self._rows.append(label("Nothing here yet. Press + to keep the page you are on.",
                                    "muted", wrap=True, max_width_chars=30, margin_top=16))

    def _row(self, item):
        window = self.window
        detail = address.host_of(item["url"]) + (" · copy kept" if item["copy"] else "")
        button = Gtk.Button(has_frame=False, hexpand=True, tooltip_text=item["url"],
                            child=box(spacing=8, children=(
                                site_icon(window.icons.path(item["url"])),
                                box(True, 0, (short_label(item["title"], 28), short_label(
                                    detail, 28, "muted", "small")), hexpand=True))))
        button.add_css_class("menu-row")
        button.connect("clicked", lambda _b: window.read_now(item))
        return box(children=(
            button,
            icon_button("reopen" if item["read"] else "check",
                        "Not read yet" if item["read"] else "Mark as read",
                        lambda: (window.reading_list.mark(item, read=not item["read"]),
                                 self.fill())),
            icon_button("close", "Remove", lambda: (window.drop_later(item), self.fill()))))
