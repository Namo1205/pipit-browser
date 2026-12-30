"""Notices a page that does not answer a click.

WebKit does so itself, but not if the mouse has moved over the page before the click: it then
waits for an answer to that first, without counting the time.
"""

from gi.repository import GLib, Gtk

from .reader import WORLD

ASK_MS = 700  # After a click, because the page may get stuck on that click
PATIENCE = 4  # Seconds


def _asks(view):
    """Is a question of the page itself open? The page also stands still until it is answered."""
    child = view.get_first_child()
    while child and "Dialog" not in child.__gtype__.name:
        child = child.get_next_sibling()
    return bool(child)


def watch(view, on_change):
    """Calls `on_change(view, True)` when a page hangs, and with False when it answers again."""
    waiting = {}  # Its timer, from a click until the page has answered

    def pressed(gesture, *_):
        view = gesture.get_widget()  # Not the one above, which would then never be freed.
        if view and not waiting:
            waiting["timer"] = GLib.timeout_add(ASK_MS, ask, view)

    def ask(view):
        if view.get_parent():
            waiting["timer"] = GLib.timeout_add_seconds(PATIENCE, late, view)
            view.evaluate_javascript("0", -1, WORLD, None, None, answered)
        else:
            waiting.clear()  # Closed meanwhile
        return GLib.SOURCE_REMOVE

    def late(view):
        waiting["timer"] = 0
        if not _asks(view):
            on_change(view, True)
        return GLib.SOURCE_REMOVE

    def answered(view, _result):
        timer = waiting.pop("timer", 0)
        if timer:
            GLib.source_remove(timer)
        else:
            on_change(view, False)

    click = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    click.connect("pressed", pressed)
    view.add_controller(click)
