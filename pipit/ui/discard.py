"""Frees widgets that nobody needs any more.

A signal that leads from a widget back to one around it keeps both alive, because Python cannot
look through GTK. Without this, every closed tab, panel or window would cost memory for good.
"""

from gi.repository import GLib, GObject, Gtk

from ..core import memory

WAIT = 3  # Seconds until the memory is freed, together with that of whatever follows
_MANY = Gtk.Box, Gtk.Grid, Gtk.ListBox, Gtk.FlowBox, Gtk.Stack, Gtk.Overlay
_timer = 0


def discard(*widgets):
    """For widgets that were taken out of their window. They may be put back at once."""
    if widgets:
        GLib.idle_add(_run, widgets, priority=GLib.PRIORITY_LOW)


def discard_when_closed(window):
    window.connect("unrealize", _closed)


def _closed(window):
    for other in Gtk.Window.list_toplevels():
        if other.get_transient_for() is not window:
            continue
        if isinstance(other, Gtk.Dialog):  # A question or the window for files
            other.response(Gtk.ResponseType.CLOSE)
        else:
            other.close()
    window.set_focus(None)  # GTK would keep the widget that had it, ...
    window.set_default_widget(None)  # ... and use these two after they were freed: a crash.
    window.set_transient_for(None)
    discard(window)


def _run(widgets):
    global _timer
    for widget in widgets:
        if not widget.get_parent():  # Or it is in use again.
            take_apart(widget)
    if _timer:
        GLib.source_remove(_timer)
    _timer = GLib.timeout_add_seconds(WAIT, _collect, priority=GLib.PRIORITY_LOW)
    return GLib.SOURCE_REMOVE


def _collect():
    global _timer
    _timer = 0
    memory.give_back()
    return GLib.SOURCE_REMOVE


def _is_ours(thing):
    return type(thing).__module__.startswith("pipit")


def _inside(widget):
    """What Pipit put into a widget. What GTK made for itself is left alone."""
    if isinstance(widget, Gtk.Paned):
        return [child for child in (widget.get_start_child(), widget.get_end_child()) if child]
    children, child = [], widget.get_first_child()
    while child:
        children.append(child)
        child = child.get_next_sibling()
    if not isinstance(widget, _MANY):
        children = [child for child in children if isinstance(child, Gtk.Popover)
                    and _is_ours(child)]
        if hasattr(widget, "get_child") and widget.get_child():
            children.append(widget.get_child())
        if isinstance(widget, Gtk.Window) and widget.get_titlebar():
            children.append(widget.get_titlebar())
    return children


def take_apart(widget):
    """Separate a widget from everything in it, and everything from its signals."""
    if isinstance(widget, Gtk.PopoverMenu) or widget.__gtype__.name == "WebKitWebView":
        return
    if hasattr(widget, "let_go"):
        for part in widget.let_go() or ():
            take_apart(part)
    if isinstance(widget, Gtk.MenuButton):
        widget.set_create_popup_func(None)
        popover = widget.get_popover()
        if popover:
            take_apart(popover)
            widget.set_popover(None)
    for child in _inside(widget):
        take_apart(child)
        if isinstance(child, Gtk.Popover):
            child.unparent()
        elif isinstance(widget, Gtk.Paned):
            if child is widget.get_start_child():
                widget.set_start_child(None)
            else:
                widget.set_end_child(None)
        elif isinstance(widget, Gtk.Overlay) and child is not widget.get_child():
            widget.remove_overlay(child)
        elif isinstance(widget, Gtk.Window) and child is widget.get_titlebar():
            widget.set_titlebar(None)
        elif hasattr(widget, "set_child"):
            widget.set_child(None)
        else:
            widget.remove(child)
    if isinstance(widget, Gtk.ScrolledWindow):
        for adjustment in (widget.get_hadjustment(), widget.get_vadjustment()):
            GObject.signal_handlers_destroy(adjustment)
    for controller in list(widget.observe_controllers()):
        GObject.signal_handlers_destroy(controller)
    if _is_ours(widget.get_layout_manager()):
        widget.set_layout_manager(None)
