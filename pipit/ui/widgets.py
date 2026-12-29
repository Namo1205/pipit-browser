"""Small helpers shared by the interface."""

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango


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


def clear(container):
    while child := container.get_first_child():
        container.remove(child)


def site_icon(path, size=16):
    """The picture in a file, scaled down when read to save memory, or a globe."""
    image = Gtk.Image(pixel_size=size)
    try:
        if not path:
            raise FileNotFoundError
        picture = GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), size * 2, size * 2)
        image.set_from_paintable(Gdk.Texture.new_for_pixbuf(picture))
    except (GLib.Error, FileNotFoundError):
        image.set_from_icon_name("web-browser-symbolic")
    return image


def show_popover(popover, parent, area=None):
    """Open a popover at a widget that has none of its own, for one use."""
    popover.set_parent(parent)
    if area:
        popover.set_pointing_to(area)
    popover.connect("closed", lambda p: GLib.idle_add(lambda: p.unparent() and False))
    popover.popup()


def context_menu(parent, sections, area=None):
    """A menu from sections of (text, action, enabled)."""
    menu, group = Gio.Menu(), Gio.SimpleActionGroup()
    for section in sections:
        part = Gio.Menu()
        for text, run, enabled in section:
            action = Gio.SimpleAction.new(f"item{len(group.list_actions())}", None)
            action.set_enabled(enabled)
            # Later than the menu's removal, because it may replace `parent`.
            action.connect("activate", lambda _a, _p, run=run: GLib.idle_add(
                lambda: bool(run()) and False, priority=GLib.PRIORITY_LOW))
            group.add_action(action)
            part.append(text, "here." + action.get_name())
        menu.append_section(None, part)
    popover = Gtk.PopoverMenu.new_from_model(menu)
    popover.insert_action_group("here", group)
    show_popover(popover, parent, area)
    return popover


def close_on_escape(window):
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape
                 and (window.close() or True))
    window.add_controller(keys)
