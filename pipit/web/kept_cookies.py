"""Keep the cookies of chosen sites when Pipit closes, and nothing else.

Used while "Stay signed in after closing" is off. The file is readable by the
user only, but not encrypted, as in other browsers on Linux.
"""

import time

from gi.repository import GLib, Soup

from ..core import storage

SAVE_SECONDS = 3
QUIT_SECONDS = 2


class KeptCookies:
    def __init__(self, manager, settings, path):
        self._manager, self._settings, self._path = manager, settings, path
        self._waiting = []  # Loads that wait until the cookies are back
        self._pending = 0
        self._timer = 0
        self._restore()
        manager.connect("changed", lambda _m: self.changed())

    def when_ready(self, run):
        if self._pending:
            self._waiting.append(run)
        else:
            run()

    def _restore(self):
        now, sites = time.time(), self._settings.signed_in_sites
        for item in storage.load(self._path, []) if sites else ():
            try:
                if _site(item["domain"]) not in sites or 0 < item["expires"] <= now:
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
        if not self._timer and (self._settings.signed_in_sites or self._path.exists()):
            self._timer = GLib.timeout_add_seconds(SAVE_SECONDS, self._on_timer)

    def _on_timer(self):
        self._timer = 0
        self._save(lambda: None)
        return GLib.SOURCE_REMOVE

    def save_now(self):
        """For quitting: wait until a pending change is on disk."""
        if not self._timer:
            return
        GLib.source_remove(self._timer)
        self._timer = 0
        finished = []
        self._save(lambda: finished.append(True))
        end = time.monotonic() + QUIT_SECONDS
        while not finished and time.monotonic() < end:
            if not GLib.MainContext.default().iteration(False):
                time.sleep(0.005)

    def _save(self, done):
        sites = self._settings.signed_in_sites
        if not sites:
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
                                          if _site(cookie.get_domain()) in sites])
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
