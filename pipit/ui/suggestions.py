"""What the address bar offers while the user types, below it."""

from gi.repository import GLib, Gtk

from ..core import address, suggest
from .widgets import box, label, short_label, site_icon

ICONS = {"go": "globe", "search": "search", "sum": "equals", "action": "action",
         "tab": "tabs", "bookmark": "bookmarks", "history": "history", "later": "later",
         "online": "search"}
BADGES = {"tab": "Switch to this tab", "bookmark": "Bookmark", "later": "Read later",
          "action": "Pipit"}
WAIT_MS = 180  # Before asking the search engine, if the user allowed that


class Suggestions(Gtk.Popover):
    def __init__(self, bar, window, on_open):
        """`bar` is the address bar; `on_open(suggestion)` runs when one is picked."""
        super().__init__(autohide=False, has_arrow=False, can_focus=False,
                         position=Gtk.PositionType.BOTTOM)
        self.add_css_class("suggestions")
        self.set_parent(bar)
        self._bar, self._window, self._on_open = bar, window, on_open
        self._online = None
        self._timer = 0
        self._usual = -1     # Row of what the Enter key opens anyway
        self._moved = False  # Another one was chosen with the arrow keys
        self._list = Gtk.ListBox(can_focus=False)
        self._list.connect("row-activated", lambda _l, row: self._pick(row))
        self.set_child(self._list)

    def update(self, text, site=""):
        """`site` is what the entry has completed the text to."""
        self._stop_waiting()
        self._show(self._find(text, site))
        window = self._window
        if (window.settings["online_suggestions"] and not window.private and len(text) > 1
                and not text.lstrip().startswith("@")
                and not address.looks_like_address(text.strip())):
            self._timer = GLib.timeout_add(WAIT_MS, self._ask_online, text, site)

    def _find(self, text, site=""):
        window, settings = self._window, self._window.settings
        current = window.tabs.current
        return suggest.suggest(
            text, settings["search_engine"], settings.search_url, settings["keywords"].items(),
            [(tab.title, tab.uri, tab) for w in (window, *window.sisters())
             for tab in w.tabs.all() if tab.uri and tab is not current],
            window.bookmarks.all(), window.history.find(suggest.place_of(text)[1]),
            window.reading_list.all(), site)

    def first(self, text):
        """The best match in the place the text names, such as "@tabs news", or None."""
        return next(iter(self._find(text)), None)

    def _show(self, items):
        self._list.remove_all()
        for item in items:
            row = Gtk.ListBoxRow(child=self._row(item))
            row.item = item
            self._list.append(row)
        self._usual, self._moved = suggest.usual(items), False
        self._list.select_row(self._row_at(self._usual))
        if items:
            self.set_size_request(max(self._bar.get_width(), 300), -1)
            self.popup()
        else:
            self.popdown()

    def _row(self, item):
        known = isinstance(item.value, str) and item.kind in ("bookmark", "history", "later")
        path = self._window.icons.path(item.detail) if known or item.kind == "tab" else None
        icon = site_icon(path) if path else Gtk.Image(
            icon_name=f"pipit-{ICONS.get(item.kind) or item.title[1:]}-symbolic")
        row = box(spacing=12, margin_top=5, margin_bottom=5, children=(
            icon, short_label(item.title, 44),
            short_label(item.detail.removeprefix("https://"), 46, "muted", hexpand=True)))
        if item.kind in BADGES:
            row.append(label(BADGES[item.kind], "badge", valign=Gtk.Align.CENTER))
        return row

    def _row_at(self, index):
        return self._list.get_row_at_index(index) if index >= 0 else None

    @property
    def picked(self):
        """The suggestion chosen with the arrow keys, or None."""
        row = self._list.get_selected_row() if self.get_visible() and self._moved else None
        return row.item if row else None

    def move(self, offset):
        """Choose another one and return it, or None when back at the usual one."""
        row = self._list.get_selected_row()
        index = row.get_index() + offset if row else 0 if offset > 0 else -1
        row = self._row_at(index) or (self._row_at(0) if index > 0 else None)
        if index < 0:  # Up from the first one leads to the last.
            row = self._list.get_last_child()
        self._list.select_row(row)
        self._moved = bool(row) and row.get_index() != self._usual
        return self.picked

    def close(self):
        self._stop_waiting()
        self.popdown()

    def _pick(self, row):
        self.close()
        self._on_open(row.item)

    # From the search engine, only if the user turned that on

    def _stop_waiting(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if self._online:
            self._online.cancel()

    def _ask_online(self, text, site):
        from ..web.online_suggestions import OnlineSuggestions
        self._timer = 0
        if not self._online:
            self._online = OnlineSuggestions()

        def answered(found):
            if self.get_visible() and not self.picked:
                own = self._find(text, site)
                known = {item.title.lower() for item in own}
                more = [suggest.Suggestion("online", words, "", address.search(
                    words, self._window.settings.search_url)) for words in found
                    if words.lower() not in known]
                self._show([*own[:4], *more[:4], *own[4:]][:suggest.MOST + 2])

        self._online.ask(self._window.settings["search_engine"], text, answered)
        return GLib.SOURCE_REMOVE
