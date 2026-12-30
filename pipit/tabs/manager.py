"""The tabs of one window: open, close, switch, sort, group and split."""

import time
import weakref

from gi.repository import GLib, GObject, Gtk

from ..core.tab_order import COLOURS, Group, Order
from .tab import LIVE, Tab

CLOSED_KEPT = 25


class TabManager(GObject.Object):
    """The strip and the list in ui/tab_views.py show what is in here."""

    __gsignals__ = {
        "current-changed": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),  # True: other tab
        "tab-changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "arranged": (GObject.SignalFlags.RUN_FIRST, None, ()),  # Tabs or groups came or moved
        "empty": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.order = Order()
        self.current = None
        self.chosen = set()  # Picked with Ctrl or Shift, for doing something with all of them
        self.closed = []     # (snapshot, group), most recent last
        self._handlers = {}
        self._pairs = {}     # Tab -> the Gtk.Paned it shares with another one
        self.widget = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=False,
                                vhomogeneous=False)

    def all(self):
        return list(self.order)

    # Opening and closing

    def open(self, uri="", background=False, after=None, view=None, asleep=None, group=None,
             wait=False):
        """`asleep` is a snapshot to open suspended, instead of `uri`. The first tab of a
        window is shown even in the background, unless `wait` says that another follows."""
        tab = Tab(self.browser)
        if after and not background:
            tab.opener = weakref.ref(after)
        self._insert(tab, after)
        if group:
            self.order.join([tab], group)
        if view:
            tab.adopt(view, after)
        elif asleep:
            tab.sleep_at(*asleep)
        elif uri:
            tab.load(uri)
        self.emit("arranged")
        if not background or not (self.current or wait):
            self.show(tab)
        return tab

    def _insert(self, tab, after=None):
        self.order.add(tab, after)
        self.widget.add_child(tab.widget)
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda _c: tab in self._pairs and self.show(tab))
        tab.widget.add_controller(focus)
        self._handlers[tab] = (focus, tab.connect("changed", self._on_tab_changed),
                               tab.connect("close-requested", self.close))

    def _remove(self, tab):
        self.unsplit(tab)
        following = self._next(tab) if tab is self.current else None
        self.order.remove(tab)
        self.chosen.discard(tab)
        self.widget.remove(tab.widget)
        focus, *handlers = self._handlers.pop(tab)
        tab.widget.remove_controller(focus)
        for handler in handlers:
            tab.disconnect(handler)
        if tab is self.current:
            self.current = None
            if following:
                self.show(following)
        self.emit("arranged")
        if not self.order:
            self.emit("empty")

    def _next(self, tab):
        """The tab to show after this one: where it was opened from, or a neighbour."""
        opener = tab.opener() if tab.opener else None
        if opener in self.order:
            return opener
        shown = self.order.shown()
        if tab in shown and len(shown) > 1:
            place = shown.index(tab)
            return shown[place + 1] if place + 1 < len(shown) else shown[place - 1]
        return next((other for other in self.order if other is not tab), None)

    def close(self, tab):
        if tab not in self.order:
            return
        if tab.uri:
            self.closed = self.closed[1 - CLOSED_KEPT:] + [(tab.snapshot(), tab.group)]
        self._remove(tab)
        tab.close()

    def ask_close(self, tabs):
        """Close tabs for the user. A page with unsaved work may ask first."""
        for tab in list(tabs):
            if tab.state == LIVE and tab.edited:
                tab.view.try_close()
            else:
                self.close(tab)

    def reopen(self, number=-1):
        """The tab closed last, or another one of `closed`."""
        if self.closed:
            snapshot, group = self.closed.pop(number)
            self.open(asleep=snapshot, group=group if group in self.order.groups() else None)

    def close_all(self):
        """Close every tab for good and leave one empty tab."""
        old = self.all()
        self.open()
        for tab in old:
            self.close(tab)
        self.closed.clear()

    def move_to(self, tab, other, before=None):
        """Hand a tab, with its page as it is, to the manager of another window."""
        self._remove(tab)
        tab.browser, tab.pinned, tab.group = other.browser, False, None
        other._insert(tab)
        if before:
            other.order.move(tab, before)
        other.emit("arranged")
        other.show(tab)

    # Switching

    def show(self, tab):
        if tab not in self.order or tab is self.current:
            return
        if tab.group and tab.group.folded:
            tab.group.folded = False
            self.emit("arranged")
        now = time.monotonic()
        for left in self.visible():
            left.last_viewed = now
        self.current = tab
        self.chosen.clear()
        for seen in self.visible():
            seen.last_viewed = now
            seen.wake()
        pair = self._pairs.get(tab)
        self.widget.set_visible_child(pair or tab.widget)
        self._mark_front(pair)
        self.emit("current-changed", True)

    def visible(self):
        """The current tab, and the one beside it in a split view."""
        partner = self.partner(self.current)
        return [tab for tab in (self.current, partner) if tab]

    def select(self, number):
        """Tabs 1 to 8 by position; 9 is the last one."""
        shown = self.order.shown()
        if number == 9 or number <= len(shown):
            self.show(shown[-1 if number == 9 else number - 1])

    def step(self, offset):
        shown = self.order.shown()
        if self.current in shown:
            self.show(shown[(shown.index(self.current) + offset) % len(shown)])

    def choose(self, tab, reach=False):
        """Pick a tab, or with `reach` all from the current one to it, or let go of it."""
        if reach:
            shown = self.order.shown()
            ends = sorted((shown.index(self.current), shown.index(tab)))
            self.chosen = set(shown[ends[0]:ends[1] + 1])
        else:
            self.chosen = (self.chosen or {self.current}) ^ {tab}
            self.chosen.add(self.current)
        self.emit("arranged")

    def meant(self, tab):
        """All chosen tabs if this is one of them, or else only this one."""
        return [t for t in self.order if t in self.chosen] if tab in self.chosen else [tab]

    # Sorting, pinning and groups

    def _arranged(self):
        for tab, pair in list(self._pairs.items()):
            partner = self.partner(tab)
            if partner and abs(self.order.index(tab) - self.order.index(partner)) != 1:
                self.unsplit(tab)
        self.emit("arranged")

    def move(self, tabs, before=None):
        for tab in tabs:
            self.order.move(tab, before)
        self._arranged()

    def shift(self, offset):
        """Move the current tab one place to the left or right."""
        tabs, place = self.all(), self.order.index(self.current) + offset
        if 0 <= place < len(tabs):
            after = place + 1 if offset > 0 else place
            self.move([self.current], tabs[after] if after < len(tabs) else None)

    def move_group(self, group, before=None):
        self.order.move_group(group, before)
        self._arranged()

    def pin(self, tab, pinned):
        """Pinned tabs are small, come first, and have no close button."""
        self.order.pin(tab, pinned)
        self._arranged()

    def group(self, tabs, group=None):
        """Put tabs in a group, by default a new one, and return it."""
        if not group:
            used = [g.colour for g in self.order.groups()]
            group = Group(colour=min(range(COLOURS), key=lambda c: (used.count(c), c)))
        self.order.join(tabs, group)
        self._arranged()
        return group

    def leave_group(self, tabs):
        for tab in reversed(tabs):  # Backwards, so that they stay in their order.
            self.order.leave(tab)
        self._arranged()

    def fold(self, group, folded):
        """Tabs of a folded group are hidden and, if they can, go to sleep."""
        group.folded = folded
        if folded:
            if self.current in self.order.members(group):
                shown = self.order.shown()
                self.show(shown[0]) if shown else self.open()
            for tab in self.order.members(group):
                if tab.can_suspend():
                    tab.suspend()
        self._arranged()

    # Two tabs side by side

    def partner(self, tab):
        pair = self._pairs.get(tab)
        return next((t for t, p in self._pairs.items() if p is pair and t is not tab), None) \
            if pair else None

    def split(self, tab, other, first=False):
        """Show `other` beside `tab`: to the right, or to the left if `first`."""
        if tab is other or tab not in self.order or other not in self.order:
            return
        for one in (tab, other):
            self.unsplit(one)
            if one.pinned:
                self.order.pin(one, False)
        left, right = (other, tab) if first else (tab, other)
        self.order.follow(other, tab)
        if first:
            self.order.follow(tab, other)
        pair = Gtk.Paned(wide_handle=True, shrink_start_child=False, shrink_end_child=False,
                         resize_start_child=True, resize_end_child=True)
        for one in (left, right):
            self.widget.remove(one.widget)
            one.widget.set_size_request(240, -1)
            self._pairs[one] = pair
        pair.set_start_child(left.widget)
        pair.set_end_child(right.widget)
        self.widget.add_child(pair)
        self.current = None
        self.show(tab)
        GLib.idle_add(lambda: pair.set_position(self.widget.get_width() // 2) and False)
        self.emit("arranged")

    def put_beside(self, tab, first=False):
        """Show a tab at the right, or at the left if `first`, of the one seen before it."""
        others = sorted((t for t in self.order if t is not tab), key=lambda t: -t.last_viewed)
        if others:
            self.split(others[0], tab, first)
            self.show(tab)

    def unsplit(self, tab):
        """Each tab on its own again. The current one stays in front."""
        pair = self._pairs.get(tab)
        if not pair:
            return
        both = [t for t in self.order if self._pairs.get(t) is pair]
        pair.set_start_child(None)
        pair.set_end_child(None)
        for one in both:
            del self._pairs[one]
            one.widget.set_size_request(-1, -1)
            one.widget.remove_css_class("front-half")
            self.widget.add_child(one.widget)
        self.widget.remove(pair)
        if self.current in both:
            self.widget.set_visible_child(self.current.widget)
        self.emit("arranged")

    def swap(self, tab):
        """Exchange the two sides of a split view."""
        pair = self._pairs.get(tab)
        if pair:
            left, right = [t for t in self.order if self._pairs.get(t) is pair]
            self.split(left, right, first=True)

    def _mark_front(self, pair):
        for tab, its_pair in self._pairs.items():
            if its_pair is pair:
                (tab.widget.add_css_class if tab is self.current
                 else tab.widget.remove_css_class)("front-half")

    # Sleep

    def sleep_others(self):
        """Suspend every background tab that can be. Returns how many."""
        ready = [tab for tab in self.order if tab not in self.visible() and tab.can_suspend()]
        for tab in ready:
            tab.suspend()
        return len(ready)

    def _on_tab_changed(self, tab):
        self.emit("tab-changed", tab)
        if tab is self.current:
            self.emit("current-changed", False)
