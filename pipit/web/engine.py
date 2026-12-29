"""The WebKit objects shared by every tab.

Imported only when the first page opens, so an idle browser does not pay
for WebKit.
"""

import shutil

from gi.repository import WebKit

from ..core import paths

WEB_PROCESS_LIMIT_MB = 600


def _delete_saved_logins(data, cache):
    for folder in (data / "webkit", cache / "webkit"):
        shutil.rmtree(folder, ignore_errors=True)
    for file in data.glob("cookies.sqlite*"):
        file.unlink(missing_ok=True)


class Engine:
    def __init__(self, settings, blocker, private=False):
        self.settings = settings
        data = paths.ensure(paths.data_dir())
        cache = paths.ensure(paths.cache_dir())
        self.private = private

        # WebKit drops its caches as a page process nears this size. It is
        # never killed for it: the default kill threshold is off.
        pressure = WebKit.MemoryPressureSettings.new()
        pressure.set_memory_limit(WEB_PROCESS_LIMIT_MB)
        self.context = WebKit.WebContext(memory_pressure_settings=pressure)
        self.context.set_cache_model(WebKit.CacheModel.DOCUMENT_BROWSER)

        if settings["stay_signed_in"] and not private:
            self.session = WebKit.NetworkSession.new(str(data / "webkit"), str(cache / "webkit"))
            self.session.get_cookie_manager().set_persistent_storage(
                str(data / "cookies.sqlite"), WebKit.CookiePersistentStorage.SQLITE)
        else:
            # Logins live in memory only and end when Pipit closes.
            self.session = WebKit.NetworkSession.new_ephemeral()
            if not private:
                _delete_saved_logins(data, cache)
        self.session.set_itp_enabled(True)
        self.session.set_persistent_credential_storage_enabled(False)
        self.session.get_website_data_manager().set_favicons_enabled(True)
        self.http_allowed = set()  # Hosts the user opened without encryption.
        self.blocker = blocker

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
