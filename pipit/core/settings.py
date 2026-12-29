"""User settings and per-site choices."""

from . import paths, storage

SEARCH_ENGINES = {
    "DuckDuckGo": "https://duckduckgo.com/?q={query}",
    "Google": "https://www.google.com/search?q={query}",
    "Bing": "https://www.bing.com/search?q={query}",
}

DEFAULTS = {
    "search_engine": "DuckDuckGo",
    "suspend_enabled": True,
    "suspend_minutes": 10,
    "awake_tabs": 2,
    "low_memory_graphics": True,
    "block_ads": True,
    "blocklist_url": "",
    "stay_signed_in": False,
    "restore_tabs": False,
    "update_filters": False,
    "dark_theme": False,
    "vertical_tabs": False,
    "bookmarks_bar": True,
    "offer_passwords": True,
}

SITE_KEYS = ("images", "javascript", "blocking")


class Settings:
    def __init__(self, path=None):
        self.path = path or paths.config_dir() / "settings.json"
        stored = storage.load(self.path, {})
        self._values = dict(DEFAULTS)
        for key, default in DEFAULTS.items():
            if type(stored.get(key)) is type(default):
                self._values[key] = stored[key]
        if self._values["search_engine"] not in SEARCH_ENGINES:
            self._values["search_engine"] = DEFAULTS["search_engine"]
        self._values["suspend_minutes"] = min(
            max(self._values["suspend_minutes"], 1), 240)
        self._values["awake_tabs"] = min(max(self._values["awake_tabs"], 0), 50)
        sites = stored.get("sites")
        trusted = stored.get("password_sites")
        self._password_sites = {s for s in (trusted if isinstance(trusted, list) else ())
                                if isinstance(s, str)}
        never = stored.get("never_save_passwords")
        self._never_save = {s for s in (never if isinstance(never, list) else ())
                            if isinstance(s, str)}
        self._sites = {}
        for host, choices in (sites.items() if isinstance(sites, dict) else ()):
            if isinstance(choices, dict):
                self._sites[host] = {k: v for k, v in choices.items()
                                     if k in SITE_KEYS and isinstance(v, bool)}

    def __getitem__(self, key):
        return self._values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if self._values[key] != value:
            self._values[key] = value
            self.save()

    @property
    def search_url(self):
        return SEARCH_ENGINES[self["search_engine"]]

    def site(self, host):
        """Remembered choices for a host; an empty dict if there are none."""
        return dict(self._sites.get(host, {}))

    def remember_site(self, host, choices):
        """Replace the remembered choices for a host; none removes it."""
        if not host:
            return
        self._sites[host] = {k: bool(choices[k]) for k in SITE_KEYS if k in choices}
        if not self._sites[host]:
            del self._sites[host]
        self.save()

    def knows_password_site(self, domain):
        return domain in self._password_sites

    def trust_password_site(self, domain):
        self._password_sites.add(domain)
        self.save()

    def offers_password(self, domain):
        """May Pipit ask to save a password typed on this site?"""
        return self["offer_passwords"] and domain not in self._never_save

    def never_save_password(self, domain):
        self._never_save.add(domain)
        self.save()

    def forget_all_sites(self):
        self._sites.clear()
        self._password_sites.clear()
        self._never_save.clear()
        self.save()

    def private_copy(self):
        """The same choices for a private window, where changes are not kept."""
        copy = Settings(self.path)
        copy.save = lambda: True
        return copy

    def save(self):
        return storage.save(self.path, {
            **self._values, "sites": self._sites,
            "password_sites": sorted(self._password_sites),
            "never_save_passwords": sorted(self._never_save)})
