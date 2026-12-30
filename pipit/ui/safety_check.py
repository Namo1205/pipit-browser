"""Window that looks whether everything that protects the user is on."""

import time

from gi.repository import Gtk

from .. import __version__
from ..core import dangerous
from .site_panel import CHOICES
from .widgets import box, clear, as_dialog, label, scrolled, text_button

ASKED = ("camera", "microphone", "location", "notifications")


def _day(seconds):
    days = int((time.time() - seconds) // 86400)
    return "today" if days < 1 else "yesterday" if days == 1 else f"{days} days ago"


class SafetyCheck(Gtk.Window):
    def __init__(self, parent, app):
        super().__init__(title="Safety check", transient_for=parent, modal=True,
                         default_width=600, default_height=560, destroy_with_parent=True)
        self._parent, self._app = parent, app
        self._rows = box(True, 10, margin_top=20, margin_bottom=20, margin_start=24,
                         margin_end=24)
        self.set_child(scrolled(self._rows))
        as_dialog(self)
        self.fill()

    def _row(self, good, title, detail, *buttons):
        """`good` is True, False, or None for something to know."""
        icon = Gtk.Image(icon_name="pipit-{}-symbolic".format(
            {True: "check", False: "warning", None: "info"}[good]), pixel_size=20,
            valign=Gtk.Align.START, margin_top=2)
        icon.add_css_class({True: "good", False: "danger", None: "muted"}[good])
        row = box(spacing=14, children=(icon, box(True, 2, (
            label(title, "section" if good is not False else "danger"),
            label(detail, "muted", wrap=True, max_width_chars=46)), hexpand=True)))
        for text, run in buttons:
            row.append(text_button(text, run, valign=Gtk.Align.CENTER))
        row.add_css_class("card")
        self._rows.append(row)

    def fill(self):
        clear(self._rows)
        for check in (self._version, self._dangers, self._blocking, self._passwords,
                      self._permissions, self._add_ons, self._logins):
            check()

    def _instead(self, show):
        self.close()
        show()

    def _turn_on(self, key):
        self._parent.profile.settings[key] = True
        self._app.setting_changed(key)
        self.fill()

    def _version(self):
        updates = self._app.updates
        if updates.version:
            self._row(False, f"Pipit {updates.version} is available",
                      f"You have {__version__}. New versions also fix safety problems.",
                      ("Update", lambda: self._instead(updates.install)))
            return
        self._row(True, f"Pipit {__version__}", "No newer version is known. The web engine "
                  "itself is kept safe by Ubuntu's own updates.",
                  ("Look now", lambda: updates.check_now(lambda _message: self.fill())))

    def _dangers(self):
        if not self._app.settings["warn_dangerous"]:
            self._row(False, "Dangerous sites open without a warning", "Pipit can compare sites "
                      "with a list on this computer.",
                      ("Turn on", lambda: self._turn_on("warn_dangerous")))
            return
        count, changed = dangerous.state()
        self._row(True if count else None, "You are warned about dangerous sites",
                  f"The list knows {count:,} sites and is from {_day(changed)}." if count else
                  "The list has not been fetched yet. That happens a moment after the start.")

    def _blocking(self):
        if self._parent.profile.settings["block_ads"]:
            self._row(True, "Ads and trackers are blocked", "On all sites, except where you "
                      "turned this off.")
        else:
            self._row(False, "Ads and trackers are not blocked", "Many follow you from site to "
                      "site.", ("Turn on", lambda: self._turn_on("block_ads")))

    def _passwords(self):
        self._row(None, "Passwords", "Find those that are used twice, easy to guess or known "
                  "from leaks. This needs your main password.",
                  ("Check…", lambda: self._instead(
                      lambda: self._parent.logins.show_all(check=True))))

    def _permissions(self):
        settings = self._parent.profile.settings
        allowed = {host: [key for key in ASKED if choices.get(key)]
                   for host, choices in settings.sites().items()}
        allowed = {host: keys for host, keys in allowed.items() if keys}
        if not allowed:
            self._row(True, "Permissions", "No site may use your camera, microphone or location, "
                      "or send notifications, without asking first.")
            return
        names = {key: title.lower() for key, title, _texts in CHOICES}

        def take_away():
            for host, keys in allowed.items():
                settings.choose_for_site(host, **{key: None for key in keys})
            self.fill()

        self._row(None, "Some sites have permissions", "\n".join(
            f"{host}: {', '.join(names[key] for key in keys)}"
            for host, keys in list(allowed.items())[:12]), ("Take them away", take_away))

    def _add_ons(self):
        count = sum(item["on"] for item in self._parent.profile.scripts.all())
        if count:
            self._row(None, f"{count} add-on{'s' if count != 1 else ''} can read pages",
                      "Keep only those you trust.",
                      ("Open…", lambda: self._instead(self._parent.show_add_ons)))

    def _logins(self):
        settings = self._parent.profile.settings
        if settings["stay_signed_in"]:
            self._row(None, "You stay signed in everywhere", "Anyone who uses this computer "
                      "account is signed in to your sites too.")
        else:
            count = len(settings.signed_in_sites)
            self._row(True, "Logins end when Pipit closes", f"Except on {count} site"
                      f"{'s' if count != 1 else ''} where you chose to stay signed in."
                      if count else "On all sites.")
