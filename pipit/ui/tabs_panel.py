"""List of open tabs, with the memory they use."""

import os
import threading

from gi.repository import GLib, Gtk

from ..core import address, memory
from .widgets import box, label, short_label


class TabsPanel(Gtk.MenuButton):
    """`tabs()` lists (tab, asleep, current); `select(tab)`; `sleep()` returns a count."""

    def __init__(self, tabs, select, sleep):
        super().__init__(icon_name="view-list-symbolic", has_frame=False,
                         tooltip_text="All tabs and memory (Ctrl+Shift+A)")
        self._tabs, self._select, self._sleep = tabs, select, sleep
        self._search = Gtk.SearchEntry(placeholder_text="Find a tab")
        self._search.connect("search-changed", lambda _e: self._fill())
        self._search.connect("stop-search", lambda _e: self.popdown())
        self._search.connect("activate", lambda _e: self._open_first())
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._list.connect("row-activated", lambda _l, row: self._open(row))
        self._memory = label("", "muted", hexpand=True)
        button = Gtk.Button(label="Put others to sleep")
        button.connect("clicked", self._on_sleep)
        content = box(True, 10, (
            self._search,
            Gtk.ScrolledWindow(child=self._list, propagate_natural_height=True, width_request=380,
                               max_content_height=380, hscrollbar_policy=Gtk.PolicyType.NEVER),
            box(spacing=12, children=(self._memory, button))),
            margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        popover = Gtk.Popover(child=content)
        popover.connect("show", lambda _p: self._on_show())
        self.set_popover(popover)

    def _on_show(self):
        self._search.set_text("")
        self._fill()
        self._measure()

    def _fill(self):
        words = self._search.get_text().lower().split()
        self._list.remove_all()
        for tab, asleep, current in self._tabs():
            if not all(word in (tab.title + " " + tab.uri).lower() for word in words):
                continue
            site = address.host_of(tab.uri)
            state = "Asleep" if asleep else "This tab" if current else ""
            row = Gtk.ListBoxRow(child=box(spacing=12, margin_top=6, margin_bottom=6, children=(
                box(True, 0, (short_label(tab.title, 38), short_label(site, 38, "muted")),
                    hexpand=True),
                label(state, "section" if current else "muted"))))
            row.tab = tab
            self._list.append(row)

    def _measure(self):
        """Counting takes a moment with many tabs, so do it in a thread."""
        self._memory.set_text("Measuring memory…")

        def work():
            total, _rows = memory.report(os.getpid())
            GLib.idle_add(lambda: self._memory.set_text(f"Pipit is using {total:.0f} MB") and False)

        threading.Thread(target=work, daemon=True).start()

    def _on_sleep(self, _button):
        self._sleep()
        self._fill()
        GLib.timeout_add(1200, lambda: self._measure() and False)

    def _open_first(self):
        row = self._list.get_row_at_index(0)
        if row:
            self._open(row)

    def _open(self, row):
        self.popdown()
        self._select(row.tab)
