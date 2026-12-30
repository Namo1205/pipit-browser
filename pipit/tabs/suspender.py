"""Put background tabs to sleep that are idle, or when memory runs low."""

import time

from gi.repository import GLib

from ..core import policy
from .tab import LIVE

CHECK_SECONDS = 15


class Suspender:
    def __init__(self, manager, settings, meter):
        """`meter` knows how much memory Pipit uses: see meter.py."""
        self._manager, self._settings, self._meter = manager, settings, meter
        self._timer = GLib.timeout_add_seconds(CHECK_SECONDS, self._on_timer)

    def stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _on_timer(self):
        goal = self._settings["memory_goal"]
        self.check(self._memory_is_low() or bool(goal) and self._meter.total > goal)
        return GLib.SOURCE_CONTINUE

    def check(self, low_memory=False):
        idle = 60 * policy.idle_minutes(
            self._settings["suspend_minutes"],
            self._settings["battery_saver"] and policy.on_battery())
        seen = self._manager.visible()
        tabs = [(tab, tab.last_viewed, tab.can_suspend())
                for tab in self._manager.all() if tab not in seen and tab.state == LIVE]
        enabled = self._settings["suspend_enabled"]
        for tab in policy.choose(tabs, time.monotonic(), idle if enabled else None, low_memory,
                                 self._settings["awake_tabs"] if enabled else None):
            tab.suspend()

    @staticmethod
    def _memory_is_low():
        try:
            with open("/proc/meminfo", encoding="ascii") as stream:
                return policy.memory_is_low(stream.read())
        except OSError:
            return False
