"""The WebKit objects shared by every tab.

Imported only when the first page opens, so an idle browser does not pay
for WebKit.
"""

import re
import shutil

from gi.repository import GLib, WebKit

from ..core import paths, storage
from .downloads import Downloads
from .kept_cookies import KeptCookies

WEB_PROCESS_LIMIT_MB = 600
_in_use = set()  # Data folders of engines that still exist
_started = False  # Whether WebKit's network process may be running


def delete_saved_logins(data, cache):
    """Page files go too: they contain cookies and addresses."""
    for folder in (data / "webkit", cache / "webkit"):
        storage.delete_files(folder)
        if not _started:
            shutil.rmtree(folder, ignore_errors=True)
    for file in data.glob("cookies.sqlite*"):
        file.unlink(missing_ok=True)


class Engine:
    def __init__(self, settings, blocker, data, cache, private=False):
        """`data` and `cache` are the profile's folders."""
        global _started
        self.settings = settings
        paths.ensure(data)
        paths.ensure(cache)
        self.private = private
        self._cookies = None

        # WebKit drops its caches as a page process nears this size. It is
        # never killed for it: the default kill threshold is off.
        pressure = WebKit.MemoryPressureSettings.new()
        pressure.set_memory_limit(WEB_PROCESS_LIMIT_MB)
        self.context = WebKit.WebContext(memory_pressure_settings=pressure)
        self.context.set_cache_model(WebKit.CacheModel.DOCUMENT_BROWSER)

        languages = [name for name in GLib.get_language_names()
                     if re.fullmatch("[a-z]{2,3}_[A-Z]{2}", name)]
        if settings["spell_check"] and languages:
            self.context.set_spell_checking_languages(languages)
            self.context.set_spell_checking_enabled(True)

        # Files on disk let a page open faster in the next tab, even if they are
        # deleted on closing. Two engines must not write the same files.
        if private or data in _in_use:
            self.session = WebKit.NetworkSession.new_ephemeral()
        else:
            if not settings["stay_signed_in"]:
                delete_saved_logins(data, cache)
            self.session = WebKit.NetworkSession.new(str(data / "webkit"), str(cache / "webkit"))
            _in_use.add(data)
            self.session.weak_ref(_in_use.discard, data)
        _started = True
        if not private:
            cookies, stored = self.session.get_cookie_manager(), settings["stay_signed_in"]
            if stored:
                cookies.set_persistent_storage(str(data / "cookies.sqlite"),
                                               WebKit.CookiePersistentStorage.SQLITE)
            self._cookies = KeptCookies(cookies, settings, data / "kept-cookies.json", stored)
        self.session.set_itp_enabled(True)
        self.session.set_persistent_credential_storage_enabled(False)
        self.session.get_website_data_manager().set_favicons_enabled(True)
        self.http_allowed = set()  # Hosts the user opened without encryption.
        self.blocker = blocker
        self.downloads = Downloads(self.session, settings)

    def when_ready(self, run):
        """Run once ad filters and kept logins are in place."""
        if self._cookies:
            self._cookies.when_ready(lambda: self.blocker.when_ready(run))
        else:
            self.blocker.when_ready(run)

    def cookies_wanted_changed(self):
        """The user changed on which sites to stay signed in."""
        if self._cookies:
            self._cookies.changed()

    def save_cookies_now(self):
        if self._cookies:
            self._cookies.save_now()

    def end(self):
        """Call before dropping the engine."""
        if self._cookies:
            self._cookies.stop()
            self._cookies = None

    def clear_data(self, done):
        """Delete cookies, cache and site storage, then call `done(ok)`."""
        def finished(manager, result):
            try:
                done(manager.clear_finish(result))
            except Exception as error:  # GLib.Error
                print(f"pipit: could not clear website data: {error}")
                done(False)

        self.session.get_website_data_manager().clear(
            WebKit.WebsiteDataTypes.ALL, 0, None, finished)
