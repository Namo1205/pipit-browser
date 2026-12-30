"""Work in other threads, and a rule that keeps it from ending the program.

Python looks for objects that only refer to each other, in whichever thread has just
made many new ones. Some of them hold parts of the page engine, which ends the whole
program if they are freed outside the main thread. So Python's own search is off here:
it runs from the main loop instead, and other threads get nothing but plain data.
"""

import gc
import threading

from gi.repository import GLib

MANY = 1000  # New objects that are worth a look
_running = {}  # Number -> (work, done). They are let go in the main thread.


def start(work, done):
    """Run `work()` in a thread of its own, then `done(its result)` in the main one."""
    number = max(_running, default=0) + 1
    _running[number] = work, done
    threading.Thread(target=_run, args=(number,), daemon=True).start()


def _run(number):
    result, failed = None, True
    try:
        result, failed = _running[number][0](), False
    finally:  # A mistake in `work` is reported by Python, and its memory is freed anyway.
        GLib.idle_add(_finish, number, result, failed)


def _finish(number, result, failed):
    _work, done = _running.pop(number)
    if not failed:
        done(result)
    return GLib.SOURCE_REMOVE


def take_over_garbage():
    """From now on only `look_for_garbage` and `memory.give_back` free such objects."""
    gc.disable()


def look_for_garbage():
    """Among the new objects, and every fifth time among all. Call this now and then."""
    new, _some, rounds = gc.get_count()
    if new > MANY:
        gc.collect(2 if rounds >= 4 else 1)
