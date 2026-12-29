"""Window listing the history, with search."""

import time

from gi.repository import Gdk, Gtk, Pango


class Library(Gtk.Window):
    """`find(query)` returns entries; `remove(url)` deletes one."""

    def __init__(self, parent, title, find, remove, on_open):
        super().__init__(title=title, transient_for=parent, modal=True,
                         default_width=560, default_height=480, destroy_with_parent=True)
        self._find, self._remove, self._on_open = find, remove, on_open
        self._search = Gtk.SearchEntry(placeholder_text="Search", hexpand=True)
        self._search.connect("search-changed", lambda _entry: self._fill())
        self._search.connect("stop-search", lambda _entry: self.close())
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._list.connect("row-activated", self._on_row)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12,
                      margin_bottom=12, margin_start=12, margin_end=12)
        box.append(self._search)
        box.append(Gtk.ScrolledWindow(child=self._list, vexpand=True))
        self.set_child(box)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self._fill()

    def _fill(self):
        self._list.remove_all()  # Also removes the placeholder.
        self._list.set_placeholder(Gtk.Label(label="Nothing to show.", margin_top=24))
        for item in self._find(self._search.get_text()):
            self._list.append(self._row(item))

    def _row(self, item):
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        text.append(Gtk.Label(label=item["title"], xalign=0, ellipsize=Pango.EllipsizeMode.END))
        detail = item["url"]
        if "time" in item:
            detail = time.strftime("%d %b %H:%M", time.localtime(item["time"])) + "  " + detail
        address = Gtk.Label(label=detail, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        address.add_css_class("muted")
        text.append(address)
        delete = Gtk.Button(icon_name="edit-delete-symbolic", has_frame=False,
                            valign=Gtk.Align.CENTER, tooltip_text="Remove")
        box = Gtk.Box(spacing=8)
        box.append(text)
        box.append(delete)
        row = Gtk.ListBoxRow(child=box)
        row.url = item["url"]
        delete.connect("clicked", lambda _button: self._delete(row))
        return row

    def _delete(self, row):
        self._remove(row.url)
        self._list.remove(row)

    def _on_row(self, _list, row):
        self._on_open(row.url)
        self.close()

    def _on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False
