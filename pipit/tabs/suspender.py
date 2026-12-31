"""Put background tabs to sleep that are idle, or when memory runs low."""

import time
from pathlib import Path

from gi.repository import Gio, GLib

from ..core import policy
from .tab import LIVE

CHECK_SECONDS = 15
# How long nobody can have seen a window until the page it shows sleeps too
HIDDEN_SECONDS, HIDDEN_SHORT_SECONDS = 30 * 60, 5 * 60


def _locked():
    """Whether GNOME's lock screen hides everything. Its windows were in use until then."""
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            *["org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver"],
            "GetActive", None, None, Gio.DBusCallFlags.NO_AUTO_START, 300).unpack()[0]
    except GLib.Error:
        return False


class Suspender:
    def __init__(self, window, meter):
        """`meter` knows how much memory Pipit uses: see meter.py."""
        self._window, self._meter = window, meter
        self._manager, self._settings = window.tabs, window.settings
        self._hidden_since = None  # Or when it was last seen
        self._asked = None         # When a new picture of the window was asked for
        self._timer = GLib.timeout_add_seconds(CHECK_SECONDS, self._on_timer)
        self._handlers = [window.connect(f"notify::{name}", lambda *_: self._look())
                          for name in ("suspended", "is-active")]

    def stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
            for handler in self._handlers:
                self._window.disconnect(handler)

    def _look(self):
        """Find out whether the window is minimised, covered or on another workspace.

        GTK 4.14 does not tell on Wayland. But the desktop asks for no more pictures of a window
        that nobody can see, so one that Pipit wants to draw stays undone.
        """
        now, window = time.monotonic(), self._window
        if window.is_active():
            self._on_seen()
        elif window.is_suspended() or self._asked and now - self._asked > CHECK_SECONDS / 2:
            self._hidden_since = self._hidden_since or self._asked or now
        elif not self._asked:
            self._asked = now
            window.add_tick_callback(self._on_picture)
            window.queue_draw()

    def _on_picture(self, _window, _clock):
        self._asked = None
        if not self._window.is_suspended():
            self._on_seen()
        return GLib.SOURCE_REMOVE

    def _on_seen(self):
        self._hidden_since = None
        for tab in self._manager.visible():
            tab.wake()

    def _on_timer(self):
        self._look()
        self.check(self._short_of_memory())
        return GLib.SOURCE_CONTINUE

    def check(self, spare_after=None):
        """`spare_after`: memory is short, so the tab unused for longest may go to sleep once it
        was unused for this many seconds."""
        idle = 60 * policy.idle_minutes(
            self._settings["suspend_minutes"],
            self._settings["battery_saver"] and policy.on_battery())
        now, seen = time.monotonic(), self._manager.visible()
        tabs = [(tab, tab.last_viewed, tab.can_suspend())
                for tab in self._manager.all() if tab not in seen and tab.state == LIVE]
        enabled, short = self._settings["suspend_enabled"], spare_after is not None
        chosen = policy.choose(tabs, now, idle if enabled else None, short,
                               self._settings["awake_tabs"] if enabled else None,
                               spare_after or policy.LOW_IDLE)
        if self._hidden_since is not None and (enabled or short):
            wait = HIDDEN_SHORT_SECONDS if short else max(idle, HIDDEN_SECONDS)
            if now - self._hidden_since >= wait and _locked():
                self._hidden_since = now
            elif now - self._hidden_since >= wait:
                chosen += [tab for tab in seen if tab.can_suspend()]
        for tab in chosen:
            tab.suspend()

    def _short_of_memory(self):
        """None, or how long a tab must have been unused to go to sleep early."""
        goal = self._settings["memory_goal"]
        meminfo = self._read("/proc/meminfo")
        if (goal and self._meter.total > goal
                or policy.memory_is_low(meminfo, self._read("/proc/pressure/memory"))):
            return policy.LOW_IDLE
        return policy.TIGHT_IDLE if policy.memory_is_tight(meminfo) else None

    @staticmethod
    def _read(path):
        try:
            return Path(path).read_text(encoding="ascii")
        except OSError:
            return ""  # Not every system measures the pressure.
