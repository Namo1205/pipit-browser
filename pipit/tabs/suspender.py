"""Suspend background tabs that are idle, or when memory runs low."""

import time

from gi.repository import GLib

from ..core import policy
from .tab import LIVE

CHECK_SECONDS = 15


class Suspender:
    def __init__(self, manager, settings):
        self._manager = manager
        self._settings = settings
        self._timer = GLib.timeout_add_seconds(CHECK_SECONDS, self._on_timer)

    def stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _on_timer(self):
        self.check(self._memory_is_low())
        return GLib.SOURCE_CONTINUE

    def check(self, low_memory=False):
        idle = self._settings["suspend_minutes"] * 60
        tabs = [(tab, tab.last_viewed, tab.can_suspend())
                for tab in self._manager.all() if tab is not self._manager.current and tab.state == LIVE]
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
