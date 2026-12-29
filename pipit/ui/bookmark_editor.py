"""Small panel to name a bookmark, choose its folder or remove it."""

from gi.repository import Gtk

from .widgets import box, label, show_popover

TOP = "Bookmarks bar"
SEPARATOR = " › "
NEW = "New folder…"


class BookmarkEditor(Gtk.Popover):
    """Changes are kept however the panel is closed."""

    def __init__(self, window, item, new=False):
        super().__init__()
        self._window, self._item = window, item
        self._unwanted = False
        self._folders = [[], *window.bookmarks.folders()]
        self.name = Gtk.Entry(text=item["title"], width_chars=34)
        self.address = Gtk.Entry(text=item["url"], input_purpose=Gtk.InputPurpose.URL)
        self.folder = Gtk.DropDown.new_from_strings(
            [SEPARATOR.join(f) or TOP for f in self._folders] + [NEW])
        self.folder.set_selected(
            self._folders.index(item["folder"]) if item["folder"] in self._folders else 0)
        self.new_folder = Gtk.Entry(placeholder_text="Name of the new folder", visible=False)
        self.folder.connect("notify::selected", self._on_folder)
        for entry in (self.name, self.address, self.new_folder):
            entry.connect("activate", lambda _e: self.popdown())

        remove = Gtk.Button(label="Remove", hexpand=True, halign=Gtk.Align.START)
        remove.connect("clicked", lambda _b: self._remove())
        done = Gtk.Button(label="Done")
        done.add_css_class("suggested-action")
        done.connect("clicked", lambda _b: self.popdown())
        self.set_child(box(True, 8, (
            label("Bookmark added" if new else "Edit bookmark", "section"),
            label("Name", "muted"), self.name, label("Address", "muted"), self.address,
            label("Folder", "muted"), self.folder, self.new_folder,
            box(spacing=8, children=(remove, done), margin_top=6)),
            margin_top=8, margin_bottom=8, margin_start=8, margin_end=8))

    def show_at(self, widget, area=None):
        # Applied once the panel is gone, because that may replace `widget`.
        self.connect("unrealize", lambda _p: self._apply())
        show_popover(self, widget, area)

    def _on_folder(self, *_):
        new = self.folder.get_selected() == len(self._folders)
        self.new_folder.set_visible(new)
        if new:
            self.new_folder.grab_focus()

    def _remove(self):
        self._unwanted = True
        self.popdown()

    def _apply(self):
        item, self._item = self._item, None
        if not item:
            return
        if self._unwanted:
            self._window.bookmarks.remove(item["url"], item["folder"])
            self._window.bookmarks_changed()
            self._window.toast("Bookmark removed")
            return
        chosen = self.folder.get_selected()
        typed = self.new_folder.get_text().strip()
        if chosen < len(self._folders):
            folder = self._folders[chosen]
        else:
            folder = [typed] if typed else item["folder"]
        url = self.address.get_text().strip()
        if not url.startswith(("http://", "https://", "file://")):
            url = item["url"]
        new = {"title": self.name.get_text().strip() or url, "url": url, "folder": folder}
        if new != {name: item[name] for name in new}:
            self._window.bookmarks.change(item, **new)
            self._window.bookmarks_changed()
