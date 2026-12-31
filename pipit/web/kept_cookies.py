"""Keep the cookies of chosen sites when Pipit closes, and no others.

While "Stay signed in everywhere" is on, WebKit writes cookies itself, but only from the
next start on, and only those with a date until which they are good. Until then, and for
the others, they are kept here too. The file is readable by the user only, but not
encrypted, as in other browsers on Linux.
"""

import time

from gi.repository import GLib, Soup

from ..core import storage
from . import network_watch

SAVE_SECONDS = 3
QUIT_SECONDS = 2
DEAF_SECONDS = 30
LOST_MS, TRIES = 80, 40  # WebKit itself notices a moment later that its process has ended.


class KeptCookies:
    def __init__(self, manager, settings, path, stored):
        """`stored`: WebKit writes the cookies of `manager` to disk itself."""
        self._manager, self._settings, self._path = manager, settings, path
        self._stored = stored
        self._waiting = []  # Loads that wait until the cookies are back
        self._pending = 0
        self._timer = self._regular = self._retry = 0
        self._tries = 0
        self._items = self._written = [item for item in storage.load(path, []) if _usable(item)]
        self._restore()
        self._handler = manager.connect("changed", lambda _m: self.changed())
        network_watch.listen(self._on_lost)

    @property
    def _needed(self):
        everywhere = self._settings["stay_signed_in"]
        return bool(self._settings.signed_in_sites) or everywhere and (
            not self._stored or self._settings["restore_tabs"])

    def _wanted(self, item):
        """Does the user want this cookie to last?

        Without a date it is meant to end with the browser, as when "Remember me" was not
        chosen. Like other browsers, Pipit keeps it only if it also keeps the tabs.
        """
        if _site(item["domain"]) in self._settings.signed_in_sites:
            return True
        return self._settings["stay_signed_in"] and bool(
            item["expires"] or self._settings["restore_tabs"])

    def _written_here(self, item):
        by_webkit = self._stored and self._settings["stay_signed_in"] and item["expires"]
        return self._wanted(item) and not by_webkit

    def when_ready(self, run):
        if self._pending:
            self._waiting.append(run)
        else:
            run()

    def _restore(self):
        now = time.time()
        for item in self._items:
            try:
                if not self._wanted(item) or 0 < item["expires"] <= now:
                    continue
                cookie = Soup.Cookie.new(item["name"], item["value"], item["domain"],
                                         item["path"], -1)
                cookie.set_secure(item["secure"])
                cookie.set_http_only(item["http_only"])
                cookie.set_same_site_policy(Soup.SameSitePolicy(item["same_site"]))
                if item["expires"]:
                    cookie.set_expires(GLib.DateTime.new_from_unix_utc(int(item["expires"])))
            except (KeyError, TypeError, ValueError):
                continue
            self._pending += 1
            self._manager.add_cookie(cookie, None, self._on_added)
        return self._pending

    def _on_added(self, manager, result):
        try:
            manager.add_cookie_finish(result)
        except GLib.Error as error:
            print(f"pipit: could not restore a cookie: {error.message}")
        self._pending -= 1
        if self._pending:
            return
        if self._tries:
            self._pending = 1
            manager.get_all_cookies(None, self._on_checked)
        else:
            self._ready()

    def _ready(self):
        if not self._manager:
            return
        self._pending = self._tries = 0
        waiting, self._waiting = self._waiting, []
        for run in waiting:
            run()
        self.changed()

    # After a crash

    def _on_lost(self):
        """The process that knew the cookies has ended. Give the next one those kept here."""
        self._tries = TRIES
        if not self._retry:
            self._pending += 1  # New pages wait.
            self._retry = GLib.timeout_add(LOST_MS, self._give_back)
        if not self._regular:  # WebKit does not report changes any more.
            self._regular = GLib.timeout_add_seconds(DEAF_SECONDS, self._on_regular)

    def _give_back(self):
        self._retry = 0
        self._pending -= 1
        if not self._restore():
            self._ready()
        return GLib.SOURCE_REMOVE

    def _on_checked(self, manager, result):
        """They are lost if they went to the process that has just ended."""
        try:
            there = {cookie.get_name() for cookie in manager.get_all_cookies_finish(result)}
        except GLib.Error:
            there = set()
        self._tries -= 1
        if not self._manager or self._retry:  # It has ended once more.
            self._pending -= 1
            return
        if self._tries and not there & {item["name"] for item in self._items}:
            self._retry = GLib.timeout_add(LOST_MS, self._give_back)
        else:
            self._ready()

    def _on_regular(self):
        self._save(lambda: None)
        return GLib.SOURCE_CONTINUE

    # Saving

    def changed(self):
        """Save soon. Cookies change in bursts."""
        if not self._timer and (self._needed or self._path.exists()):
            network_watch.look()
            self._timer = GLib.timeout_add_seconds(SAVE_SECONDS, self._on_timer)

    def _on_timer(self):
        self._timer = 0
        self._save(lambda: None)
        return GLib.SOURCE_REMOVE

    def save_now(self):
        """For quitting: wait until the cookies are on disk."""
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        elif not self._needed and not self._path.exists():
            return
        finished = []
        self._save(lambda: finished.append(True))
        end = time.monotonic() + QUIT_SECONDS
        while not finished and time.monotonic() < end:
            if not GLib.MainContext.default().iteration(False):
                time.sleep(0.005)

    def stop(self):
        """Let go of the manager. WebKit crashes if it outlives its session."""
        network_watch.leave(self._on_lost)
        for timer in filter(None, (self._timer, self._regular, self._retry)):
            GLib.source_remove(timer)
        self._timer = self._regular = self._retry = 0
        self._manager.disconnect(self._handler)
        self._manager = None

    def _save(self, done):
        if not self._needed:
            self._items = self._written = []
            self._path.unlink(missing_ok=True)
            done()
            return
        process = network_watch.look()

        def loaded(manager, result):
            try:
                cookies = manager.get_all_cookies_finish(result)
            except GLib.Error as error:
                print(f"pipit: could not read the cookies: {error.message}")
            else:
                if process and process == network_watch.look() and not self._pending:
                    self._items = [_describe(cookie) for cookie in cookies]
            self._write()
            done()

        self._manager.get_all_cookies(None, loaded)

    def _write(self):
        """After a crash WebKit says that there are no cookies. Then `_items` are older ones."""
        self._items = [item for item in self._items if self._written_here(item)]
        if self._items != self._written and storage.save(self._path, self._items):
            self._written = self._items


def _usable(item):
    return (isinstance(item, dict) and isinstance(item.get("domain"), str)
            and isinstance(item.get("expires"), (int, float)))


def _site(domain):
    from .hardening import base_domain
    return base_domain(domain.lstrip("."))


def _describe(cookie):
    expires = cookie.get_expires()
    return {"name": cookie.get_name(), "value": cookie.get_value(),
            "domain": cookie.get_domain(), "path": cookie.get_path(),
            "secure": cookie.get_secure(), "http_only": cookie.get_http_only(),
            "same_site": int(cookie.get_same_site_policy()),
            "expires": expires.to_unix() if expires else 0}
