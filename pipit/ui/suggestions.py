"""Addresses offered while typing, from this computer's history only."""

from gi.repository import Gtk, Pango


class Suggestions(Gtk.Popover):
    def __init__(self, entry, find, on_open):
        super().__init__(autohide=False, has_arrow=False, can_focus=False,
                         position=Gtk.PositionType.BOTTOM, halign=Gtk.Align.START)
        self.set_parent(entry)
        self._entry, self._find, self._on_open = entry, find, on_open
        self._list = Gtk.ListBox(can_focus=False)
        self._list.connect("row-activated", lambda _l, row: self._open(row))
        self.set_child(self._list)

    def update(self, text):
        self._list.remove_all()
        items = self._find(text) if text.strip() else []
        for item in items:
            box = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4)
            box.append(Gtk.Label(label=item["title"], xalign=0, max_width_chars=36,
                                 ellipsize=Pango.EllipsizeMode.END))
            detail = Gtk.Label(label=item["url"], xalign=0, hexpand=True, max_width_chars=48,
                               ellipsize=Pango.EllipsizeMode.END)
            detail.add_css_class("muted")
            box.append(detail)
            row = Gtk.ListBoxRow(child=box)
            row.url = item["url"]
            self._list.append(row)
        if items:
            self._list.unselect_all()
            self.set_size_request(max(self._entry.get_width(), 200), -1)
            self.popup()
        else:
            self.popdown()

    def move(self, offset):
        """Select another row. Returns its address, or None."""
        if not self.get_visible():
            return None
        row = self._list.get_selected_row()
        index = row.get_index() + offset if row else (0 if offset > 0 else -1)
        row = self._list.get_row_at_index(index) if index >= 0 else None
        self._list.select_row(row)
        return row.url if row else None

    def _open(self, row):
        self.popdown()
        self._on_open(row.url)
