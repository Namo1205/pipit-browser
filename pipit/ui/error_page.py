"""Shown in place of a page that failed."""

from gi.repository import Gtk

from .widgets import box, label


class ErrorPage(Gtk.Box):
    def __init__(self, heading, detail, retry, extra=None):
        """`retry` and the optional `extra` are (text, action) for the buttons."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True,
                         vexpand=True, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.add_css_class("error-page")
        buttons = box(spacing=8, halign=Gtk.Align.CENTER, margin_top=8)
        for text, run in filter(None, (extra, retry)):
            button = Gtk.Button(label=text, has_frame=text == retry[0])
            button.connect("clicked", lambda _b, run=run: run())
            buttons.append(button)
        button.add_css_class("suggested-action")
        self.button = button  # For the keyboard: always the safe one
        for widget in (
                Gtk.Image(icon_name="pipit-warning-symbolic", pixel_size=40),
                label(heading, "big-title", xalign=0.5, wrap=True),
                label(detail, wrap=True, max_width_chars=60, xalign=0.5,
                      justify=Gtk.Justification.CENTER, selectable=True, focusable=False),
                buttons):
            self.append(widget)
