"""User settings and per-site choices."""

from . import paths, storage

SEARCH_ENGINES = {
    "DuckDuckGo": "https://duckduckgo.com/?q={query}",
    "Google": "https://www.google.com/search?q={query}",
    "Bing": "https://www.bing.com/search?q={query}",
    "Brave Search": "https://search.brave.com/search?q={query}",
    "Startpage": "https://www.startpage.com/sp/search?query={query}",
    "Ecosia": "https://www.ecosia.org/search?q={query}",
    "Wikipedia": "https://en.wikipedia.org/w/index.php?search={query}",
}
CUSTOM = "My own"

DEFAULTS = {
    "search_engine": "DuckDuckGo",
    "custom_search": "",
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
    "spell_check": True,
    "default_zoom": 100,
    "downloads_folder": "",
    "ask_download": False,
    "check_updates": True,
}
# These concern the whole program, so every profile uses those of the first one.
SHARED = ("low_memory_graphics", "blocklist_url", "update_filters", "dark_theme", "check_updates")

# Signing in to one of these also signs in to the others.
SAME_LOGIN = {"google.com": ("youtube.com",)}

SITE_KEYS = ("images", "javascript", "blocking")


def _texts(value):
    return {text for text in (value if isinstance(value, list) else ()) if isinstance(text, str)}


class Settings:
    def __init__(self, path=None, first=None):
        """`first` is the settings of the first profile, for the shared ones."""
        self._first = first
        self.path = path or paths.config_dir() / "settings.json"
        stored = storage.load(self.path, {})
        self._values = dict(DEFAULTS)
        for key, default in DEFAULTS.items():
            if type(stored.get(key)) is type(default):
                self._values[key] = stored[key]
        if self._values["search_engine"] not in (*SEARCH_ENGINES, CUSTOM):
            self._values["search_engine"] = DEFAULTS["search_engine"]
        self._values["suspend_minutes"] = min(
            max(self._values["suspend_minutes"], 1), 240)
        self._values["awake_tabs"] = min(max(self._values["awake_tabs"], 0), 50)
        self._values["default_zoom"] = min(max(self._values["default_zoom"], 50), 300)
        sites = stored.get("sites")
        self._password_sites = _texts(stored.get("password_sites"))
        self._never_save = _texts(stored.get("never_save_passwords"))
        self._signed_in = _texts(stored.get("signed_in_sites"))
        self._sign_out = _texts(stored.get("sign_out_sites"))
        self._sites = {}
        for host, choices in (sites.items() if isinstance(sites, dict) else ()):
            if isinstance(choices, dict):
                self._sites[host] = {k: v for k, v in choices.items()
                                     if k in SITE_KEYS and isinstance(v, bool)}

    def __getitem__(self, key):
        return self._first[key] if self._first and key in SHARED else self._values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if self._first and key in SHARED:
            self._first[key] = value
        elif self._values[key] != value:
            self._values[key] = value
            self.save()

    @property
    def search_url(self):
        own = self["custom_search"]
        if self["search_engine"] == CUSTOM and own.startswith("https://") and "%s" in own:
            return own.replace("{", "%7B").replace("}", "%7D").replace("%s", "{query}")
        return SEARCH_ENGINES.get(self["search_engine"], SEARCH_ENGINES["DuckDuckGo"])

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

    @property
    def signed_in_sites(self):
        """Domains whose cookies are kept when Pipit closes."""
        return frozenset(self._signed_in)

    def stay_signed_in_on(self, domain, stay):
        for name in (domain, *SAME_LOGIN.get(domain, ())):
            (self._signed_in.add if stay else self._signed_in.discard)(name)
        self.save()

    def asks_to_stay(self, domain):
        """Should Pipit ask whether to stay signed in here?"""
        return bool(domain) and not (self["stay_signed_in"] or domain in self._signed_in
                                     or domain in self._sign_out)

    def sign_out_of(self, domain):
        """The user does not want to stay signed in here. Do not ask again."""
        self._sign_out.add(domain)
        self.save()

    def forget_all_sites(self):
        self._sites.clear()
        self._signed_in.clear()
        self._sign_out.clear()
        self._password_sites.clear()
        self._never_save.clear()
        self.save()

    def private_copy(self):
        """The same choices for a private window, where changes are not kept."""
        copy = Settings(self.path, self._first)
        copy.save = lambda: True
        return copy

    def save(self):
        return storage.save(self.path, {
            **self._values, "sites": self._sites,
            "signed_in_sites": sorted(self._signed_in),
            "sign_out_sites": sorted(self._sign_out),
            "password_sites": sorted(self._password_sites),
            "never_save_passwords": sorted(self._never_save)})
