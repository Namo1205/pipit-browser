"""How much memory Pipit uses now, and how much sleeping tabs have given back."""

import os

from gi.repository import GLib

from . import background
from .core import memory

SECONDS = 20
SETTLE_MS = 2500  # Until the memory of a page is free after it went to sleep


class Meter:
    def __init__(self, wanted, show):
        """`wanted()`: does anybody look at the number? `show()` when there is a new one."""
        self._wanted, self._show = wanted, show
        self.total = 0
        self.given_back = 0
        self._busy = False
        self._before = 0
        GLib.timeout_add_seconds(SECONDS, self._on_timer)

    def _on_timer(self):
        if self._wanted():
            self.look()
        return GLib.SOURCE_CONTINUE

    def look(self):
        """In a thread: adding up shared memory takes the system a moment."""
        if self._busy:
            return
        self._busy = True

        def finished(total):
            self._busy, self.total = False, total
            self._show()

        background.start(lambda: memory.report(os.getpid())[0], finished)

    @staticmethod
    def _own():
        """Without shared memory, which is quick to read."""
        processes = memory.descendants(os.getpid())
        total = sum(memory.graphics_mb(processes).values())
        for process in processes:
            try:
                total += memory.own_mb(process)
            except OSError:
                pass  # Ended meanwhile.
        return total

    def going_to_sleep(self):
        """Call before a tab goes to sleep, or several at once."""
        if self._before:
            return
        self._before = self._own()

        def compare():
            self.given_back += max(self._before - self._own(), 0)
            self._before = 0
            self.look()
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(SETTLE_MS, compare)
