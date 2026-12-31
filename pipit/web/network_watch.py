"""Notice when WebKit's network process ends unexpectedly.

There is one for all of Pipit, and it alone knows the cookies. WebKit starts another one when
it is needed, but says nothing, and the new one knows only the cookies that are on the disk.
"""

import os
import select

from gi.repository import GLib

from ..core import memory

NAME = "WebKitNetworkPr"  # The kernel cuts names off here.

_file = -1  # Tells when the process ends, also if its number is given to another one
_count = 0  # Of the processes seen so far
_listeners = []


def listen(callback):
    """`callback()` runs each time after the process has ended."""
    _listeners.append(callback)


def leave(callback):
    if callback in _listeners:
        _listeners.remove(callback)


def look():
    """Call when the process may be a new one. A number for it, or 0 if none is running."""
    global _file, _count
    if _file >= 0:
        now = select.poll()
        now.register(_file, select.POLLIN)
        return 0 if now.poll(0) else _count  # If it has ended, `_on_end` is about to run.
    process = memory.child_named(os.getpid(), NAME)
    if not process:
        return 0
    try:
        _file = os.pidfd_open(process)
    except OSError:
        return 0
    _count += 1
    GLib.unix_fd_add_full(GLib.PRIORITY_HIGH, _file, GLib.IOCondition.IN, _on_end)
    return _count


def _on_end(*_):
    global _file
    os.close(_file)
    _file = -1
    for callback in list(_listeners):
        callback()
    return GLib.SOURCE_REMOVE
