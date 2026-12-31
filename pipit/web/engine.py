"""The WebKit objects shared by every tab.

Imported only when the first page opens, so an idle browser does not pay
for WebKit.
"""

import gc
import re

from gi.repository import GLib, WebKit

from ..core import address, paths
from . import graphics, site_storage
from .downloads import Downloads
from .kept_cookies import KeptCookies

WEB_PROCESS_LIMIT_MB = 600
CACHE_MODEL = WebKit.CacheModel.DOCUMENT_BROWSER
_in_use = set()  # Data folders of engines that still exist
_started = False  # Whether WebKit's network process may be running


def delete_saved_logins(data, cache, sites):
    """Except what `sites` stored. Page files go too: they contain cookies and addresses."""
    site_storage.delete_others(data / "webkit", sites, _started)
    site_storage.delete_others(cache / "webkit", (), _started)
    for file in data.glob("cookies.sqlite*"):
        file.unlink(missing_ok=True)


def _prepare():
    """Once, before the first engine.

    WebKit decides how many page processes to keep after leaving a site when a
    context is made, not when that context gets its cache model. With the usual
    model it keeps up to 28 for 5 minutes. So a first context, not used for
    anything, sets the model for those after it.
    """
    if not _started:
        graphics.skip_drivers()
        WebKit.WebContext().set_cache_model(CACHE_MODEL)


class Engine:
    def __init__(self, settings, blocker, data, cache, scripts, private=False):
        """`data` and `cache` are the profile's folders, `scripts` its user scripts."""
        global _started
        _prepare()
        self.settings = settings
        self.scripts = scripts
        self.caret = False  # Move through pages with a text cursor (F7)
        paths.ensure(data)
        paths.ensure(cache)
        self.private = private
        self._cookies = None

        # WebKit drops its caches as a page process nears this size. It is
        # never killed for it: the default kill threshold is off.
        pressure = WebKit.MemoryPressureSettings.new()
        pressure.set_memory_limit(WEB_PROCESS_LIMIT_MB)
        self.context = WebKit.WebContext(memory_pressure_settings=pressure)
        self.context.set_cache_model(CACHE_MODEL)
        self.context.connect("initialize-notification-permissions", self._allow_notifications)

        languages = [name for name in GLib.get_language_names()
                     if re.fullmatch("[a-z]{2,3}_[A-Z]{2}", name)]
        if settings["spell_check"] and languages:
            self.context.set_spell_checking_languages(languages)
            self.context.set_spell_checking_enabled(True)
        if settings["languages"]:
            self.context.set_preferred_languages(settings["languages"])

        # Files on disk let a page open faster in the next tab, even if they are
        # deleted on closing. Two engines must not write the same files.
        if data in _in_use:
            gc.collect()  # The window was closed only a moment ago.
        if private or data in _in_use:
            self.session = WebKit.NetworkSession.new_ephemeral()
        else:
            if not settings["stay_signed_in"]:
                delete_saved_logins(data, cache, settings.signed_in_sites)
            self.session = WebKit.NetworkSession.new(str(data / "webkit"), str(cache / "webkit"))
            _in_use.add(data)
            self.session.weak_ref(_in_use.discard, data)
        _started = True
        if not private:
            cookies, stored = self.session.get_cookie_manager(), settings["stay_signed_in"]
            if stored:
                file = data / "cookies.sqlite"
                file.touch()
                file.chmod(0o600)  # WebKit would let other accounts read it.
                cookies.set_persistent_storage(str(file), WebKit.CookiePersistentStorage.SQLITE)
            self._cookies = KeptCookies(cookies, settings, data / "kept-cookies.json", stored)
        self.session.set_itp_enabled(True)
        self.session.set_persistent_credential_storage_enabled(False)
        self.session.get_website_data_manager().set_favicons_enabled(True)
        self.http_allowed = set()  # Hosts the user opened without encryption.
        self.danger_accepted = set()  # Hosts the user opened in spite of the warning.
        self.blocker = blocker
        self.downloads = Downloads(self.session, settings)

    def _allow_notifications(self, context):
        """Tell pages at once on which sites the user always allows or never wants them."""
        chosen = {True: [], False: []}
        for place, choices in self.settings.sites().items():
            if "notifications" in choices:
                host = address.host_in(place)
                port = int(place.rpartition(":")[2]) if place != host else 0
                chosen[choices["notifications"]] += [
                    WebKit.SecurityOrigin.new(scheme, host, port)
                    for scheme in (("https", "http") if port else ("https",))]
        context.initialize_notification_permissions(chosen[True], chosen[False])

    def when_ready(self, run):
        """Run once ad filters and kept logins are in place."""
        if self._cookies:
            self._cookies.when_ready(lambda: self.blocker.when_ready(run))
        else:
            self.blocker.when_ready(run)

    def cookies_wanted_changed(self):
        """The user changed on which sites to stay signed in, or deleted cookies."""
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

    # What sites stored

    _KINDS = {  # As in ui/clear_data.py
        "cache": WebKit.WebsiteDataTypes.MEMORY_CACHE | WebKit.WebsiteDataTypes.DISK_CACHE
        | WebKit.WebsiteDataTypes.OFFLINE_APPLICATION_CACHE | WebKit.WebsiteDataTypes.DOM_CACHE,
        "logins": WebKit.WebsiteDataTypes.COOKIES | WebKit.WebsiteDataTypes.SESSION_STORAGE
        | WebKit.WebsiteDataTypes.LOCAL_STORAGE | WebKit.WebsiteDataTypes.INDEXEDDB_DATABASES
        | WebKit.WebsiteDataTypes.SERVICE_WORKER_REGISTRATIONS | WebKit.WebsiteDataTypes.ITP
        | WebKit.WebsiteDataTypes.HSTS_CACHE | WebKit.WebsiteDataTypes.DEVICE_ID_HASH_SALT,
    }

    def clear_data(self, done, kinds=(), seconds=0, hosts=()):
        """Delete what sites stored in the last seconds, or ever. `done(ok)`.

        `kinds` are "cache" and "logins"; without any, everything goes. WebKit cannot tell how
        old a login is. With `seconds`, those of the sites in `hosts` go, new and old.
        """
        def finished(manager, result):
            try:
                ok = manager.clear_finish(result)
            except GLib.Error as error:
                print(f"pipit: could not clear website data: {error.message}")
                ok = False
            self.cookies_wanted_changed()
            if ok and seconds and hosts and "logins" in (kinds or self._KINDS):
                self._forget(hosts, self._KINDS["logins"], done)
            else:
                done(ok)

        types = WebKit.WebsiteDataTypes.ALL
        if kinds:
            types = WebKit.WebsiteDataTypes(0)
            for kind in kinds:
                types |= self._KINDS[kind]
        if seconds:
            types = WebKit.WebsiteDataTypes(types & ~WebKit.WebsiteDataTypes.COOKIES)
        self.session.get_website_data_manager().clear(
            types, seconds * 1_000_000, None, finished)

    def stored_sites(self, done):
        """`done([(name, bytes on disk, data)])`, the biggest first."""
        def finished(manager, result):
            try:
                found = manager.fetch_finish(result)
            except GLib.Error:
                found = []
            done(sorted(((data.get_name() or "", data.get_size(WebKit.WebsiteDataTypes.ALL), data)
                         for data in found), key=lambda entry: (-entry[1], entry[0])))

        self.session.get_website_data_manager().fetch(
            WebKit.WebsiteDataTypes.ALL, None, finished)

    def forget_site(self, domain, done):
        """Delete all that one site stored. `done(ok)`."""
        self._forget([domain], WebKit.WebsiteDataTypes.ALL, done)

    def _forget(self, hosts, types, done):
        def belongs(name):
            """WebKit names the whole site, such as example.org for www.example.org."""
            return any(f".{host}".endswith(f".{name}") or name.endswith(f".{host}")
                       for host in hosts)

        def removed(manager, result):
            self.cookies_wanted_changed()
            try:
                done(manager.remove_finish(result))
            except GLib.Error:
                done(False)

        def listed(sites):
            wanted = [data for name, _size, data in sites if name and belongs(name)]
            if wanted:
                self.session.get_website_data_manager().remove(types, wanted, None, removed)
            else:
                done(True)

        self.stored_sites(listed)
