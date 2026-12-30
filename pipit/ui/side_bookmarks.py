"""Panel for browsing, searching and sorting bookmarks into folders."""

from gi.repository import Gio, GLib, Gtk

from ..core import bookmark_file
from ..core.bookmarks import tree
from .bookmark_editor import SEPARATOR, TOP, BookmarkEditor
from .side import SidePanel
from .widgets import box, icon_button, label, scrolled, short_label, site_icon


class Panel(SidePanel):
    TITLE = "Bookmarks"

    def __init__(self, window):
        super().__init__(window)
        self._bookmarks = window.bookmarks
        self._folder = []
        self.tools.append(icon_button("add", "Bookmark this page (Ctrl+D)", window.add_bookmark))
        self.tools.append(icon_button("downloads", "Import a bookmark file…", self._import))
        self.tools.append(icon_button("share", "Export to a file…", self._export))
        self.search = Gtk.SearchEntry(placeholder_text="Search all bookmarks", hexpand=True)
        self.search.connect("search-changed", lambda _entry: self.fill())
        self.search.connect("stop-search", lambda _entry: window.side.close())
        self._back = icon_button("back", "Outer folder", lambda: self._enter(self._folder[:-1]))
        self._where = short_label("", 28, "section")
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._list.connect("row-activated", lambda _list, row: row.activate_entry())
        for widget in (self.search, box(spacing=4, children=(self._back, self._where)),
                       scrolled(self._list, vexpand=True)):
            self.append(widget)
        self.fill()

    def focus(self):
        self.search.grab_focus()

    def _enter(self, folder):
        self._folder = folder
        self.search.set_text("")
        self.fill()

    def fill(self):
        words = self.search.get_text().lower().split()
        items = self._bookmarks.all()
        while self._folder and not tree(items, tuple(self._folder)):
            self._folder = self._folder[:-1]  # Its last bookmark is gone.
        self._back.set_visible(bool(self._folder) and not words)
        self._where.set_text("Found" if words else SEPARATOR.join([TOP, *self._folder]))
        self._list.remove_all()
        self._list.set_placeholder(label("Nothing to show.", xalign=0.5, margin_top=24))
        if words:
            for item in items:
                text = " ".join((item["title"], item["url"], *item["folder"])).lower()
                if all(word in text for word in words):
                    self._list.append(self._link_row(item, True))
            return
        for entry in tree(items, tuple(self._folder)):
            self._list.append(self._folder_row(*entry) if isinstance(entry, tuple)
                              else self._link_row(entry))

    def _folder_row(self, name, items):
        count = f"{len(items)} bookmark" + ("s" if len(items) != 1 else "")
        row = Gtk.ListBoxRow(child=box(spacing=12, margin_top=7, margin_bottom=7, children=(
            Gtk.Image(icon_name="pipit-folder-symbolic"), short_label(name, 22, hexpand=True),
            label(count, "muted"), Gtk.Image(icon_name="pipit-right-symbolic"))))
        row.activate_entry = lambda: self._enter([*self._folder, name])
        return row

    def _link_row(self, item, with_folder=False):
        detail = item["url"]
        if with_folder and item["folder"]:
            detail = SEPARATOR.join(item["folder"]) + "  ·  " + detail
        edit = icon_button("edit", "Edit or move to a folder",
                           lambda: BookmarkEditor(self.window, item).show_at(edit))
        remove = icon_button("close", "Remove", lambda: (
            self._bookmarks.remove(item["url"], item["folder"]), self.window.bookmarks_changed()))
        row = Gtk.ListBoxRow(child=box(spacing=8, children=(
            site_icon(self.window.icons.path(item["url"])),
            box(True, 0, (short_label(item["title"], 26),
                          short_label(detail, 30, "muted", "small")), hexpand=True),
            edit, remove)))
        row.set_tooltip_text(item["url"])
        self.window.open_by_click(row, item["url"], middle_only=True)
        row.activate_entry = lambda: self.window.open_page(item["url"])
        return row

    # Files

    def _import(self):
        def chosen(dialog, result):
            try:
                _ok, data, _tag = dialog.open_finish(result).load_contents(None)
            except GLib.Error as error:
                self._failed(error)
                return
            added, moved = self._bookmarks.add_all(
                bookmark_file.read(data.decode("utf-8", "replace")))
            self.window.toast(f"{added} added, {moved} put in folders")
            self.window.bookmarks_changed()
        Gtk.FileDialog(title="Bookmark file from another browser").open(self.window, None, chosen)

    def _export(self):
        def chosen(dialog, result):
            try:
                dialog.save_finish(result).replace_contents(
                    bookmark_file.write(self._bookmarks.all()).encode(), None, False,
                    Gio.FileCreateFlags.PRIVATE, None)
                self.window.toast("Exported")
            except GLib.Error as error:
                self._failed(error)
        Gtk.FileDialog(title="Export bookmarks", initial_name="bookmarks.html").save(
            self.window, None, chosen)

    def _failed(self, error):
        if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
            self.window.toast(error.message)
