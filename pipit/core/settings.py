"""User settings and per-site choices."""

from urllib.parse import quote

from . import address, paths, storage

SEARCH_ENGINES = {
    "DuckDuckGo": "https://duckduckgo.com/?q={query}",
    "Google": "https://www.google.com/search?q={query}",
    "Bing": "https://www.bing.com/search?q={query}",
    "Brave Search": "https://search.brave.com/search?q={query}",
    "Startpage": "https://www.startpage.com/sp/search?query={query}",
    "Ecosia": "https://www.ecosia.org/search?q={query}",
    "Wikipedia": "https://en.wikipedia.org/w/index.php?search={query}",
}
# Sites that can write the email of a mailto: link, with the addresses they give to browsers.
MAIL_SITES = {
    "Gmail": "https://mail.google.com/mail/?extsrc=mailto&url=%s",
    "Outlook": "https://outlook.live.com/mail/deeplink/compose?to=%s",
    "Outlook for work": "https://outlook.office.com/mail/deeplink/compose?to=%s",
    "Yahoo Mail": "https://compose.mail.yahoo.com/?To=%s",
}
CUSTOM = "My own"

DEFAULTS = {
    # Look
    "theme": "light",
    "accent": "Lake",
    "vertical_tabs": False,
    "side_rail": True,
    "side_right": False,
    "bookmarks_bar": True,
    "home_button": False,
    "home_page": "",
    "toolbar_buttons": [],  # Names of actions: see ui/menu.py
    "tab_previews": True,
    "start_ground": "Plain",
    "start_parts": ["sites", "later", "memory", "tips"],
    "start_picture": False,  # The user's own: see ui/start_page.py
    # Pages
    "default_zoom": 100,
    "font_family": "",
    "font_size": 16,
    "minimum_font_size": 0,
    "languages": [],
    "autoplay": "allow",
    "spell_check": True,
    "offer_translation": True,
    "languages_read": [],  # Besides `languages`: pages in these need no translation.
    "focus_outline": False,
    "swipe_back": False,
    "mail_site": "",  # Ubuntu's mail program
    "custom_mail": "",
    "reading_font": "serif",
    "reading_size": 19,
    "reading_ground": "like Pipit",
    "reading_space": 165,  # Between lines, in percent of the size
    # Search and start
    "search_engine": "DuckDuckGo",
    "custom_search": "",
    "keywords": {},
    "online_suggestions": False,
    "restore_tabs": False,
    "startup_pages": [],
    # Memory
    "suspend_enabled": True,
    "suspend_minutes": 10,
    "awake_tabs": 1,
    "memory_goal": 0,
    "battery_saver": True,
    "graphics": "auto",  # See web/graphics.py
    # Privacy and safety
    "stay_signed_in": True,
    "offer_passwords": True,
    "offer_details": True,
    "block_ads": True,
    "blocklist_url": "",
    "update_filters": False,
    "warn_dangerous": True,
    "never_ask": [],  # What no site may ask for: names of PERMISSIONS in window.py
    # Downloads and updates
    "downloads_folder": "",
    "ask_download": False,
    "open_pdf": True,
    "open_kinds": [],  # Files to open when they are finished: see filenames.kind
    "check_updates": True,
}
# These concern the whole program, so every profile uses those of the first one.
SHARED = ("graphics", "blocklist_url", "update_filters", "theme", "accent",
          "check_updates", "memory_goal", "battery_saver", "warn_dangerous")
CHOICES = {
    "theme": ("light", "dark", "system"),
    "accent": ("Lake", "Moss", "Plum", "Berry", "Clay", "Slate"),
    "search_engine": (*SEARCH_ENGINES, CUSTOM),
    "mail_site": ("", *MAIL_SITES, CUSTOM),
    "autoplay": ("allow", "silent", "never"),
    "graphics": ("auto", "smooth", "least"),
    "reading_font": ("serif", "sans-serif"),
    "reading_ground": ("like Pipit", "light", "sepia", "dark"),
    "start_ground": ("Plain", "Dawn", "Meadow", "Sea", "Dusk", "Night"),
}
LIMITS = {"suspend_minutes": (1, 240), "awake_tabs": (0, 50), "default_zoom": (50, 300),
          "font_size": (9, 40), "minimum_font_size": (0, 30), "memory_goal": (0, 64000),
          "reading_size": (14, 34), "reading_space": (120, 240)}

# Signing in to one of these also signs in to the others.
SAME_LOGIN = {"google.com": ("youtube.com",)}

# What can be chosen for one site: yes or no, or not at all for the usual.
ASKED = ("camera", "microphone", "location", "notifications")  # What pages ask for
SITE_KEYS = ("images", "javascript", "blocking", "sleep", "popups", "sound", *ASKED)


def _checked(key, value):
    """A stored value if it is usable, or the default."""
    default = DEFAULTS[key]
    if type(value) is not type(default) or value not in CHOICES.get(key, (value,)):
        return default.copy() if isinstance(default, (list, dict)) else default
    if key in LIMITS:
        return min(max(value, LIMITS[key][0]), LIMITS[key][1])
    if isinstance(default, list):
        return [text for text in value if isinstance(text, str)]
    if isinstance(default, dict):
        return {k: v for k, v in value.items() if isinstance(v, str)}
    return value


def _site(choices):
    """The usable choices for a site."""
    found = {k: choices[k] for k in SITE_KEYS if isinstance(choices.get(k), bool)}
    zoom = choices.get("zoom")
    if isinstance(zoom, int) and not isinstance(zoom, bool) and 30 <= zoom <= 400:
        found["zoom"] = zoom  # In percent
    return found


def _texts(value):
    return {text for text in (value if isinstance(value, list) else ()) if isinstance(text, str)}


class Settings:
    def __init__(self, path=None, first=None):
        """`first` is the settings of the first profile, for the shared ones."""
        self._first = first
        self.path = path or paths.config_dir() / "settings.json"
        stored = storage.load(self.path, {})
        if stored.get("dark_theme") is True:  # Until version 1.6.2
            stored.setdefault("theme", "dark")
        if stored.get("low_memory_graphics") is False:  # Until version 2.0.2; it was on
            stored.setdefault("graphics", "smooth")
        self._values = {key: _checked(key, stored.get(key)) for key in DEFAULTS}
        sites = stored.get("sites")
        self._password_sites = _texts(stored.get("password_sites"))
        self._never_save = _texts(stored.get("never_save_passwords"))
        self._signed_in = _texts(stored.get("signed_in_sites"))
        self._sign_out = _texts(stored.get("sign_out_sites"))
        # Until version 2.0.0 logins ended with Pipit, and nobody was asked about it.
        self.asks_about_logins = (stored.get("stay_signed_in") is False
                                  and stored.get("asked_about_logins") is not True)
        self._sites = {}
        for host, choices in (sites.items() if isinstance(sites, dict) else ()):
            if isinstance(choices, dict) and _site(choices):
                self._sites[host] = _site(choices)

    def __getitem__(self, key):
        return self._first[key] if self._first and key in SHARED else self._values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if key == "stay_signed_in" and self.asks_about_logins:
            self.asks_about_logins = False
            self._values[key] = value
            self.save()
        elif self._first and key in SHARED:
            self._first[key] = value
        elif self._values[key] != value:
            self._values[key] = value
            self.save()

    def put_checked(self, key, value):
        """For a value from a file, which may be anything."""
        self[key] = _checked(key, value)

    @property
    def search_url(self):
        own = self["custom_search"]
        if self["search_engine"] == CUSTOM and own.startswith("https://") and "%s" in own:
            return own.replace("{", "%7B").replace("}", "%7D").replace("%s", "{query}")
        return SEARCH_ENGINES.get(self["search_engine"], SEARCH_ENGINES["DuckDuckGo"])

    def mail_page(self, link):
        """Where to write the email of a mailto: link. Empty for Ubuntu's mail program."""
        page = self["custom_mail"] if self["mail_site"] == CUSTOM else \
            MAIL_SITES.get(self["mail_site"], "")
        return page.replace("%s", quote(link, safe="")) \
            if page.startswith("https://") and "%s" in page else ""

    def site(self, place):
        """Remembered choices for a site; an empty dict if there are none.

        `place` is a host, perhaps with a port: see address.place_of. What pages ask for,
        such as the camera, is allowed for one port only. All else counts for the host.
        """
        host = address.host_in(place)
        found = dict(self._sites.get(host, {}))
        if host != place:
            found = {k: v for k, v in found.items() if k not in ASKED or not v}
            found.update(self._sites.get(place, {}))
        return found

    def choose_for_site(self, place, **choices):
        """Remember some choices for a site. None goes back to the usual."""
        for name, value in choices.items():
            where = place if name in ASKED else address.host_in(place)
            if not where:
                continue
            self._sites[where] = _site({**self._sites.get(where, {}), name: value})
            if not self._sites[where]:
                del self._sites[where]
        self.save()

    def sites(self):
        """All hosts with remembered choices."""
        return {host: dict(choices) for host, choices in sorted(self._sites.items())}

    def forget_site(self, host):
        self._sites.pop(host, None)
        self._never_save.discard(host)
        self.save()

    def knows_password_site(self, domain):
        return domain in self._password_sites

    def trust_password_site(self, domain):
        self._password_sites.add(domain)
        self.save()

    def offers_password(self, domain):
        """May Pipit ask to save a password typed on this site?"""
        return self["offer_passwords"] and domain not in self._never_save

    @property
    def never_save_sites(self):
        return frozenset(self._never_save)

    def never_save_password(self, domain):
        self._never_save.add(domain)
        self.save()

    @property
    def signed_in_sites(self):
        """Domains whose logins are kept when Pipit closes, whatever else is chosen."""
        return frozenset(self._signed_in)

    def stay_signed_in_on(self, domain, stay):
        for name in (domain, *SAME_LOGIN.get(domain, ())):
            (self._signed_in.add if stay else self._signed_in.discard)(name)
        self.save()

    @staticmethod
    def main_site(domain):
        """The one that signs in to `domain` too, or `domain` itself."""
        return next((main for main, others in SAME_LOGIN.items() if domain in others), domain)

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
            "asked_about_logins": not self.asks_about_logins,
            "password_sites": sorted(self._password_sites),
            "never_save_passwords": sorted(self._never_save)})
