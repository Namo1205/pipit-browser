"""New-tab page made of native widgets, so it needs no web process."""

import zlib

from gi.repository import GdkPixbuf, Gio, GLib, Gtk

from ..core import address
from ..core.settings import CHOICES
from .address_entry import AddressEntry
from .widgets import (area_of, box, centred, clear, context_menu, icon_button, label, scrolled,
                      short_label, show_popover, site_icon, text_button)

WIDTH, COLUMNS, SHOWN, LATER = 688, 4, 8, 3
PICTURE = 1920, 1200  # The most that is kept of the user's own picture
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
GUEST_TIPS = (
    PRIVATE_TIPS[0],
    ("Nothing of yours is here", "Bookmarks, passwords and history of the profiles "
     "are out of reach."),
    ("Files are kept", "Downloads stay on this computer. Bookmarks from this window do not."),
)
PARTS = (("sites", "Sites you visit most"), ("later", "Pages to read later"),
         ("memory", "Memory in use"), ("tips", "Tips"))


class StartPage(Gtk.Overlay):
    def __init__(self, browser, on_open):
        super().__init__(hexpand=True, vexpand=True)
        self._on_open, self._browser = on_open, browser
        guest = browser.profile.guest
        title = "Guest window" if guest else "Private window" if browser.private else (
            browser.profile.name if browser.profile.id else "Pipit")
        self.search = AddressEntry(browser, placeholder_text="Search the web or type an address",
                                   primary_icon_name="pipit-search-symbolic")
        self.search.add_css_class("start-search")
        self._parts = box(True, 24)
        self._page = box(True, 24, (label(title, "start-title", xalign=0.5), self.search,
                                    self._parts))
        self._picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER)
        self.set_child(self._picture)
        self.add_overlay(scrolled(centred(self._page, WIDTH)))
        # Again whenever it comes into view: sites and memory change meanwhile.
        self.connect("map", lambda _w: self.fill())
        self.connect("unmap", lambda _w: self._picture.set_paintable(None))

    def fill(self):
        clear(self._parts)
        browser = self._browser
        own = not browser.private and browser.settings["start_picture"] \
            and browser.profile.picture_file.exists()
        self.set_css_classes(["start-page"] if browser.private else ["start-page", (
            "own-picture" if own else f"ground-{browser.settings['start_ground'].lower()}")])
        self._picture.set_filename(str(browser.profile.picture_file) if own else None)
        if browser.private:
            self._parts.append(self._tips(GUEST_TIPS if browser.profile.guest else
                                          PRIVATE_TIPS))
            return
        shown = browser.settings["start_parts"]
        self._parts.append(self._tiles("sites" in shown))
        if "later" in shown:
            waiting = [item for item in browser.reading_list.all() if not item["read"]][:LATER]
            if waiting:
                self._parts.append(self._later(waiting))
        if "tips" in shown:
            self._parts.append(self._tips(TIPS, lambda: self._show_part("tips", False)))
        self._parts.append(self._last_line("memory" in shown))

    # Sites: the user's own first, then those visited most

    def _tiles(self, visited):
        browser = self._browser
        own = browser.profile.shortcuts.all()
        tiles = [self._tile(item["title"], item["url"], lambda b, i=item: self._own_menu(b, i))
                 for item in own]
        known = {address.host_of(item["url"]) for item in own}
        if visited:
            found = [s for s in browser.history.top(SHOWN + len(own))
                     if address.host_of(s["url"]) not in known]
            tiles += [self._tile(s["name"], s["url"], lambda b, s=s: self._visited_menu(b, s))
                      for s in found[:max(SHOWN - len(own), 0)]]
        plus = Gtk.Image(icon_name="pipit-add-symbolic", halign=Gtk.Align.CENTER)
        plus.add_css_class("tile-icon")
        add = Gtk.Button(child=box(True, 8, (plus, label("Add a site", "muted", xalign=0.5))),
                         has_frame=False)
        add.add_css_class("tile")
        add.connect("clicked", lambda b: self._edit(b))
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=8, row_spacing=8,
                        halign=Gtk.Align.CENTER)
        for number, tile in enumerate([*tiles, add]):
            grid.attach(tile, number % COLUMNS, number // COLUMNS, 1, 1)
        return grid

    def _tile(self, name, uri, menu):
        icon = self._browser.icons.path(uri)
        if icon:
            sign = box(children=(site_icon(icon, 28),), halign=Gtk.Align.CENTER)
            sign.get_first_child().set_hexpand(True)
            sign.add_css_class("tile-icon")
        else:
            sign = label(name[:1].upper(), "tile-letter",
                         f"tint-{zlib.crc32(name.encode()) % 6}", xalign=0.5,
                         halign=Gtk.Align.CENTER)
        button = Gtk.Button(child=box(True, 8, (sign, short_label(name, 16, xalign=0.5))),
                            has_frame=False, tooltip_text=uri)
        button.add_css_class("tile")
        button.connect("clicked", lambda _b: self._on_open(uri))
        self._browser.open_by_click(button, uri, middle_only=True)
        right = Gtk.GestureClick(button=3)
        right.connect("pressed", lambda *_: menu(button))
        button.add_controller(right)
        return button

    def _own_menu(self, button, item):
        sites = self._browser.profile.shortcuts
        place, count = sites.all().index(item), len(sites.all())

        def move(offset):
            sites.move(item, offset)
            self.fill()

        def remove():
            sites.remove(item)
            self.fill()

        context_menu(button, [
            [("Open in a new tab", lambda: self._browser.open_page(item["url"], True), True)],
            [("Change…", lambda: self._edit(self._parts, item), True),
             ("Move left", lambda: move(-1), place > 0),
             ("Move right", lambda: move(1), place < count - 1)],
            [("Remove", remove, True)]])

    def _visited_menu(self, button, site):
        def keep():
            self._browser.profile.shortcuts.put({"url": site["url"], "title": site["name"]})
            self.fill()

        def forget():
            self._browser.history.remove_host(address.host_of(site["url"]))
            self.fill()

        context_menu(button, [
            [("Open in a new tab", lambda: self._browser.open_page(site["url"], True), True)],
            [("Always show here", keep, True)],
            [("Forget all visits to this site", forget, True)]])

    def _edit(self, near, item=None):
        """Add a site, or change one."""
        name = Gtk.Entry(text=item["title"] if item else "", placeholder_text="Name",
                         max_length=60)
        uri = Gtk.Entry(text=item["url"] if item else "", placeholder_text="Address, such as "
                        "example.org", width_chars=32)
        popover = Gtk.Popover()

        def accept():
            text = uri.get_text().strip()
            if not address.looks_like_address(text):
                uri.add_css_class("error")
                return
            found = address.resolve(text, "")
            self._browser.profile.shortcuts.put({
                "url": found, "title": name.get_text().strip()
                or address.host_of(found).removeprefix("www.")}, item)
            popover.popdown()
            self.fill()

        for entry in (name, uri):
            entry.connect("activate", lambda _e: accept())
        popover.set_child(box(True, 10, (
            label("Change the site" if item else "Add a site", "section"), uri, name,
            text_button("Save", accept, "suggested-action", halign=Gtk.Align.END)),
            margin_top=8, margin_bottom=8, margin_start=8, margin_end=8))
        # Buttons go away when the page is filled again, so it hangs on the page.
        show_popover(popover, self._page, area_of(near, self._page))

    # Below the sites

    def _later(self, items):
        rows = box(True, 2, (label("To read", "section", margin_start=8),))
        for item in items:
            row = Gtk.Button(has_frame=False, tooltip_text=item["url"], child=box(
                spacing=10, children=(
                    site_icon(self._browser.icons.path(item["url"])),
                    short_label(item["title"], 52, hexpand=True),
                    label(address.host_of(item["url"]), "muted", "small"))))
            row.add_css_class("menu-row")
            row.connect("clicked", lambda _b, i=item: self._browser.read_now(i))
            rows.append(row)
        rows.add_css_class("card")
        return rows

    @staticmethod
    def _tips(tips, close=None):
        row = box(spacing=12, homogeneous=True)
        for heading, text in tips:
            card = box(True, 6, (label(heading, "section"),
                                 label(text, "muted", wrap=True, max_width_chars=24, yalign=0)))
            card.add_css_class("card")
            row.append(card)
        if not close:
            return row
        return box(True, 4, (row, text_button("Hide the tips", close, "flat", "small",
                                              halign=Gtk.Align.END)))

    def _last_line(self, memory):
        """How much memory is in use, and the button to change this page."""
        line = box(spacing=6, halign=Gtk.Align.CENTER)
        text = self._browser.memory_text() if memory else ""
        if text:
            button = Gtk.Button(has_frame=False, action_name="win.show-memory", child=box(
                spacing=8, children=(Gtk.Image(icon_name="pipit-memory-symbolic"),
                                     label(text, "muted", "small"))))
            line.append(button)
        change = icon_button("settings", "Change this page", lambda: self._choices(change))
        line.append(change)
        return line

    def _show_part(self, part, on):
        settings = self._browser.settings
        others = [name for name in settings["start_parts"] if name != part]
        settings["start_parts"] = [*others, part] if on else others
        self.fill()

    def _choices(self, near):
        settings = self._browser.settings
        grounds, first = Gtk.Grid(row_spacing=6, column_spacing=6), None
        for number, name in enumerate(CHOICES["start_ground"]):
            pick = Gtk.ToggleButton(label=name, active=settings["start_ground"] == name,
                                    group=first, width_request=92)
            pick.add_css_class("ground-pick")
            pick.add_css_class(f"ground-{name.lower()}")

            def picked(button, name=name):
                if button.get_active():
                    settings["start_picture"], settings["start_ground"] = False, name
                    self.fill()

            pick.connect("toggled", picked)
            first = first or pick
            grounds.attach(pick, number % 3, number // 3, 1, 1)
        content = box(True, 8, (
            label("Ground", "section"), grounds,
            text_button("A picture of my own…", self._choose_picture),
            label("Show", "section", margin_top=6)),
            margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        for part, title in PARTS:
            check = Gtk.CheckButton(label=title, active=part in settings["start_parts"])
            check.connect("toggled", lambda c, p=part: self._show_part(p, c.get_active()))
            content.append(check)
        show_popover(Gtk.Popover(child=content), self._page, area_of(near, self._page))

    def _choose_picture(self):
        def chosen(dialog, result):
            try:
                self.use_picture(dialog.open_finish(result).get_path())
            except GLib.Error:
                pass  # Cancelled.

        pictures = Gtk.FileFilter(name="Pictures")
        pictures.add_pixbuf_formats()
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(pictures)
        Gtk.FileDialog(title="A picture for the start page", filters=filters).open(
            self.get_root(), None, chosen)

    def use_picture(self, path):
        """Keep a copy no larger than a screen: a photo from a camera would need 50 MB."""
        profile = self._browser.profile
        try:
            _kind, width, height = GdkPixbuf.Pixbuf.get_file_info(path)
            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                path, min(width, PICTURE[0]), min(height, PICTURE[1]), True) \
                .apply_embedded_orientation()
            if picture.get_has_alpha():
                picture = picture.composite_color_simple(
                    picture.get_width(), picture.get_height(), GdkPixbuf.InterpType.NEAREST,
                    255, 8, 0xffffff, 0xffffff)
            picture.savev(str(profile.picture_file), "jpeg", ["quality"], ["88"])
        except GLib.Error as error:
            self._browser.report(error.message)
            return
        self._browser.settings["start_picture"] = True
        self.fill()
