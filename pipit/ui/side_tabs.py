"""Panel with the tabs of this window, of the others, and those closed or put away."""

from gi.repository import Gtk

from ..core import address
from .side import SidePanel
from .tab_views import TabList
from .widgets import box, clear, follow, icon_button, label, scrolled, short_label, site_icon

CLOSED_SHOWN = 8


class Panel(SidePanel):
    TITLE = "Tabs"

    def __init__(self, window):
        super().__init__(window)
        self._manager = window.tabs
        self.tools.append(icon_button("add", "New tab (Ctrl+T)", window.open_tab))
        self.tools.append(icon_button("sleep", "Put all other tabs to sleep", self._sleep))
        self.search = Gtk.SearchEntry(placeholder_text="Find a tab")
        self.search.connect("search-changed", lambda _e: self._filter())
        self.search.connect("stop-search", lambda _e: window.side.close())
        self.search.connect("activate", lambda _e: self.open_first())
        self.list = TabList(window.tabs)
        self._more = box(True, 2)
        self.append(self.search)
        self.append(scrolled(box(True, 6, (self.list, self._more)), vexpand=True))
        follow(self, window.tabs, "arranged", lambda _m: self._fill())
        self._fill()

    def focus(self):
        self.search.grab_focus()

    def _words(self):
        return self.search.get_text().lower().split()

    def _matches(self, title, uri):
        return all(word in f"{title} {uri}".lower() for word in self._words())

    def _filter(self):
        self.list.show_only(lambda tab: self._matches(tab.title, tab.uri))
        self._fill()

    def open_first(self):
        """For the Enter key in the search field."""
        tab = self.list.first()
        if tab:
            self._manager.show(tab)
        elif self._more.get_first_child():
            button = self._more.get_first_child().get_next_sibling()
            if isinstance(button, Gtk.Button):
                button.emit("clicked")

    def _sleep(self):
        count = self._manager.sleep_others()
        self.window.toast(f"{count} tab{'s' if count != 1 else ''} put to sleep" if count else
                          "No tab could be put to sleep")

    def _fill(self):
        """What is below the tabs."""
        clear(self._more)
        window = self.window
        elsewhere = [(other, tab) for other in window.sisters() for tab in other.tabs.all()
                     if tab.uri and self._matches(tab.title, tab.uri)]
        self._section("In other windows", [
            self._row(tab.title, tab.uri, lambda o=other, t=tab: (o.tabs.show(t), o.present()))
            for other, tab in elsewhere[:30]])
        self._section("Put away for later", [
            self._group(group) for group in window.put_away_groups()
            if self._matches(group["name"], " ".join(t["title"] for t in group["tabs"]))])
        closed = list(enumerate(self._manager.closed))[::-1]
        closed = [(n, title, uri) for n, ((uri, title, _session), _group) in closed
                  if self._matches(title, uri)]
        self._section("Closed a moment ago", [
            self._row(title, uri, lambda n=number: self._manager.reopen(n))
            for number, title, uri in closed[:CLOSED_SHOWN]])

    def _section(self, title, rows):
        if rows:
            self._more.append(label(title, "muted", "small", margin_top=10, margin_start=4))
            for row in rows:
                self._more.append(row)

    def _row(self, title, uri, run):
        button = Gtk.Button(has_frame=False, tooltip_text=uri, child=box(spacing=8, children=(
            site_icon(self.window.icons.path(uri)),
            short_label(title, 30), short_label(address.host_of(uri), 16, "muted", "small"))))
        button.add_css_class("menu-row")
        button.connect("clicked", lambda _b: run())
        return button

    def _group(self, group):
        count = len(group["tabs"])
        name = group["name"] or "Group"
        button = Gtk.Button(has_frame=False, hexpand=True, tooltip_text="Open these tabs again",
                            child=box(spacing=8, children=(
                                label("", "dot", f"tint-{group['colour'] % 6}",
                                      valign=Gtk.Align.CENTER),
                                short_label(f"{name} · {count}", 28))))
        button.add_css_class("menu-row")
        button.connect("clicked", lambda _b: self.window.take_out(group))
        return box(children=(button, icon_button(
            "delete", "Forget this group", lambda: self.window.forget_group(group))))
