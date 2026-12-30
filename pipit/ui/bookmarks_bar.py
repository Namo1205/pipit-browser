"""Row of bookmarks and folders under the address bar. Fills the whole width."""

from gi.repository import Gdk, Gio, GLib, GObject, Gtk

from ..core.bookmarks import tree
from .bookmark_editor import BookmarkEditor
from .widgets import box, clear, context_menu, short_label, site_icon

MOST = 80  # Buttons made at most: more than fit on any screen
MANY_TABS = 15
_WIDTH = 60
_GAP = 2
_NARROWEST = 84  # The last entry may be cut off down to this, to fill the row.


def _menu(items, folder=()):
    """A menu of one folder, with a submenu for each folder inside it."""
    menu = Gio.Menu()
    for entry in tree(items, folder):
        _add(menu, entry, folder)
    return menu


def _add(menu, entry, folder=()):
    if isinstance(entry, tuple):
        menu.append_submenu(_cut(entry[0]), _menu(entry[1], (*folder, entry[0])))
    else:
        item = Gio.MenuItem.new(_cut(entry["title"]), None)
        item.set_action_and_target_value("win.open-bookmark", GLib.Variant("s", entry["url"]))
        menu.append_item(item)


def _cut(text):
    text = text if len(text) <= _WIDTH else text[:_WIDTH - 1] + "…"
    return text.replace("_", "__")  # A single one would mark a keyboard shortcut.


class _FitRow(Gtk.LayoutManager):
    """As many children as fit. The last two are the arrow for the rest, shown
    only when something is left over, and the button at the far end."""

    def __init__(self):
        super().__init__()
        self.shown = 0

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, widget, orientation, _for_size):
        sizes = [child.measure(orientation, -1)[:2] for child in widget]
        if orientation == Gtk.Orientation.VERTICAL:
            return max(s[0] for s in sizes), max(s[1] for s in sizes), -1, -1
        return sizes[-1][0] + sizes[-2][0], sum(s[1] + _GAP for s in sizes), -1, -1

    def do_allocate(self, widget, width, height, _baseline):
        *entries, more, last = widget
        sizes = {child: child.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for child in widget}
        space = width - sizes[last] - _GAP
        everything = sum(sizes[child] + _GAP for child in entries) <= space
        if not everything:
            space -= sizes[more] + _GAP
        left, fits = 0, True
        self.shown = 0
        for child in entries:
            room = min(sizes[child], space - left)
            least = max(child.measure(Gtk.Orientation.HORIZONTAL, -1)[0], _NARROWEST)
            fits = fits and room >= min(least, sizes[child])
            child.set_child_visible(fits)
            if fits:
                self._put(child, left, room, height)
                left += room + _GAP
                self.shown += 1
                fits = room == sizes[child]
        more.set_child_visible(not everything)
        if not everything:
            self._put(more, left, sizes[more], height)
        self._put(last, max(width - sizes[last], left), sizes[last], height)

    @staticmethod
    def _put(child, left, width, height):
        area = Gdk.Rectangle()
        area.x, area.y, area.width, area.height = left, 0, width, height
        child.size_allocate(area, -1)


class BookmarksBar(Gtk.Box):
    """`window` is the browser window; `on_all()` opens the full list."""

    def __init__(self, window, on_all):
        super().__init__(visible=False)
        self.add_css_class("bookmarks-bar")
        self._window = window
        self._entries = []
        self._row = _FitRow()
        self.set_layout_manager(self._row)
        self.more = Gtk.MenuButton(icon_name="pipit-right-symbolic", has_frame=False,
                                   focus_on_click=False, tooltip_text="More bookmarks")
        self.more.set_create_popup_func(lambda button: button.set_menu_model(self._rest()))
        self.all = Gtk.Button(has_frame=False, focus_on_click=False,
                              tooltip_text="All bookmarks (Ctrl+Shift+O)",
                              child=box(spacing=6, children=(
                                  Gtk.Image(icon_name="pipit-bookmarks-symbolic"),
                                  short_label("All bookmarks", 20))))
        self.all.connect("clicked", lambda _b: on_all())
        drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)

    def let_go(self):
        """See ui/discard.py. These two are not in the bar while there are no bookmarks."""
        return self.more, self.all

    def show_items(self, items):
        self._entries = tree(items)
        clear(self)
        for entry in self._entries[:MOST]:
            self.append(self._folder(*entry) if isinstance(entry, tuple) else self._link(entry))
        self.append(self.more)
        self.append(self.all)

    @property
    def shown(self):
        """How many entries fit."""
        return self._row.shown

    def _rest(self):
        menu = Gio.Menu()
        for entry in self._entries[self.shown:]:
            _add(menu, entry)
        return menu

    def _link(self, item):
        window = self._window
        button = Gtk.Button(has_frame=False, tooltip_text=f"{item['title']}\n{item['url']}",
                            focus_on_click=False, child=box(spacing=6, children=(
                                site_icon(window.icons.path(item["url"])),
                                short_label(item["title"], 18))))
        button.connect("clicked", lambda _b: window.open_page(item["url"]))
        self._on_button(button, 2, lambda: window.open_page(item["url"], True))
        self._on_button(button, 3, lambda: context_menu(button, (
            (("Open in a new tab", lambda: window.open_page(item["url"], True), True),
             ("Open in a private window", lambda: window.open_private(item["url"]), True)),
            (("Edit…", lambda: BookmarkEditor(window, item).show_at(button), True),
             ("Remove", lambda: self._remove(item), True)))))
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE,
                              propagation_phase=Gtk.PropagationPhase.CAPTURE)
        drag.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(
            str(self._entries.index(item))))
        button.add_controller(drag)
        return button

    def _folder(self, name, items):
        shown = Gtk.Image(icon_name="pipit-folder-symbolic"), short_label(name, 18)
        button = Gtk.MenuButton(has_frame=False, focus_on_click=False,
                                child=box(spacing=6, children=shown))
        # Built when first opened, to save memory.
        button.set_create_popup_func(
            lambda b: b.get_menu_model() or b.set_menu_model(_menu(items, (name,))))
        self._on_button(button, 3, lambda: context_menu(button, ((
            (f"Open all ({len(items)}) in tabs", lambda: self._open_all(items),
             len(items) <= MANY_TABS),),)))
        return button

    @staticmethod
    def _on_button(widget, number, run):
        gesture = Gtk.GestureClick(button=number)
        gesture.connect("released", lambda *_: run())
        widget.add_controller(gesture)

    def _open_all(self, items):
        for item in items:
            self._window.open_page(item["url"], True)

    def _remove(self, item):
        self._window.bookmarks.remove(item["url"], item["folder"])
        self._window.bookmarks_changed()

    # Dragging a bookmark: between others to sort, onto a folder to put it there

    def _on_drop(self, _target, value, x, _y):
        if not value.isdigit() or int(value) >= len(self._entries):
            return False
        item = self._entries[int(value)]
        if isinstance(item, tuple):
            return False
        self.drop(item, x)
        return True

    def drop(self, item, x):
        marks, before = self._window.bookmarks, None
        for child, entry in zip(list(self)[:self.shown], self._entries):
            _ok, area = child.compute_bounds(self)
            left, width = area.get_x(), area.get_width()
            if isinstance(entry, tuple) and left + width / 4 < x < left + width * 3 / 4:
                marks.change(item, folder=[entry[0]])
                break
            if x < left + width / 2:
                marks.place(item, entry)
                break
        else:
            if self.shown < len(self._entries):
                before = self._entries[self.shown]
            marks.place(item, before)
        GLib.idle_add(lambda: self._window.bookmarks_changed() and False)  # Drag is over by then.
