"""Pipit's own light and dark look, whatever the desktop uses."""

from pathlib import Path

from gi.repository import Gdk, Gtk

DATA = Path(__file__).parent.parent / "data"
_colours = Gtk.CssProvider()


def install(dark):
    display = Gdk.Display.get_default()
    style = Gtk.CssProvider()
    style.load_from_path(str(DATA / "style.css"))
    for provider in (_colours, style):
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    apply(dark)


def apply(dark):
    """Web pages that offer a dark version follow this too."""
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-theme-name", "Default")
    settings.set_property("gtk-application-prefer-dark-theme", dark)
    _colours.load_from_path(str(DATA / ("dark.css" if dark else "light.css")))
