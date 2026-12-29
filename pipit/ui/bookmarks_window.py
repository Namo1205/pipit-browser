"""Window for browsing, searching and sorting bookmarks into folders."""

from gi.repository import Gdk, Gio, GLib, Gtk

from ..core import bookmark_file
from ..core.bookmarks import tree
from .widgets import box, label, short_label

TOP = "Bookmarks bar"
SEPARATOR = " › "


class BookmarksWindow(Gtk.Window):
    def __init__(self, parent, bookmarks, on_open):
        super().__init__(title="Bookmarks", transient_for=parent, modal=True,
                         default_width=600, default_height=520, destroy_with_parent=True)
        self._parent, self._bookmarks, self._on_open = parent, bookmarks, on_open
        self._folder = []
        self._search = Gtk.SearchEntry(placeholder_text="Search all bookmarks", hexpand=True)
        self._search.connect("search-changed", lambda _entry: self._fill())
        self._search.connect("stop-search", lambda _entry: self.close())
        self._back = Gtk.Button(icon_name="go-previous-symbolic", has_frame=False,
                                tooltip_text="Outer folder")
        self._back.connect("clicked", lambda _b: self._enter(self._folder[:-1]))
        self._where = short_label("", 60, "section")
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._list.connect("row-activated", lambda _list, row: row.activate_entry())
        self._note = label("", "muted", hexpand=True, wrap=True)
        buttons = box(spacing=8)
        for text, action in (("Import file…", self._import), ("Export…", self._export)):
            button = Gtk.Button(label=text)
            button.connect("clicked", lambda _b, run=action: run())
            buttons.append(button)
        buttons.append(self._note)
        self.set_child(box(True, 8, (
            self._search, box(spacing=4, children=(self._back, self._where)),
            Gtk.ScrolledWindow(child=self._list, vexpand=True), buttons),
            margin_top=12, margin_bottom=12, margin_start=12, margin_end=12))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self._fill()

    def _on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _enter(self, folder):
        self._folder = folder
        self._search.set_text("")
        self._fill()

    def _fill(self):
        words = self._search.get_text().lower().split()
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
            Gtk.Image(icon_name="folder-symbolic"), short_label(name, 50, hexpand=True),
            label(count, "muted"), Gtk.Image(icon_name="go-next-symbolic"))))
        row.activate_entry = lambda: self._enter([*self._folder, name])
        return row

    def _link_row(self, item, with_folder=False):
        detail = item["url"]
        if with_folder and item["folder"]:
            detail = SEPARATOR.join(item["folder"]) + "  ·  " + detail
        move = Gtk.MenuButton(icon_name="folder-new-symbolic", has_frame=False,
                              valign=Gtk.Align.CENTER, tooltip_text="Move to a folder")
        move.set_create_popup_func(lambda button: button.set_popover(self._move_panel(item)))
        remove = Gtk.Button(icon_name="edit-delete-symbolic", has_frame=False,
                            valign=Gtk.Align.CENTER, tooltip_text="Remove")
        remove.connect("clicked", lambda _b: (
            self._bookmarks.remove(item["url"], item["folder"]), self._fill()))
        row = Gtk.ListBoxRow(child=box(spacing=8, children=(
            box(True, 0, (short_label(item["title"], 60), short_label(detail, 70, "muted")),
                hexpand=True), move, remove)))

        def activate():
            self._on_open(item["url"])
            self.close()

        row.activate_entry = activate
        return row

    def _move_panel(self, item):
        popover = Gtk.Popover()

        def move(folder):
            popover.popdown()
            self._bookmarks.move(item, folder)
            GLib.idle_add(lambda: self._fill() and False)  # The panel's row goes away.

        choices = box(True, 0)
        for folder in [[], *self._bookmarks.folders()]:
            if folder != item["folder"]:
                button = Gtk.Button(has_frame=False, child=short_label(
                    SEPARATOR.join(folder) or TOP, 40))
                button.connect("clicked", lambda _b, to=folder: move(to))
                choices.append(button)
        new = Gtk.Entry(placeholder_text="New folder name")
        new.connect("activate", lambda entry: entry.get_text().strip()
                    and move([*self._folder, entry.get_text().strip()]))
        popover.set_child(box(True, 8, (
            label("Move to", "section"),
            Gtk.ScrolledWindow(child=choices, propagate_natural_height=True,
                               propagate_natural_width=True, max_content_height=260,
                               hscrollbar_policy=Gtk.PolicyType.NEVER), new)))
        return popover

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
            self._note.set_text(f"{added} added, {moved} put in folders")
            self._fill()
        Gtk.FileDialog(title="Bookmark file from another browser").open(self, None, chosen)

    def _export(self):
        def chosen(dialog, result):
            try:
                dialog.save_finish(result).replace_contents(
                    bookmark_file.write(self._bookmarks.all()).encode(), None, False,
                    Gio.FileCreateFlags.PRIVATE, None)
                self._note.set_text("Exported")
            except GLib.Error as error:
                self._failed(error)
        Gtk.FileDialog(title="Export bookmarks", initial_name="bookmarks.html").save(
            self, None, chosen)

    def _failed(self, error):
        if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
            self._note.set_text(error.message)
