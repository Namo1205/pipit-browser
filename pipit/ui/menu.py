"""The main menu. Made when it opens and dropped when it closes, to save memory."""

from gi.repository import Gtk

from ..keys import PAGE_FIRST, SHORTCUTS
from .widgets import box, empty_popover, fitting, label

TILES = (("add", "New tab", "new-tab"), ("window", "New window", "new-window"),
         ("private", "Private", "new-private"), ("reopen", "Reopen tab", "reopen-tab"))
SECTIONS = (
    ("This page", (
        ("search", "Find in page", "find"), ("reading", "Reading view", "reading"),
        ("speak", "Read aloud", "read-aloud"), ("translate", "Translate", "translate"),
        ("share", "Share…", "share"), ("later", "Read later", "read-later"),
        ("split", "Split view", "split"), ("mini", "Mini player", "mini-player"),
        ("print", "Print…", "print"), ("file", "Save as PDF", "save-pdf"),
        ("camera", "Screenshot", "screenshot"), ("downloads", "Save page…", "save-page"),
        ("app", "Keep as an app…", "install-app"), ("globe", "Other browser…", "open-elsewhere"),
        ("code", "Source", "source"), ("action", "Developer tools", "inspect"))),
    ("Yours", (
        ("key", "Passwords", "show-passwords"), ("person", "Addresses, cards", "show-details"),
        ("folder", "Open file…", "open-file"), ("import", "Import…", "import-data"))),
    ("Pipit", (
        ("settings", "Settings", "settings"), ("shield", "Safety check", "safety-check"),
        ("delete", "Clear data…", "clear-data"), ("info", "Help and shortcuts", "help"))),
)


KNOWN = {action: (icon, text) for icon, text, action in (
    *TILES, *(entry for _title, entries in SECTIONS for entry in entries))}


def shortcut(action):
    """The keys for an action, as a text to show."""
    keys = {**SHORTCUTS, **PAGE_FIRST}.get(action)
    if not keys:
        return ""
    _ok, key, state = Gtk.accelerator_parse(keys[0])
    return Gtk.accelerator_get_label(key, state).replace("Shift+Ctrl+", "Ctrl+Shift+")


class MainMenu(Gtk.MenuButton):
    def __init__(self, window):
        super().__init__(icon_name="pipit-menu-symbolic", has_frame=False, primary=True,
                         tooltip_text="Menu (F10)")
        self._window = window
        self._popover = Gtk.Popover()
        self._popover.connect("closed", empty_popover)
        self.set_popover(self._popover)
        self.set_create_popup_func(lambda _b: self._popover.set_child(
            fitting(self._content(), self)))

    def _button(self, content, action, *classes):
        keys = shortcut(action)
        button = Gtk.Button(child=content, has_frame=False, action_name="win." + action,
                            tooltip_text=keys or None)
        for name in classes:
            button.add_css_class(name)
        # Closing drops the button, so that has to wait until its action has run.
        button.connect_after("clicked", lambda _b: self._popover.popdown())
        return button

    def _content(self):
        tiles = box(spacing=4, homogeneous=True)
        for icon, text, action in TILES:
            tiles.append(self._button(box(True, 5, (
                Gtk.Image(icon_name=f"pipit-{icon}-symbolic", pixel_size=20),
                label(text, "small", xalign=0.5))), action, "menu-tile"))
        content = box(True, 6, (tiles, self._zoom()), margin_top=6, margin_bottom=6,
                      margin_start=6, margin_end=6)
        for title, entries in SECTIONS:
            content.append(label(title, "section", "small", margin_top=4, margin_start=8))
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=4)
            for number, (icon, text, action) in enumerate(entries):
                grid.attach(self._button(box(spacing=10, children=(
                    Gtk.Image(icon_name=f"pipit-{icon}-symbolic"), label(text))), action,
                    "menu-row"), number % 2, number // 2, 1, 1)
            content.append(grid)
        return content

    def _zoom(self):
        """Stays open while the size is changed."""
        value = label("", xalign=0.5, width_chars=5)

        def show():
            value.set_text(f"{self._window.tabs.current.zoom:.0%}")

        def button(icon, action):
            widget = Gtk.Button(icon_name=f"pipit-{icon}-symbolic", has_frame=False,
                                tooltip_text=shortcut(action), action_name="win." + action)
            widget.connect_after("clicked", lambda _b: show())
            return widget

        show()
        row = box(spacing=4, children=(
            label("Page size", margin_start=8, hexpand=True), button("minus", "zoom-out"), value,
            button("add", "zoom-in"), Gtk.Separator(orientation=Gtk.Orientation.VERTICAL),
            self._button(Gtk.Image(icon_name="pipit-fullscreen-symbolic"), "fullscreen")))
        row.add_css_class("card-row")
        return row
