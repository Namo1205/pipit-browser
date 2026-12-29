"""Shown in place of a page that failed."""

from gi.repository import Gtk


class ErrorPage(Gtk.Box):
    def __init__(self, heading, detail, on_retry, extra=None):
        """`extra` is an optional (label, callback) for a second button."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True,
                         vexpand=True, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.add_css_class("error-page")
        title = Gtk.Label(label=heading, wrap=True)
        title.add_css_class("error-title")
        button = Gtk.Button(label="Reload", halign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _button: on_retry())
        self.append(title)
        self.append(Gtk.Label(label=detail, wrap=True, max_width_chars=60,
                              justify=Gtk.Justification.CENTER, selectable=True,
                              focusable=False))
        self.append(button)
        if extra:
            label, callback = extra
            second = Gtk.Button(label=label, has_frame=False, halign=Gtk.Align.CENTER)
            second.connect("clicked", lambda _button: callback())
            self.append(second)
