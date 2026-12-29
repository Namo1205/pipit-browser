"""The row of tabs: open, close, switch and reorder."""

import time

from gi.repository import Gdk, GObject, Gtk, Pango

from ..ui.tabs_panel import TabsPanel
from ..ui.widgets import context_menu
from .tab import SUSPENDED, Tab


class TabLabel(Gtk.Box):
    """Icon, title and buttons. `on_menu(tab, label)` runs on a right-click."""

    def __init__(self, tab, on_close, on_menu):
        super().__init__(spacing=6)
        self._icon = Gtk.Image(pixel_size=16)
        self._text = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, width_chars=14,
                               max_width_chars=20, xalign=0)
        self._sound = Gtk.Button(has_frame=False, visible=False, focus_on_click=False)
        self._sound.add_css_class("tab-close")
        self._sound.connect("clicked", lambda _button: tab.set_muted(not tab.muted))
        self._close = Gtk.Button(icon_name="window-close-symbolic", has_frame=False,
                                 tooltip_text="Close tab (Ctrl+W)", focus_on_click=False)
        self._close.add_css_class("tab-close")
        self._close.connect("clicked", lambda _button: on_close(tab))
        for widget in (self._icon, self._text, self._sound, self._close):
            self.append(widget)
        middle = Gtk.GestureClick(button=2)
        middle.connect("released", lambda *_: on_close(tab))
        self.add_controller(middle)
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_: on_menu(tab, self))
        self.add_controller(right)
        self.update(tab)

    def update(self, tab):
        asleep = tab.state == SUSPENDED
        if asleep:
            self._icon.set_from_icon_name("weather-clear-night-symbolic")
        elif tab.icon:
            self._icon.set_from_paintable(tab.icon)
        else:
            self._icon.set_from_icon_name(
                "web-browser-symbolic" if tab.uri else "tab-new-symbolic")
        self._text.set_text(tab.title)
        self._text.set_visible(not tab.pinned)
        self._close.set_visible(not tab.pinned)
        self._sound.set_visible(tab.playing or tab.muted)
        self._sound.set_icon_name(
            "audio-volume-muted-symbolic" if tab.muted else "audio-volume-high-symbolic")
        self._sound.set_tooltip_text("Unmute tab" if tab.muted else "Mute tab")
        self.set_tooltip_text(
            tab.title + ("\nAsleep to save memory. Click to wake it." if asleep else ""))
        (self.add_css_class if asleep else self.remove_css_class)("asleep")


class TabManager(GObject.Object):
    __gsignals__ = {
        "current-changed": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),  # True: other tab
        "empty": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, browser):
        super().__init__()
        self._browser = browser
        self._tabs = {}  # page widget -> Tab
        self._handlers = {}
        self.current = None
        self._closed = []  # Snapshots, most recent last
        self.widget = Gtk.Notebook(scrollable=True, show_border=False, vexpand=True,
                                   focusable=False)
        self.widget.connect("switch-page", self._on_switch)
        self._panel = TabsPanel(self._describe, self._show, self.sleep_others)
        add = Gtk.Button(icon_name="list-add-symbolic", has_frame=False, focus_on_click=False,
                         tooltip_text="New tab (Ctrl+T)", action_name="win.new-tab")
        buttons = Gtk.Box(spacing=2)
        buttons.append(add)
        buttons.append(self._panel)
        self.widget.set_action_widget(buttons, Gtk.PackType.END)

    def all(self):
        return [self._tabs[self.widget.get_nth_page(i)]
                for i in range(self.widget.get_n_pages())]

    def open(self, uri="", background=False, after=None, view=None, asleep=None):
        """`asleep` is a snapshot to open suspended, instead of `uri`."""
        tab = Tab(self._browser)
        position = -1
        if after:
            position = max(self.widget.page_num(after.widget) + 1, self._pinned_count())
        self._insert(tab, position)
        if view:
            tab.adopt(view, after)
        elif asleep:
            tab.sleep_at(*asleep)
        elif uri:
            tab.load(uri)
        if not background:
            self.widget.set_current_page(self.widget.page_num(tab.widget))
        return tab

    def _insert(self, tab, position):
        label = TabLabel(tab, self.close, self._open_menu)
        self._tabs[tab.widget] = tab
        self._handlers[tab.widget] = (tab.connect("changed", self._on_tab_changed, label),
                                      tab.connect("close-requested", self.close))
        self.widget.insert_page(tab.widget, label, position)
        self.widget.set_tab_reorderable(tab.widget, True)

    def _remove(self, tab):
        if tab is self.current:
            self.current = None
        self.widget.remove_page(self.widget.page_num(tab.widget))
        del self._tabs[tab.widget]
        for handler in self._handlers.pop(tab.widget):
            tab.disconnect(handler)

    def move_to(self, tab, other):
        """Hand a tab, with its page as it is, to the manager of another window."""
        self._remove(tab)
        tab.browser, tab.pinned = other._browser, False
        other._insert(tab, -1)
        other.widget.set_current_page(-1)
        if not self._tabs:
            self.emit("empty")

    def close(self, tab):
        if tab.widget not in self._tabs:
            return
        if tab.uri:
            self._closed = self._closed[-9:] + [tab.snapshot()]
        self._remove(tab)
        tab.close()
        if not self._tabs:
            self.emit("empty")

    def reopen(self):
        if self._closed:
            self.open(asleep=self._closed.pop())

    def close_all(self):
        """Close every tab for good and leave one empty tab."""
        old = self.all()
        self.open()
        for tab in old:
            self.close(tab)
        self._closed.clear()

    def set_vertical(self, vertical):
        self.widget.set_tab_pos(Gtk.PositionType.LEFT if vertical else Gtk.PositionType.TOP)

    # Pinning, sleeping and the tab menu

    def _pinned_count(self):
        return sum(tab.pinned for tab in self.all())

    def pin(self, tab, pinned):
        """Pinned tabs are small, come first, and have no close button."""
        tab.pinned = False
        self.widget.reorder_child(tab.widget, self._pinned_count())
        tab.pinned = pinned
        tab.emit("changed")

    def sleep_others(self):
        """Suspend every background tab that can be. Returns how many."""
        ready = [tab for tab in self.all() if tab is not self.current and tab.can_suspend()]
        for tab in ready:
            tab.suspend()
        return len(ready)

    def open_panel(self):
        self._panel.popup()

    def _describe(self):
        return [(tab, tab.state == SUSPENDED, tab is self.current) for tab in self.all()]

    def _show(self, tab):
        if tab.widget in self._tabs:
            self.widget.set_current_page(self.widget.page_num(tab.widget))

    def _open_menu(self, tab, label):
        others = [t for t in self.all() if t is not tab and not t.pinned]
        entries = (
            (("Reload", tab.reload, bool(tab.uri)),
             ("Duplicate", lambda: self.open(asleep=tab.snapshot(), after=tab), bool(tab.uri)),
             ("Move to a new window", lambda: self._browser.move_out(tab),
              len(self._tabs) > 1 and not self._browser.private),
             ("Unpin" if tab.pinned else "Pin", lambda: self.pin(tab, not tab.pinned), True),
             ("Unmute" if tab.muted else "Mute", lambda: tab.set_muted(not tab.muted),
              bool(tab.uri)),
             ("Put to sleep", tab.suspend, tab is not self.current and tab.can_suspend())),
            (("Reopen closed tab", self.reopen, bool(self._closed)),
             ("Close other tabs", lambda: [self.close(t) for t in others], bool(others)),
             ("Close tab", lambda: self.close(tab), True)))
        found, bounds = label.compute_bounds(self.widget)
        area = Gdk.Rectangle()
        if found:
            area.x, area.y = int(bounds.get_x()), int(bounds.get_y())
            area.width, area.height = int(bounds.get_width()), int(bounds.get_height())
        # At the notebook: a menu inside a tab label does not appear.
        context_menu(self.widget, entries, area if found else None)

    def select(self, number):
        """Tabs 1 to 8 by position; 9 is the last one."""
        count = self.widget.get_n_pages()
        if number == 9 or number <= count:
            self.widget.set_current_page(count - 1 if number == 9 else number - 1)

    def step(self, offset):
        count = self.widget.get_n_pages()
        self.widget.set_current_page((self.widget.get_current_page() + offset) % count)

    def _on_switch(self, _notebook, page, _number):
        if self.current:
            self.current.last_viewed = time.monotonic()
        self.current = self._tabs[page]
        self.current.last_viewed = time.monotonic()
        self.current.wake()
        self.emit("current-changed", True)

    def _on_tab_changed(self, tab, label):
        label.update(tab)
        if tab is self.current:
            self.emit("current-changed", False)
