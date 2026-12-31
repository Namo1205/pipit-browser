"""Look for a newer Pipit once a day, and install it when the user agrees.

GitHub counts how often each file of a release is downloaded. The daily check
therefore asks for one of three files with the same content: one for the first
check ever, one for the first in a month, one for any other day. That shows
how many people use Pipit without sending or storing anything about them.
"""

import re
import sys
import time
from pathlib import Path

from gi.repository import Gio, GLib

from . import __version__
from .core import paths, storage

RELEASES = "https://github.com/Namo1205/pipit-browser/releases"
ISSUES = "https://github.com/Namo1205/pipit-browser/issues"
WEBSITE = "https://namo1205.github.io/pipit-browser/#install"
INSTALLED = "/usr/lib/pipit-browser/"
TOOL = Path(__file__).with_name("update_tool.py")
INSTALLER = INSTALLED + "install-update"  # See packaging/install-update
FIRST_SECONDS, REPEAT_SECONDS = 30, 3600
READY, WORKING, DONE, FAILED = "ready", "working", "done", "failed"


def is_installed():
    """Not when run from its source, so that development contacts and counts nobody."""
    return str(TOOL).startswith(INSTALLED)


def newer(version):
    def numbers(text):
        return [int(part) for part in text.split(".")]
    return numbers(version) > numbers(__version__)


def is_other(before):
    """Was the version used `before` more than small fixes away from this one?"""
    return before.rpartition(".")[0] != __version__.rpartition(".")[0]


def file_for(memory, day):
    """Which of the three files to ask for on `day` ("2026-12-30"), or none."""
    if memory.get("day") == day:
        return ""
    if not memory.get("day"):
        return "check-new.json"
    return "check-day.json" if memory["day"][:7] == day[:7] else "check-month.json"


def _today():
    return time.strftime("%Y-%m-%d", time.gmtime())


def _run(arguments, done):
    """Start a program; `done(exit code, what it said)`."""
    def finished(process, result):
        try:
            _ok, output, _none = process.communicate_utf8_finish(result)
            done(process.get_exit_status() if process.get_if_exited() else -1,
                 (output or "").strip())
        except GLib.Error as error:
            done(-1, error.message)

    try:
        process = Gio.Subprocess.new(
            arguments, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
    except GLib.Error as error:
        done(-1, error.message)
        return
    process.communicate_utf8_async(None, None, finished)


class Updates:
    """`on_change()` runs when there is something new to show."""

    def __init__(self, settings, on_change):
        self._settings, self._on_change = settings, on_change
        self._path = paths.data_dir() / "updates.json"
        self._memory = storage.load(self._path, {})
        self._checking = False
        used = self._memory.get("used", "")
        self.fresh = bool(self._memory) and is_other(used)  # Tell what the new version can do
        if used != __version__:
            self._memory["used"] = __version__
            storage.save(self._path, self._memory)
        self.version = ""  # The newer version, if there is one
        self.state = READY
        self.error = ""
        self._read_offer()

    def start(self):
        if is_installed():
            GLib.timeout_add_seconds(FIRST_SECONDS, lambda: self.check_daily() and False)
            GLib.timeout_add_seconds(REPEAT_SECONDS, lambda: self.check_daily() or True)

    @property
    def shown(self):
        """Should windows offer the update now?"""
        return bool(self.version) and self._memory.get("later") != _today()

    def welcomed(self):
        self.fresh = False
        self._on_change()

    def later(self):
        self._memory["later"] = _today()
        storage.save(self._path, self._memory)
        self._on_change()

    def check_daily(self):
        name = file_for(self._memory, _today())
        if name and self._settings["check_updates"]:
            self._check(name, lambda message: None)

    def check_now(self, done):
        """For the button in Settings. `done(message)`."""
        self._check(file_for(self._memory, _today()) or "check-day.json", done)

    def _check(self, name, done):
        if self._checking or self.state != READY:
            done("Already busy")
            return
        self._checking = True
        target = str(paths.ensure(paths.cache_dir()) / "check.json")

        def fetched(code, text):
            self._checking = False
            if code:
                done("Could not be checked, try again")
                return
            self._memory["day"] = _today()
            self._memory["offer"] = _read(target)
            storage.save(self._path, self._memory)
            self._read_offer()
            self._on_change()
            done(f"Pipit {self.version} is ready" if self.version else "You have the newest")

        _run([sys.executable, "-I", str(TOOL), f"{RELEASES}/latest/download/{name}", target],
             fetched)

    def _read_offer(self):
        offer = self._memory.get("offer") or {}
        self.version = offer["version"] if offer and newer(offer["version"]) else ""

    # Installing

    def install(self):
        """Download, compare with the checksum, then let Ubuntu ask for the password."""
        checksum = self._memory["offer"]["sha256"]
        self._set(WORKING)
        target = str(paths.ensure(paths.cache_dir()) / "pipit-browser.deb")

        def installed(code, text):
            Path(target).unlink(missing_ok=True)
            if code in (126, 127) and "No such file" not in text:
                self._set(READY)  # The user closed the password window.
            elif code:
                print(f"pipit: the update was not installed: {text}")
                self._set(FAILED, "Ubuntu could not install the update.")
            else:
                self._set(DONE)

        def fetched(code, text):
            if code:
                self._set(FAILED, f"The update could not be downloaded: {text[-120:]}")
                return
            # Compared once more there, on a copy that no other program can change.
            _run(["pkexec", INSTALLER, target, checksum], installed)

        _run([sys.executable, "-I", str(TOOL),
              f"{RELEASES}/download/v{self.version}/pipit-browser.deb", target,
              checksum], fetched)

    def _set(self, state, error=""):
        self.state, self.error = state, error
        self._on_change()


def _read(path):
    """The offer in a downloaded file, or None if it is not what it should be."""
    import json
    try:
        offer = json.loads(Path(path).read_text(encoding="utf-8"))
        if (re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", offer["version"])
                and re.fullmatch("[0-9a-f]{64}", offer["sha256"])):
            return {"version": offer["version"], "sha256": offer["sha256"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None
