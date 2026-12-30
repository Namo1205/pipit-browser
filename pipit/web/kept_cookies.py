"""Keep the cookies of chosen sites when Pipit closes, and no others.

While "Stay signed in everywhere" is on, WebKit writes all cookies itself, but
only from the next start on. Until then they are kept here too. The file is
readable by the user only, but not encrypted, as in other browsers on Linux.
"""

import time

from gi.repository import GLib, Soup

from ..core import storage

SAVE_SECONDS = 3
QUIT_SECONDS = 2


class KeptCookies:
    def __init__(self, manager, settings, path, stored):
        """`stored`: WebKit writes the cookies of `manager` to disk itself."""
        self._manager, self._settings, self._path = manager, settings, path
        self._stored = stored
        self._waiting = []  # Loads that wait until the cookies are back
        self._pending = 0
        self._timer = 0
        self._restore()
        self._handler = manager.connect("changed", lambda _m: self.changed())

    @property
    def _needed(self):
        if self._settings["stay_signed_in"]:
            return not self._stored
        return bool(self._settings.signed_in_sites)

    def _keeps(self, domain):
        return (self._settings["stay_signed_in"]
                or _site(domain) in self._settings.signed_in_sites)

    def when_ready(self, run):
        if self._pending:
            self._waiting.append(run)
        else:
            run()

    def _restore(self):
        now = time.time()
        for item in storage.load(self._path, []):
            try:
                if not self._keeps(item["domain"]) or 0 < item["expires"] <= now:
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

    def _on_added(self, manager, result):
        try:
            manager.add_cookie_finish(result)
        except GLib.Error as error:
            print(f"pipit: could not restore a cookie: {error.message}")
        self._pending -= 1
        if not self._pending:
            waiting, self._waiting = self._waiting, []
            for run in waiting:
                run()

    # Saving

    def changed(self):
        """Save soon. Cookies change in bursts."""
        if not self._timer and (self._needed or self._path.exists()):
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
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._manager.disconnect(self._handler)
        self._manager = None

    def _save(self, done):
        if not self._needed:
            self._path.unlink(missing_ok=True)
            done()
            return

        def loaded(manager, result):
            try:
                cookies = manager.get_all_cookies_finish(result)
            except GLib.Error as error:
                print(f"pipit: could not read the cookies: {error.message}")
            else:
                storage.save(self._path, [_describe(cookie) for cookie in cookies
                                          if self._keeps(cookie.get_domain())])
            done()

        self._manager.get_all_cookies(None, loaded)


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
