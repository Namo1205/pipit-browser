"""Load the compiled ad and tracker filter, compiling it when lists change."""

import os
import sys
from pathlib import Path

from gi.repository import Gio, GLib

from ..core import paths
from . import filter_files


class Blocker:
    """`filter` is what pages should use now; None until one is available."""

    def __init__(self):
        self.filter = None
        self.ready = False       # False only while a finished filter is being read
        self._store = None
        self._waiting = []
        self._done = []
        self._compiling = False

    def prepare(self):
        """Compile in the background if needed. Does not load WebKit."""
        if not filter_files.is_compiled(filter_files.identifier()):
            self._compile()

    def when_ready(self, callback):
        """Run once the filter is loaded. Never waits for a compilation."""
        if self.ready:
            callback()
            return
        self._waiting.append(callback)
        if self._store is None:
            self._load()

    def reload(self, done=None):
        """Use changed lists. Pages keep the old filter until it is ready."""
        if done:
            self._done.append(done)
        self._compile()

    def _compile(self):
        if self._compiling:
            return
        self._compiling = True
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.NONE)
        root = str(Path(__file__).parent.parent.parent)
        launcher.setenv("PYTHONPATH", os.pathsep.join(
            p for p in (root, os.environ.get("PYTHONPATH")) if p), True)
        try:
            process = launcher.spawnv([sys.executable, "-m", "pipit.web.compile_filters"])
        except GLib.Error as error:
            print(f"pipit: ad blocking unavailable: {error.message}", file=sys.stderr)
            self._compiling = False
            self._finish()
            return
        process.wait_async(None, self._compiled)

    def _compiled(self, process, result):
        process.wait_finish(result)
        self._compiling = False
        if self._store is not None or self._done:
            self._load()

    def _load(self):
        from gi.repository import WebKit
        if self._store is None:
            self._store = WebKit.UserContentFilterStore.new(
                str(paths.ensure(filter_files.compiled_dir())))
        self._store.load(filter_files.identifier(), None, self._loaded)

    def _loaded(self, store, result):
        try:
            self.filter = store.load_finish(result)
            store.fetch_identifiers(None, self._remove_old)
        except GLib.Error:
            pass  # Still compiling, or failed; carry on without.
        self._finish()

    def _finish(self):
        self.ready = True
        waiting, self._waiting = self._waiting, []
        if not self._compiling:
            waiting, self._done = waiting + self._done, []
        for callback in waiting:
            callback()

    def _remove_old(self, store, result):
        current = self.filter.get_identifier()
        for name in store.fetch_identifiers_finish(result) or ():
            if name != current:
                store.remove(name, None, None)
