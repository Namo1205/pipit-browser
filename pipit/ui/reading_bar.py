"""Bar above the reading view: how the text looks, reading it aloud, and the way back."""

from gi.repository import Gtk

from ..core.settings import CHOICES, LIMITS
from .widgets import box, icon_button, label

FONTS = {"serif": "Serif", "sans-serif": "Plain"}
SPACES = ((140, "Lines close"), (165, "Lines as usual"), (200, "Lines apart"))
GROUNDS = {"like Pipit": "Like Pipit", "light": "Light", "sepia": "Paper", "dark": "Dark"}


class ReadingBar(Gtk.Box):
    """Made for the first page read and dropped with the last one."""

    def __init__(self, window):
        super().__init__(spacing=14)
        self.add_css_class("reading-bar")
        self._window = window
        settings = window.settings
        self._size = label("", width_chars=3, xalign=0.5)
        self.append(box(spacing=2, children=(
            icon_button("minus", "Smaller text", lambda: self._resize(-1)), self._size,
            icon_button("add", "Larger text", lambda: self._resize(1)))))
        self.append(self._picks("reading_font", FONTS, lambda value, name: label(
            name, "reading-" + value, xalign=0.5)))
        self.append(self._picks("reading_ground", GROUNDS, lambda value, _name: label(
            "", "dot", "reading-" + value.replace(" ", "-"), halign=Gtk.Align.CENTER,
            valign=Gtk.Align.CENTER), "colour"))
        spaces = Gtk.DropDown.new_from_strings([name for _space, name in SPACES])
        spaces.set_selected(min(range(len(SPACES)), key=lambda n: abs(
            SPACES[n][0] - settings["reading_space"])))
        spaces.connect("notify::selected", lambda d, _p: self._set(
            "reading_space", SPACES[d.get_selected()][0]))
        self.append(spaces)
        self.append(Gtk.Box(hexpand=True))
        self.append(box(spacing=2, children=(
            icon_button("speak", "Read aloud (Ctrl+Shift+U)", window.tools.read_aloud),
            icon_button("print", "Print (Ctrl+P)", window.tools.print_page),
            icon_button("close", "Back to the page (Ctrl+Alt+R)", lambda:
                        window.activate_action("win.reading", None)))))
        self._show_size()

    def _picks(self, key, names, make, *classes):
        """A row of choices of which one is down."""
        row, first = box(spacing=2, valign=Gtk.Align.CENTER), None
        for value in CHOICES[key]:
            pick = Gtk.ToggleButton(child=make(value, names[value]), tooltip_text=names[value],
                                    active=self._window.settings[key] == value, group=first,
                                    has_frame=False)
            for name in classes:
                pick.add_css_class(name)
            pick.connect("toggled", lambda b, v=value: b.get_active() and self._set(key, v))
            first = first or pick
            row.append(pick)
        return row

    def _show_size(self):
        self._size.set_text(str(self._window.settings["reading_size"]))

    def _resize(self, step):
        least, most = LIMITS["reading_size"]
        self._set("reading_size", min(max(self._window.settings["reading_size"] + step, least),
                                      most))
        self._show_size()

    def _set(self, key, value):
        self._window.settings[key] = value
        for tab in self._window.tabs.all():
            tab.restyle_reading()
