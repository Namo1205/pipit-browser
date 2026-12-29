"""Open things in other applications."""

from gi.repository import Gdk, Gio, GLib

from ..web import graphics


def open_uri(uri):
    """Open in the user's default app. Returns an error message or ''."""
    context = Gdk.Display.get_default().get_app_launch_context()
    for name in graphics.added_variables():
        context.unsetenv(name)
    try:
        Gio.AppInfo.launch_default_for_uri(uri, context)
        return ""
    except GLib.Error as error:
        return error.message


def open_folder(path):
    return open_uri(Gio.File.new_for_path(path).get_uri())
