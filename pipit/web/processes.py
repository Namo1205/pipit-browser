"""Page processes: which tab uses which, and an end to forgotten ones.

After a visit to a new site, WebKit starts a page process ahead of time. Because
of its sandbox it then does not use it, forgets it, and starts the next one. Each
would stay until the browser quits and take about 12 MB.
"""

import os
import signal
import time
import weakref

from gi.repository import GLib, WebKit

from .. import background
from ..core import memory

SPARE_MB = 20      # Less than any process with a page in it uses
PATIENCE_MS = 1500
TIDY_SECONDS, REST_SECONDS, TRIES = 4, 2, 4
QUESTIONS = 20     # Enough to stand out from what pages do anyway
_known = weakref.WeakKeyDictionary()  # View -> its process, until it opens another page
_watched = weakref.WeakSet()


def locate(views, done):
    """`done(found)` with {view: process} of all views that answered."""
    alive = memory.web_processes(os.getpid())
    found = {view: _known[view] for view in views if _known.get(view) in alive}
    waiting = [view for view in views if view not in found]

    def following():
        if waiting:
            _ask(waiting.pop(), alive, answer)
        else:
            done(found)

    def answer(view, process):
        if process:
            found[view] = _known[view] = process
            if view not in _watched:
                _watched.add(view)
                view.connect("load-changed", _on_load)
        following()

    following()


def _on_load(view, event):
    if event == WebKit.LoadEvent.COMMITTED:
        _known.pop(view, None)  # The new page may be in another process.


def _look(read, processes):
    """{process: number}. Those that ended meanwhile are left out."""
    found = {}
    for process in processes:
        try:
            found[process] = read(process)
        except (OSError, ValueError, IndexError):
            pass
    return found


def _ask(view, processes, answer, tries=3):
    """Ask a view a row of small questions, and see which process wakes up for each of them.

    A script would do as well, but the page would take it for a click of the user.
    """
    before, begun = _look(memory.woken, processes), time.monotonic()
    state = {"left": QUESTIONS, "waiting": True}

    def finish(process):
        if state["waiting"]:
            state["waiting"] = False
            GLib.source_remove(timer)
            if process or tries == 1:
                answer(view, process)
            else:
                _ask(view, processes, answer, tries - 1)

    def next_one(_view=None, result=None):
        try:
            if result:
                view.can_execute_editing_command_finish(result)
        except GLib.Error:
            finish(None)
            return
        if state["left"]:
            state["left"] -= 1
            view.can_execute_editing_command("Copy", None, next_one)
        else:
            compare()

    def compare():
        ended, now = time.monotonic(), _look(memory.woken, before)
        grown = {p: now[p] - before[p] for p in now}
        found = _only(grown)
        if found:
            finish(found)
            return

        def without_questions():
            """A busy page wakes up often anyway: take off what it does in the same time."""
            after = _look(memory.woken, now)
            share = (ended - begun) / (time.monotonic() - ended)
            finish(_only({p: grown[p] - (after[p] - now[p]) * share for p in after}))
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(max(int((ended - begun) * 1000), 5), without_questions)

    timer = GLib.timeout_add(PATIENCE_MS, lambda: finish(None) or GLib.SOURCE_CONTINUE)
    next_one()


def _only(grown):
    """The process that woke up as often as it was asked, if no other one comes close."""
    ranked = sorted(grown, key=grown.get)
    if ranked and grown[ranked[-1]] >= QUESTIONS * 0.7 and (
            len(ranked) == 1 or grown[ranked[-2]] < QUESTIONS * 0.4):
        return ranked[-1]
    return None


def measure(views, done):
    """`done(total MB, {view: (process, MB, shared)}, {part: MB}, {process: seconds})`.

    The seconds are the processor time each page has used so far.
    """
    def located(found):
        processes = list(found.values())

        def measured(result):
            (total, rows), times = result
            sizes = {pid: mb for _name, pid, mb in rows}
            pages = {view: (pid, sizes.get(pid, 0), processes.count(pid) > 1)
                     for view, pid in found.items()}
            network = sum(mb for name, _pid, mb in rows if name.startswith("WebKitNetwork"))
            own = sizes.get(os.getpid(), 0)
            done(total, pages, {"Pipit": own, "pages": total - own - network,
                                "network": network}, times)

        background.start(lambda: (memory.report(os.getpid()), {
            pid: memory.busy_seconds(pid) for pid in processes}), measured)

    locate(views, located)


class Tidier:
    """Ends the processes that WebKit has forgotten, a while after pages load."""

    def __init__(self, views, engines):
        """`views()` lists the live views of all windows; `engines()` counts the engines."""
        self._views, self._engines = views, engines
        self._timer = 0
        self._tries = TRIES

    def soon(self, tries=TRIES):
        self._tries = tries
        if not self._timer:
            self._timer = GLib.timeout_add_seconds(TIDY_SECONDS, self._on_timer)

    def _on_timer(self):
        self._timer = 0
        self.tidy()
        return GLib.SOURCE_REMOVE

    def _look_again(self):
        """Something was not clear yet, such as a process that had just started. Not for ever:
        the next page starts this anew."""
        if self._tries > 1:
            self.soon(self._tries - 1)

    def tidy(self, done=lambda ended: None):
        """End those that have no page, do nothing and are small. All three have to be true."""
        # WebKit still knows the newest spare one, and would only start another.
        known = self._engines()
        before = _look(memory.worked_ms, memory.web_processes(os.getpid()))

        def compare():
            now, views = _look(memory.worked_ms, before), list(self._views())
            idle = [p for p in before if p in now and now[p] - before[p] < 1]
            locate(views, lambda found: end(idle, found, views))
            return GLib.SOURCE_REMOVE

        def end(idle, found, views):
            # A new process may be waiting for the answer of a slow site, and the one of a page
            # that did not answer could be taken for a spare one.
            if any(view.is_loading() for view in views) or len(found) < len(views):
                self._look_again()
                done(0)
                return
            others = [p for p in before if p not in found.values()]
            spare = [p for p in others if p in idle and self._is_spare(p)]
            forgotten = spare[:-known] if known else spare
            for process in forgotten:
                os.kill(process, signal.SIGTERM)
            if len(others) - len(forgotten) > known:
                self._look_again()
            done(len(forgotten))

        if len(before) > known:
            GLib.timeout_add_seconds(REST_SECONDS, compare)
        else:
            done(0)

    @staticmethod
    def _is_spare(process):
        try:
            return memory.own_mb(process) < SPARE_MB
        except OSError:
            return False
