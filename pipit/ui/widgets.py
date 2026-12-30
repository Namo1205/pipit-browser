"""Small helpers shared by the interface."""

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

from .discard import discard, discard_when_closed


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


def icon_button(icon, tip, run, *classes, **properties):
    """A flat button with one of Pipit's own icons: tools/make_icons.py lists them."""
    button = Gtk.Button(icon_name=f"pipit-{icon}-symbolic", tooltip_text=tip, has_frame=False,
                        focus_on_click=False, valign=Gtk.Align.CENTER, **properties)
    for name in classes:
        button.add_css_class(name)
    button.connect("clicked", lambda _b: run())
    return button


def text_button(text, run, *classes, **properties):
    button = Gtk.Button(label=text, **properties)
    for name in classes:
        button.add_css_class(name)
    button.connect("clicked", lambda _b: run())
    return button


def scrolled(child, **properties):
    return Gtk.ScrolledWindow(child=child, hscrollbar_policy=Gtk.PolicyType.NEVER, **properties)


class _Centred(Gtk.LayoutManager):
    def __init__(self, width):
        super().__init__()
        self._width = width

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        across = orientation == Gtk.Orientation.HORIZONTAL
        size = -1 if across or for_size < 0 else min(for_size, self._width)
        least, usual, _a, _b = widget.get_first_child().measure(orientation, size)
        return least, min(max(least, self._width), usual) if across else usual, -1, -1

    def do_allocate(self, widget, width, height, _baseline):
        child = widget.get_first_child()
        area = Gdk.Rectangle()
        area.width = max(min(width, self._width),
                         child.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
        area.x, area.height = max((width - area.width) // 2, 0), height
        child.size_allocate(area, -1)


def centred(child, width):
    """A box that keeps its child in the middle, at most `width` wide."""
    holder = Gtk.Box()
    holder.append(child)
    holder.set_layout_manager(_Centred(width))
    return holder


def clear(container):
    gone = []
    while child := container.get_first_child():
        container.remove(child)
        gone.append(child)
    discard(*gone)


def site_icon(path, size=16):
    """The picture in a file, scaled down when read to save memory, or a globe."""
    image = Gtk.Image(pixel_size=size)
    try:
        if not path:
            raise FileNotFoundError
        picture = GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), size * 2, size * 2)
        image.set_from_paintable(Gdk.Texture.new_for_pixbuf(picture))
    except (GLib.Error, FileNotFoundError):
        image.set_from_icon_name("pipit-globe-symbolic")
    return image


def fitting(child, near):
    """For a popover at `near`: scrolls what is higher than the screen. GTK would not
    open it at all."""
    display = near.get_display()
    surface = near.get_native().get_surface()
    monitor = display.get_monitor_at_surface(surface) if surface else None
    height = monitor.get_geometry().height if monitor else 700
    return scrolled(child, propagate_natural_height=True, propagate_natural_width=True,
                    max_content_height=max(height - 170, 240))


def empty_popover(popover):
    child = popover.get_child()
    popover.set_child(None)
    if child:
        discard(child)


def show_popover(popover, parent, area=None):
    """Open a popover at a widget that has none of its own, for one use."""
    popover.set_parent(parent)
    if area:
        popover.set_pointing_to(area)
    popover.connect("closed", lambda p: GLib.idle_add(
        lambda: (p.unparent(), discard(p)) and False))
    popover.popup()


def context_menu(parent, sections, area=None):
    """A menu from sections of (text, action, enabled). An action may be sections again."""
    group = Gio.SimpleActionGroup()

    def build(sections):
        menu = Gio.Menu()
        for section in sections:
            part = Gio.Menu()
            for text, run, enabled in section:
                text = text.replace("_", "__")  # One alone would mark a letter as a key.
                if not callable(run):
                    part.append_submenu(text, build(run))
                    continue
                action = Gio.SimpleAction.new(f"item{len(group.list_actions())}", None)
                action.set_enabled(enabled)
                # Later than the menu's removal, because it may replace `parent`.
                action.connect("activate", lambda _a, _p, run=run: GLib.idle_add(
                    lambda: bool(run()) and False, priority=GLib.PRIORITY_LOW))
                group.add_action(action)
                part.append(text, "here." + action.get_name())
            menu.append_section(None, part)
        return menu

    popover = Gtk.PopoverMenu.new_from_model(build(sections))
    popover.insert_action_group("here", group)
    show_popover(popover, parent, area)
    return popover


def area_of(widget, parent):
    """Where a widget is inside one of its parents, as a rectangle for a popover."""
    found, bounds = widget.compute_bounds(parent)
    if not found:
        return None
    area = Gdk.Rectangle()
    area.x, area.y = int(bounds.get_x()), int(bounds.get_y())
    area.width, area.height = int(bounds.get_width()), int(bounds.get_height())
    return area


def follow(widget, source, signal, run):
    """Run on a signal of `source` for as long as the widget is in a window."""
    handler = source.connect(signal, run)

    def stop(_widget):
        if source.handler_is_connected(handler):
            source.disconnect(handler)

    widget.connect("unrealize", stop)


def set_class(widget, name, on):
    (widget.add_css_class if on else widget.remove_css_class)(name)


def as_dialog(window):
    """Escape closes the window, and closing it frees its memory."""
    discard_when_closed(window)
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape
                 and (window.close() or True))
    window.add_controller(keys)
