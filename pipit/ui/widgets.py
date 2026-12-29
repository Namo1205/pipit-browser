"""Small helpers shared by the interface."""

from gi.repository import Gtk, Pango


def label(text, *classes, **properties):
    widget = Gtk.Label(label=text, **{"xalign": 0, **properties})
    for name in classes:
        widget.add_css_class(name)
    return widget


def short_label(text, width, *classes, **properties):
    """A label cut off with an ellipsis after about `width` characters."""
    return label(text, *classes, ellipsize=Pango.EllipsizeMode.END, max_width_chars=width,
                 **properties)


def box(vertical=False, spacing=0, children=(), **properties):
    orientation = Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL
    widget = Gtk.Box(orientation=orientation, spacing=spacing, **properties)
    for child in children:
        widget.append(child)
    return widget
