"""Row of bookmarks and folders under the address bar."""

from gi.repository import Gio, GLib, Gtk

from ..core.bookmarks import tree
from .widgets import box, short_label

SHOWN = 9
_WIDTH = 60


def _menu(items, folder=()):
    """A menu of one folder, with a submenu for each folder inside it."""
    menu = Gio.Menu()
    for entry in tree(items, folder):
        if isinstance(entry, tuple):
            menu.append_submenu(_cut(entry[0]), _menu(entry[1], (*folder, entry[0])))
        else:
            item = Gio.MenuItem.new(_cut(entry["title"]), None)
            item.set_action_and_target_value("win.open-bookmark",
                                             GLib.Variant("s", entry["url"]))
            menu.append_item(item)
    return menu


def _cut(text):
    text = text if len(text) <= _WIDTH else text[:_WIDTH - 1] + "…"
    return text.replace("_", "__")  # A single one would mark a keyboard shortcut.


class BookmarksBar(Gtk.Box):
    """`on_open(url, background)`; `on_more()` opens the full list."""

    def __init__(self, on_open, on_more):
        super().__init__(spacing=2, visible=False)
        self.add_css_class("bookmarks-bar")
        self._on_open, self._on_more = on_open, on_more

    def show_items(self, items):
        while child := self.get_first_child():
            self.remove(child)
        entries = tree(items)
        for entry in entries[:SHOWN]:
            self.append(self._folder(*entry) if isinstance(entry, tuple) else self._link(entry))
        rest = [item for entry in entries[SHOWN:]
                for item in (entry[1] if isinstance(entry, tuple) else [entry])]
        if rest:
            more = self._menu_button(Gtk.Image(icon_name="pan-end-symbolic"), rest, ())
            more.set_tooltip_text("More bookmarks")
            self.append(more)
        everything = Gtk.Button(label="All bookmarks", has_frame=False, hexpand=True,
                                halign=Gtk.Align.END, focus_on_click=False)
        everything.connect("clicked", lambda _b: self._on_more())
        self.append(everything)

    def _link(self, item):
        button = Gtk.Button(child=short_label(item["title"], 16), has_frame=False,
                            tooltip_text=item["url"], focus_on_click=False)
        button.connect("clicked", lambda _b: self._on_open(item["url"], False))
        middle = Gtk.GestureClick(button=2)
        middle.connect("released", lambda *_: self._on_open(item["url"], True))
        button.add_controller(middle)
        return button

    def _folder(self, name, items):
        return self._menu_button(
            box(spacing=6, children=(Gtk.Image(icon_name="folder-symbolic"),
                                     short_label(name, 16))), items, (name,))

    def _menu_button(self, child, items, folder):
        button = Gtk.MenuButton(child=child, has_frame=False, focus_on_click=False)
        # Built when first opened, to save memory.
        button.set_create_popup_func(
            lambda b: b.get_menu_model() or b.set_menu_model(_menu(items, folder)))
        return button
