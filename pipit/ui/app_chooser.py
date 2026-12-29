"""Pick another installed browser for a page."""

from gi.repository import Gio, GLib, Gtk

from .. import APP_ID
from ..web import graphics


def choose_browser(parent, uri, report):
    apps = [app for app in Gio.AppInfo.get_all_for_type("x-scheme-handler/https")
            if app.get_id() != APP_ID + ".desktop"]
    if not apps:
        report("No other browser is installed.")
        return
    dialog = Gtk.AlertDialog(message="Open this page in", modal=True, cancel_button=0,
                             buttons=["Cancel"] + [app.get_name() for app in apps])

    def answered(_dialog, result):
        try:
            choice = dialog.choose_finish(result)
        except GLib.Error:
            return
        if choice > 0:
            context = parent.get_display().get_app_launch_context()
            for name in graphics.added_variables():
                context.unsetenv(name)
            try:
                apps[choice - 1].launch_uris([uri], context)
            except GLib.Error as error:
                report(error.message)

    dialog.choose(parent, None, answered)
