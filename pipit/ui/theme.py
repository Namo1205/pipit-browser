"""Pipit's own look, in light and dark, whatever the desktop uses."""

from pathlib import Path

from gi.repository import Gdk, Gio, Gtk

DATA = Path(__file__).parent.parent / "data"
THEMES = {"light": "Light", "dark": "Dark", "system": "Like the desktop"}
ACCENTS = {  # On light and on dark ground
    "Lake": ("#1f6f8b", "#6fbcd6"),
    "Moss": ("#2f6b3c", "#86c793"),
    "Plum": ("#6b4a9c", "#bda3e6"),
    "Berry": ("#9b2f55", "#eb9ab5"),
    "Clay": ("#8f4a22", "#e5a983"),
    "Slate": ("#45576b", "#a9bacb"),
}
_colours = Gtk.CssProvider()
_desktop = None  # Its settings, if it says whether it is dark


def install(theme, accent):
    global _desktop
    display = Gdk.Display.get_default()
    Gtk.IconTheme.get_for_display(display).add_search_path(str(DATA / "icons"))
    style = Gtk.CssProvider()
    style.load_from_path(str(DATA / "style.css"))
    for provider in (_colours, style):
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    name, key = "org.gnome.desktop.interface", "color-scheme"
    schema = Gio.SettingsSchemaSource.get_default().lookup(name, True)
    if schema and schema.has_key(key):
        _desktop = Gio.Settings.new(name)
        _desktop.connect(f"changed::{key}", lambda *_: _desktop.used and apply("system", accent))
        _desktop.used = False
    apply(theme, accent)


def is_dark(theme):
    if theme == "system":
        return bool(_desktop) and _desktop.get_string("color-scheme") == "prefer-dark"
    return theme == "dark"


def apply(theme, accent):
    """Web pages that offer a dark version follow this too."""
    dark = is_dark(theme)
    if _desktop:
        _desktop.used = theme == "system"
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-theme-name", "Default")
    settings.set_property("gtk-application-prefer-dark-theme", dark)
    colour = ACCENTS.get(accent, ACCENTS["Lake"])[dark]
    ground = (DATA / ("dark.css" if dark else "light.css")).read_text(encoding="utf-8")
    _colours.load_from_string(f"@define-color pipit_accent {colour};\n{ground}")
