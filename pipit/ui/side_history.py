"""Panel with the pages visited, by day."""

import time

from gi.repository import Gtk

from ..core import address
from .side import SidePanel
from .widgets import (box, clear, follow, icon_button, label, scrolled, short_label, site_icon,
                      text_button)

PAGE = 120  # Entries shown at once
CLOSED = 6  # So many of the things closed last


def day_name(when, now=None):
    """Today, Yesterday, or the date."""
    then, today = time.localtime(when), time.localtime(now)
    days = (time.mktime((*today[:3], 12, 0, 0, 0, 0, -1))
            - time.mktime((*then[:3], 12, 0, 0, 0, 0, -1))) / 86400
    if round(days) in (0, 1):
        return "Yesterday" if round(days) else "Today"
    text = time.strftime("%A", then) + f", {then.tm_mday} " + time.strftime("%B", then)
    return text if then.tm_year == today.tm_year else f"{text} {then.tm_year}"


class Panel(SidePanel):
    TITLE = "History"

    def __init__(self, window):
        super().__init__(window)
        self._shown = PAGE
        self.tools.append(icon_button("delete", "Clear data…", window.show_clear_data))
        self.search = Gtk.SearchEntry(placeholder_text="Search the pages you visited")
        self.search.connect("search-changed", lambda _e: self._search())
        self.search.connect("stop-search", lambda _e: window.side.close())
        self._closed, self._rows = box(True, 1), box(True, 1)
        self.append(self.search)
        self.append(scrolled(box(True, 0, (self._closed, self._rows)), vexpand=True))
        follow(self, window.tabs, "arranged", lambda _t: self._show_closed())
        self.fill()

    def focus(self):
        self.search.grab_focus()

    def _search(self):
        self._shown = PAGE
        self.fill()

    def _show_closed(self):
        clear(self._closed)
        things = [] if self.search.get_text() else self.window.closed_things()[:CLOSED]
        if things:
            self._closed.append(label("Closed lately", "section", margin_top=8, margin_bottom=2))
        for title, uri, reopen in things:
            button = Gtk.Button(has_frame=False, tooltip_text=f"Open again: {uri or title}",
                                child=box(spacing=8, children=(
                                    site_icon(self.window.icons.path(uri)) if uri else
                                    Gtk.Image(icon_name="pipit-window-symbolic"),
                                    short_label(title, 32))))
            button.add_css_class("menu-row")
            button.connect("clicked", lambda _b, run=reopen: run())
            self._closed.append(button)

    def fill(self):
        self._show_closed()
        clear(self._rows)
        found = self.window.history.recent(self.search.get_text(), self._shown + 1)
        day = ""
        for item in found[:self._shown]:
            if day_name(item["time"]) != day:
                day = day_name(item["time"])
                self._rows.append(label(day, "section", margin_top=8, margin_bottom=2))
            self._rows.append(self._row(item))
        if not found:
            self._rows.append(label("Nothing to show.", "muted", xalign=0.5, margin_top=24))
        elif len(found) > self._shown:
            self._rows.append(text_button("Show more", self._more, margin_top=8))

    def _more(self):
        self._shown += PAGE
        self.fill()

    def _row(self, item):
        window, url = self.window, item["url"]
        clock = time.strftime("%H:%M", time.localtime(item["time"]))
        open_it = Gtk.Button(has_frame=False, hexpand=True, tooltip_text=url,
                             child=box(spacing=8, children=(
                                 site_icon(window.icons.path(url)),
                                 box(True, 0, (
                                     short_label(item["title"], 30),
                                     short_label(f"{clock} · {address.host_of(url)}", 30,
                                                 "muted", "small")), hexpand=True))))
        open_it.add_css_class("menu-row")
        window.open_by_click(open_it, url)
        row = box(children=(open_it,))
        if not window.private:
            row.append(icon_button("close", "Remove from the history", lambda: (
                window.history.remove(url), self._rows.remove(row))))
        return row
