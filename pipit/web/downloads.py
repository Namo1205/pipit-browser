"""Downloads: where files go, and what state they are in."""

import os

from gi.repository import GLib, GObject

from ..core import filenames

ACTIVE, DONE, FAILED, CANCELLED = "active", "done", "failed", "cancelled"


def folder():
    return (GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
            or os.path.join(GLib.get_home_dir(), "Downloads"))


class Item(GObject.Object):
    """One download. Emits `changed` when there is something new to show."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, download, taken):
        super().__init__()
        self.state = ACTIVE
        self.error = ""
        self.path = ""
        self.view = download.get_web_view()
        self._download = download
        self._taken = taken
        self._percent = -1
        download.set_allow_overwrite(False)
        download.connect("decide-destination", self._on_destination)
        download.connect("notify::estimated-progress", self._on_progress)
        download.connect("failed", self._on_failed)
        download.connect("finished", self._on_finished)

    @property
    def name(self):
        return os.path.basename(self.path) or "Starting…"

    @property
    def progress(self):
        return self._download.get_estimated_progress() if self._download else 1.0

    def cancel(self):
        if self.state == ACTIVE:
            self._end(CANCELLED).cancel()

    def _on_destination(self, download, suggested):
        try:
            os.makedirs(folder(), exist_ok=True)
            self.path = filenames.unique(folder(), suggested, self._taken())
            if not os.access(folder(), os.W_OK):
                raise PermissionError(f"No permission to write to {folder()}")
        except OSError as error:
            self._end(FAILED, error.strerror or str(error)).cancel()
            return True
        download.set_destination(self.path)
        self.emit("changed")
        return True

    def _on_progress(self, *_):
        percent = int(self.progress * 100)
        if percent != self._percent:
            self._percent = percent
            self.emit("changed")

    def _on_failed(self, _download, error):
        if self.state == ACTIVE:
            self._end(FAILED, error.message)

    def _on_finished(self, _download):
        if self.state == ACTIVE:
            self._end(DONE)

    def _end(self, state, error=""):
        download, self._download = self._download, None
        self.view = None
        self.state, self.error = state, error
        self.emit("changed")
        return download


class Downloads(GObject.Object):
    __gsignals__ = {"added": (GObject.SignalFlags.RUN_FIRST, None, (object,))}

    def __init__(self, session):
        super().__init__()
        self.items = []
        session.connect("download-started", self._on_started)

    def active(self):
        return [item for item in self.items if item.state == ACTIVE]

    def _on_started(self, _session, download):
        item = Item(download, lambda: {i.path for i in self.active()})
        self.items.append(item)
        self.emit("added", item)


def wants_download(decision):
    """True if a response should be saved instead of shown."""
    if not decision.is_mime_type_supported():
        return decision.is_main_frame_main_resource() or _is_attachment(decision)
    return _is_attachment(decision)


def _is_attachment(decision):
    headers = decision.get_response().get_http_headers()
    value = headers.get_one("Content-Disposition") if headers else None
    return bool(value) and value.strip().lower().startswith("attachment")


__all__ = ["ACTIVE", "CANCELLED", "DONE", "FAILED", "Downloads", "folder", "wants_download"]
