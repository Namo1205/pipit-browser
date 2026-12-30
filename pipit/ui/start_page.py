"""New-tab page made of native widgets, so it needs no web process."""

import zlib

from gi.repository import Gtk

from ..core import address
from .widgets import box, label, short_label, site_icon

COLUMNS, SHOWN = 4, 8
TIPS = (
    ("Ads are blocked", "Ads and trackers are removed automatically. If a site breaks, "
     "press the shield beside its address."),
    ("Tabs go to sleep", "Tabs you are not using give their memory back, "
     "and wake when you select them."),
    ("Logins stay private", "Pipit asks before it keeps you signed in to a site. Other logins end "
     "when it closes."),
)
PRIVATE_TIPS = (
    ("Nothing is remembered", "Pages, searches and logins from this window "
     "are forgotten when you close it."),
    ("Files are kept", "Downloads and bookmarks you save stay on this computer."),
    ("You are not invisible", "Websites, your network and your internet provider "
     "can still see your visits."),
)


class StartPage(Gtk.ScrolledWindow):
    def __init__(self, browser, on_open):
        super().__init__(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._on_open = on_open
        self._browser = browser
        page = box(True, 24, halign=Gtk.Align.CENTER, width_request=640)
        page.add_css_class("start-page")
        page.append(label("Private window" if browser.private else browser.profile.name
                          if browser.profile.id else "Pipit", "big-title", xalign=0.5))

        search = Gtk.Entry(placeholder_text="Search the web or type an address",
                           primary_icon_name="system-search-symbolic")
        search.add_css_class("start-search")
        search.connect("activate", self._on_search)
        page.append(search)

        sites = [] if browser.private else browser.history.top(SHOWN)
        if sites:
            page.append(label("Your most visited sites", "section"))
            page.append(self._tiles(sites))
        page.append(self._tips(PRIVATE_TIPS if browser.private else TIPS))
        self.set_child(page)

    def _on_search(self, entry):
        self._on_open(address.resolve(entry.get_text(), self._browser.settings.search_url))

    def _tiles(self, sites):
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=8, row_spacing=8)
        for index, site in enumerate(sites):
            icon = self._browser.icons.path(site["url"])
            if icon:
                sign = box(children=(site_icon(icon, 28),), halign=Gtk.Align.CENTER)
                sign.get_first_child().set_hexpand(True)
                sign.add_css_class("tile-icon")
            else:
                sign = label(site["name"][:1].upper(), "tile-letter",
                             f"tint-{zlib.crc32(site['name'].encode()) % 6}",
                             xalign=0.5, halign=Gtk.Align.CENTER)
            content = box(True, 8, (sign, short_label(site["name"], 16, xalign=0.5)))
            button = Gtk.Button(child=content, has_frame=False, tooltip_text=site["url"])
            button.add_css_class("tile")
            button.connect("clicked", lambda _b, url=site["url"]: self._on_open(url))
            grid.attach(button, index % COLUMNS, index // COLUMNS, 1, 1)
        return grid

    @staticmethod
    def _tips(tips):
        row = box(spacing=12, homogeneous=True)
        for heading, text in tips:
            card = box(True, 6, (label(heading, "section"),
                                 label(text, "muted", wrap=True, max_width_chars=24, yalign=0)))
            card.add_css_class("card")
            row.append(card)
        return row
