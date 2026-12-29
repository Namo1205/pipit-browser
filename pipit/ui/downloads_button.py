"""Toolbar button listing this session's downloads."""

import os

from gi.repository import Gtk, Pango

from . import launch


class DownloadsButton(Gtk.MenuButton):
    def __init__(self):
        super().__init__(icon_name="folder-download-symbolic", visible=False,
                         tooltip_text="Downloads (Ctrl+J)")
        self._list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scroller = Gtk.ScrolledWindow(child=self._list, propagate_natural_height=True,
                                      max_content_height=360, width_request=340,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.set_popover(Gtk.Popover(child=scroller))

        self._items = []

    def add(self, item):
        """Show the button, highlighted while downloads run.

        The list does not open by itself: it would take the next click.
        """
        self._items.append(item)
        self._list.prepend(_Row(item))
        item.connect("changed", self._highlight)
        self._highlight()
        self.set_visible(True)

    def _highlight(self, *_):
        active = any(item.state == "active" for item in self._items)
        (self.add_css_class if active else self.remove_css_class)("downloading")


class _Row(Gtk.Box):
    def __init__(self, item):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._item = item
        self._name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE,
                               max_width_chars=40)
        self._bar = Gtk.ProgressBar()
        self._status = Gtk.Label(xalign=0, hexpand=True, wrap=True, max_width_chars=30)
        self._status.add_css_class("muted")
        self._button = Gtk.Button()
        self._button.connect("clicked", self._on_clicked)
        bottom = Gtk.Box(spacing=8)
        bottom.append(self._status)
        bottom.append(self._button)
        for widget in (self._name, self._bar, bottom):
            self.append(widget)
        item.connect("changed", self._update)
        self._update(item)

    def _update(self, item):
        self._name.set_text(item.name)
        active = item.state == "active"
        self._bar.set_visible(active)
        self._bar.set_fraction(item.progress)
        self._status.set_text({
            "active": f"{int(item.progress * 100)}%",
            "done": "Finished",
            "cancelled": "Cancelled",
            "failed": f"Failed: {item.error}",
        }[item.state])
        self._button.set_label("Cancel" if active else "Open folder")
        self._button.set_visible(active or item.state == "done")

    def _on_clicked(self, _button):
        if self._item.state == "active":
            self._item.cancel()
        else:
            launch.open_folder(os.path.dirname(self._item.path))
