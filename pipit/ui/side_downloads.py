"""Panel with running and finished downloads."""

import os
import time

from gi.repository import Gio, GLib, Gtk, Pango

from ..core import address, filenames
from . import launch
from .discard import discard
from .side import SidePanel
from .widgets import box, clear, context_menu, icon_button, label, scrolled, short_label


def size_text(count):
    for unit in ("B", "KB", "MB", "GB"):
        if count < 1000 or unit == "GB":
            return f"{count:.0f} {unit}" if unit in ("B", "KB") else f"{count:.1f} {unit}"
        count /= 1000
    return ""


def time_text(seconds):
    if seconds < 60:
        return f"{seconds:.0f} s left"
    return f"{seconds / 60:.0f} min left" if seconds < 5400 else f"{seconds / 3600:.1f} h left"


def open_file(window, entry):
    """Open a finished download in its program. Asks first if it is a program itself."""
    name = os.path.basename(entry["path"])

    def run():
        error = launch.open_folder(entry["path"])
        if error:
            window.toast(error)

    # Ubuntu looks into files whose name says nothing, and could find a program there.
    unknown = Gio.content_type_guess(name, None)[0] == "application/octet-stream"
    if unknown or filenames.is_program(name):
        window.ask(f"Open {name}?", "This file can change your computer. Open it only if you "
                   f"trust {address.host_of(entry['url']) or 'where it is from'}.", "Open", run)
    else:
        run()


class Panel(SidePanel):
    TITLE = "Downloads"

    def __init__(self, window):
        super().__init__(window)
        self.tools.append(icon_button("folder", "Open the folder", window.open_downloads_folder))
        self.tools.append(icon_button("delete", "Empty this list. The files stay.", self._clear))
        self.search = Gtk.SearchEntry(placeholder_text="Search downloads")
        self.search.connect("search-changed", lambda _e: self.fill())
        self.search.connect("stop-search", lambda _e: window.side.close())
        self._rows = box(True, 4)
        self.append(self.search)
        self.append(scrolled(self._rows, vexpand=True))
        self.fill()

    def fill(self):
        clear(self._rows)
        words = self.search.get_text().lower().split()
        for item in reversed(self.window.active_downloads()):
            self._rows.append(_Running(item))
        for entry in self.window.finished_downloads():
            if all(word in (entry["path"] + entry["url"]).lower() for word in words):
                self._rows.append(self._finished(entry))
        if not self._rows.get_first_child():
            self._rows.append(label("Nothing to show.", "muted", xalign=0.5, margin_top=24))

    def _clear(self):
        self.window.forget_downloads()
        self.fill()

    def _finished(self, entry):
        window, path = self.window, entry["path"]
        done, there = entry["state"] == "done", os.path.exists(path)
        when = time.strftime("%d %b %H:%M", time.localtime(entry["time"]))
        detail = " · ".join(filter(None, (
            size_text(entry["size"]) if done else {"failed": "Failed: " + entry["error"]}.get(
                entry["state"], "Cancelled"),
            "" if there or not done else "moved or deleted",
            address.host_of(entry["url"]), when)))
        name = Gtk.Button(has_frame=False, hexpand=True, sensitive=there and done,
                          tooltip_text=path, child=box(spacing=8, children=(
                              Gtk.Image(icon_name="pipit-file-symbolic"),
                              box(True, 0, (
                                  short_label(os.path.basename(path), 26),
                                  short_label(detail, 32, "muted", "small")), hexpand=True))))
        name.add_css_class("menu-row")
        name.connect("clicked", lambda _b: self._open(entry))
        row = box(children=(name,))
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_: self._menu(entry, row, there and done))
        row.add_controller(right)
        if there and done:
            row.append(icon_button("folder", "Show in its folder",
                                   lambda: launch.show_file(path)))
        elif entry["url"].startswith(("http://", "https://")):
            row.append(icon_button("reload", "Download again",
                                   lambda: window.download(entry["url"])))
        row.append(icon_button("close", "Remove from this list", lambda: (
            window.forget_downloads(entry), self._rows.remove(row), discard(row))))
        return row

    def _open(self, entry):
        open_file(self.window, entry)

    def _menu(self, entry, row, there):
        window, path = self.window, entry["path"]
        kind, kinds = filenames.kind(path), window.settings["open_kinds"]

        def trash():
            try:
                Gio.File.new_for_path(path).trash()
            except GLib.Error as error:
                window.report(error.message)
                return
            window.forget_downloads(entry)
            self.fill()

        def switch():
            window.settings["open_kinds"] = [k for k in kinds if k != kind] if kind in kinds \
                else [*kinds, kind]

        context_menu(row, (
            (("Open", lambda: self._open(entry), there),
             ("Show in its folder", lambda: launch.show_file(path), there)),
            ((f"Do not open .{kind} files by themselves" if kind in kinds else
              f"Always open .{kind} files", switch, True),) if kind else (),
            (("Copy the address", lambda: window.copy(entry["url"], "The address was copied"),
              bool(entry["url"])),
             ("Move the file to the trash", trash, there))))


class _Running(Gtk.Box):
    def __init__(self, item):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=8,
                         margin_top=4, margin_bottom=8)
        self._name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=30)
        self._bar = Gtk.ProgressBar()
        self._status = label("", "muted", "small", hexpand=True)
        then_open = Gtk.ToggleButton(icon_name="pipit-share-symbolic", has_frame=False,
                                     active=item.open_when_done, focus_on_click=False,
                                     tooltip_text="Open it when it is finished")
        then_open.connect("toggled", lambda b: setattr(item, "open_when_done", b.get_active()))
        cancel = icon_button("close", "Cancel", item.cancel)
        for widget in (self._name, self._bar, box(children=(self._status, then_open, cancel))):
            self.append(widget)
        handler = item.connect("changed", self._update)
        self.connect("unrealize", lambda _w: item.disconnect(handler))
        self._update(item)

    def _update(self, item):
        self._name.set_text(item.name)
        if item.total:
            self._bar.set_fraction(item.progress)
        else:
            self._bar.pulse()
        parts = [f"{size_text(item.received)} of {size_text(item.total)}" if item.total else
                 size_text(item.received)]
        if item.speed:
            parts.append(f"{size_text(item.speed)}/s")
            if item.total:
                parts.append(time_text((item.total - item.received) / item.speed))
        self._status.set_text(" · ".join(parts))
