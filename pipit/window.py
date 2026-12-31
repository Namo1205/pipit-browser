"""The browser window: layout, actions, and what its parts ask of it."""

import time

from gi.repository import Gdk, Gio, GLib, Gtk

from .core import address
from .core.history import NoHistory
from .keys import NUMBERS, PAGE_FIRST, SHORTCUTS
from .page_tools import PageTools
from .tabs.manager import TabManager
from .tabs.suspender import Suspender
from .tabs.tab import LIVE
from .ui import launch, theme
from .ui.bookmark_editor import BookmarkEditor
from .ui.bookmarks_bar import BookmarksBar
from .ui.discard import discard, discard_when_closed
from .ui.find_bar import FindBar
from .ui.logins import Logins
from .ui.notice import Notice
from .ui.page_overlay import PageOverlay
from .ui.password_notice import PasswordNotice
from .ui.profiles import ProfileButton
from .ui.side import Side
from .ui.stay_bar import StayBar
from .ui.tab_views import TabBar
from .ui.toolbar import Toolbar
from .ui.update_bar import UpdateBar
from .web import hardening

ZOOM_STEP = 1.1
NOT_FOR_GUESTS = ("settings", "show-passwords", "show-details", "fill-password", "safety-check",
                  "import-data", "clear-data", "clear-all", "install-app", "read-later")
PERMISSIONS = {"camera": "use your camera", "microphone": "listen to your microphone",
               "location": "know your location", "notifications": "show notifications"}


class Window(Gtk.ApplicationWindow):
    """Also the `browser` object that tabs talk to."""

    def __init__(self, app, profile, private=False, web_app=""):
        """`web_app` is the address of a page kept as an app, which gets a plain window."""
        super().__init__(application=app, title="Pipit", default_width=1180, default_height=780)
        self.profile = profile
        self.private = private
        self.web_app = web_app
        self.kiosk = False    # Only the page, for a screen that everybody can use
        self.settings = profile.settings.private_copy() if private else profile.settings
        self.history = NoHistory(profile.history) if private else profile.history
        self.bookmarks, self.icons = profile.bookmarks, profile.icons
        self.reading_list = profile.reading_list
        self._app = app
        self._engine = None
        self._downloads = []  # Those started in this window
        self._finished = []   # In a private window, which adds nothing to the kept list
        self._refused = set()  # (host, permission), until the window closes
        self._may_close = False
        self._bare = False    # Only the page is shown
        self.own_name = ""    # Given by the user, for the title
        self._reading_bar = None  # Above a page in the reading view
        if private:
            self.add_css_class("private-window")

        self.tools = PageTools(self)
        self.toolbar = Toolbar(self, app, ProfileButton(self, app))
        self.set_titlebar(self.toolbar)
        self.tabs = TabManager(self)
        self.tabs.connect("current-changed", self._on_current_changed)
        self.tabs.connect("empty", lambda _tabs: self.close())
        self._tab_bar = TabBar(self.tabs)
        self.side = Side(self)
        self._bookmarks_bar = BookmarksBar(self, lambda: self.side.toggle("bookmarks"))
        self._update_bar = UpdateBar(self, app)
        self.notice = Notice()
        self._notice = PasswordNotice(self._trust_password_site, self.leave_page)
        self.logins = Logins(self, profile.vault, self.toolbar.key)
        self._stay_bar = StayBar(self, self.logins.bar)
        self._overlay = PageOverlay(self.tabs)
        self._overlay.add_css_class("page-area")
        self.find_bar = FindBar(self)

        self.page_bars = page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.reading_aloud = None  # The bar in ui/read_aloud.py, while it is open
        for part in (self._update_bar, self.notice, self._notice, self.logins.bar,
                     self._stay_bar, self._overlay, self.find_bar):
            page.append(part)
        self._middle = Gtk.Box()
        self._middle.append(self.side)
        self._middle.append(page)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for part in (self._tab_bar, self._bookmarks_bar, self._middle):
            content.append(part)
        self.set_child(content)
        self.apply_layout()
        self._suspender = Suspender(self.tabs, self.settings, app.meter)
        self._add_actions()
        self.show_update()
        self.connect("close-request", self._on_close_request)
        discard_when_closed(self)
        self.connect("notify::is-active", lambda *_: self.is_active() and app.window_active(self))
        self.connect("notify::fullscreened", lambda *_: self._show_only_page(self.is_fullscreen()))
        self.show_profile()
        self.show_update()

    def let_go(self):
        """After closing: see ui/discard.py."""
        for name in self.list_actions():
            self.remove_action(name)
        self._actions.clear()

    # Services for tabs

    @property
    def default_zoom(self):
        return self.settings["default_zoom"] / 100

    @property
    def dark(self):
        return theme.is_dark(self.settings["theme"])

    @property
    def engine(self):
        """Created with the first page. See web/engine.py."""
        if self._engine is None:
            self._engine = (self.profile.new_engine(self.settings, True) if self.private
                            else self.profile.engine)
            self._added = self._engine.downloads.connect("added", self._on_download)
        return self._engine

    @property
    def used_engine(self):
        """None if no page was opened here."""
        return self._engine

    def views(self):
        return [tab.view for tab in self.tabs.all() if tab.view]

    def page_loaded(self):
        self._app.page_loaded()

    def going_to_sleep(self):
        self._app.meter.going_to_sleep()

    def open_page(self, uri, background=False):
        """Here, or in a new tab behind this one."""
        if background:
            self.open_tab(uri, True, self.tabs.current)
        elif uri.startswith(("http://", "https://", "file://")):
            self.tabs.current.load(uri)
            self.focus_page()

    def open_by_click(self, widget, uri, middle_only=False):
        """A click opens it here; with Ctrl or the middle button it opens behind this tab."""
        click = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)

        def released(gesture, _count, _x, _y):
            button = gesture.get_current_button()
            ctrl = gesture.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK
            if button == 2 or button == 1 and ctrl:
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                self.open_page(uri, True)

        click.connect("released", released)
        widget.add_controller(click)
        if not middle_only:
            widget.connect("clicked", lambda _b: self.open_page(uri))

    def open_tab(self, uri="", background=False, after=None):
        if self.web_app and len(self.tabs.order):
            return self._app.normal_window(self.profile).open_tab(uri)
        tab = self.tabs.open(uri, background, after)
        if not background:
            self.focus_page()
        return tab

    def adopt_view(self, view, opener):
        window = self._app.normal_window(self.profile) if self.web_app else self
        window.tabs.open(after=opener, view=view)
        window.focus_page()

    def open_beside(self, uri, tab):
        """In the other half of the window, next to a page."""
        partner = self.tabs.partner(tab)
        if self.web_app:
            self.open_tab(uri)
        elif partner:
            partner.load(uri)
        else:
            self.tabs.split(tab, self.tabs.open(uri, background=True, after=tab))

    def open_selected(self):
        """The text selected last, in any program, as an address or a search."""
        def got(clipboard, result):
            try:
                text = " ".join((clipboard.read_text_finish(result) or "").split())[:2000]
            except GLib.Error:
                text = ""  # Nothing is selected.
            self.open_tab(address.resolve(text, self.settings.search_url) if text else "")

        self.get_display().get_primary_clipboard().read_text_async(None, got)

    def copy(self, text, said):
        self.get_clipboard().set(text)
        self.toast(said)

    def move_out(self, *tabs, into=None):
        """Into another window, or a new one, with their group."""
        if self.private or not into and len(tabs) >= len(self.tabs.order):
            return
        group = tabs[0].group if all(t.group is tabs[0].group for t in tabs) else None
        other = (into or self._app.open_window(self.profile, empty=True)).tabs
        for tab in tabs:
            self.tabs.move_to(tab, other)
        if group:
            other.group(tabs, type(group)(group.name, group.colour))

    def other_profiles(self):
        return [] if self.profile.guest else [
            about for about in self._app.profiles.all() if about["id"] != self.profile.id]

    def open_as(self, profile_id, uri):
        """In a window of another profile."""
        self._app.normal_window(self._app.profile(profile_id)).open_tab(uri)

    def open_private(self, uri=""):
        window = self._app.open_window(self.profile, True, bool(uri))
        if uri:
            window.open_tab(uri)

    def search(self, text):
        self.open_tab(address.search(text, self.settings.search_url), after=self.tabs.current)

    def keep_icon(self, uri, picture):
        """Remember a site's icon for the bookmarks bar and the start page."""
        if self.private or not self.icons.wants(uri):
            return
        if (self.icons.store(uri, picture.save_to_png_bytes().get_data())
                and self.bookmarks.has_host(address.host_of(uri))):
            self._app.bookmarks_changed(self.profile)

    def open_external(self, uri):
        mail = uri[:7].lower() == "mailto:"
        if mail and self.settings.mail_page(uri):
            self.write_mail(uri)
            return
        shown = uri if len(uri) <= 200 else uri[:200] + "…"
        self.ask("Open another application?", f"This page wants to open:\n{shown}", "Open",
                  lambda: self.write_mail(uri) if mail else self.report(launch.open_uri(uri)))

    def write_mail(self, link):
        """The email of a mailto: link, on the site chosen in Settings or in a program."""
        page = self.settings.mail_page(link)
        if page:
            self.open_tab(page)
            return
        error = launch.open_uri(link)
        self.report(error and f"{error}\n\nYou can also write emails with Gmail or another "
                    "site: see Settings, Pages.")

    def ask_permission(self, tab, place, wanted, request):
        """`place` is the site as in address.place_of, `wanted` lists keys of PERMISSIONS.
        Asks in a bar above the page."""
        choices, never = self.settings.site(place), self.settings["never_ask"]
        known = [choices.get(name, False if name in never or (place, name) in self._refused
                             else tab.allowed.get(name)) for name in wanted]

        def answer(allow, keep=False):
            if allow:
                tab.allowed.update(dict.fromkeys(wanted, True))  # Until it leaves this site
            else:
                self._refused.update((place, name) for name in wanted)
            if keep:
                self.settings.choose_for_site(place, **{name: allow for name in wanted})
            tab.question = None
            request.allow() if allow else request.deny()
            if tab.waiting:
                tab.waiting.pop(0)()
            self.refresh()

        if not place or False in known:
            request.deny()
        elif None not in known:
            request.allow()
        elif tab.question:  # One after the other: never change a question while it is read.
            tab.waiting.append(lambda: self.ask_permission(tab, place, wanted, request))
        else:
            what = " and ".join(PERMISSIONS[name] for name in wanted)
            tab.question = f"{place.removesuffix(':80')} wants to {what}.", (
                ("Never on this site", lambda: answer(False, True)),
                ("Not now", lambda: answer(False)),
                ("Always on this site", lambda: answer(True, True)),
                ("Allow this time", lambda: answer(True)))
            self.refresh()

    def show_notification(self, tab, notification):
        """From a page. See App.show_notification."""
        self._app.show_notification(tab, notification)

    def sound_changed(self):
        self._app.sound_changed()

    def start_kiosk(self):
        """Fill the screen with the page, until the window is closed."""
        self.kiosk = True
        self.fullscreen()
        self._show_only_page(True)

    def set_page_fullscreen(self, on, host=""):
        self._show_only_page(on or self.is_fullscreen())
        if on:  # A page could draw a false address bar.
            self.toast(f"{host or 'This page'} fills the screen. Press Esc to leave.")

    def may_save(self, tab, item):
        """Pages may save one file without a click. For more of them the user is asked."""
        if tab.by_click or tab.allowed.get("downloads") or item.url.startswith(
                "blob:webkit-pdfjs-viewer:"):
            tab.by_click = False
            return True
        item.open_by_kind = False
        tab.unasked += 1
        if tab.unasked == 1:
            return True

        def answer(allow):
            tab.question = None
            if allow:
                tab.allowed["downloads"] = True
            item.go_on(allow)
            for run in tab.waiting[:]:
                tab.waiting.remove(run)
                run()
            self.refresh()

        def ask():
            if tab.allowed.get("downloads"):
                item.go_on(True)
            elif tab.question:
                tab.waiting.append(ask)
            else:
                tab.question = f"{tab.host or 'This page'} wants to save " \
                    "several files.", (("Stop", lambda: answer(False)),
                                       ("Allow", lambda: answer(True)))
                self.refresh()

        GLib.idle_add(lambda: ask() and False)
        return False

    def _show_only_page(self, only):
        self._bare = only or self.kiosk
        self.apply_layout()

    def show_link(self, uri):
        self._overlay.show_link(uri)

    def toast(self, text):
        self._overlay.toast(text)

    def focus_page(self):
        tab = self.tabs.current
        if tab and tab.view:
            tab.view.grab_focus()
        elif tab and not self.private:
            self.toolbar.focus_address()

    def _switch_focus(self):
        """Between the page and the address bar, for the keyboard."""
        focus = self.get_focus()
        if focus and focus.is_ancestor(self.toolbar):
            self.focus_page()
        else:
            self.toolbar.focus_address()

    # Services for the tab strip, the menus and the panels

    def sisters(self):
        """The other windows that show the same things as this one."""
        return [] if self.private else [w for w in self.profile.windows if w is not self]

    def shares_with(self, other):
        """Can tabs move between these windows? Pages belong to one set of logins."""
        return self is other or (self.profile is other.profile
                                 and not self.private and not other.private)

    @property
    def tabs_at_side(self):
        return self.profile.settings["vertical_tabs"]

    def toggle_side_tabs(self):
        self.profile.settings["vertical_tabs"] = not self.tabs_at_side
        self._app.setting_changed("vertical_tabs")

    def can_reopen(self):
        return bool(self.tabs.closed or self._app.closed_window(self.profile))

    def reopen(self):
        """The tab closed last, or else the window closed last."""
        if self.tabs.closed:
            self.tabs.reopen()
        else:
            self._app.reopen_window(self.profile)

    def closed_things(self):
        """What was closed lately, the last first: [(title, address, open it again)]."""
        found = [(title, uri, lambda n=number: self.tabs.reopen(n))
                 for number, ((uri, title, _session), _group) in enumerate(self.tabs.closed)][::-1]
        window = not self.private and self._app.closed_window(self.profile)
        if window:
            count = len(window["tabs"])
            found.insert(0, (f"A window with {count} tab{'s' if count != 1 else ''}", "",
                             lambda: self._app.reopen_window(self.profile)))
        return found

    def put_away(self, group):
        """Close the tabs of a group, but keep their addresses."""
        members = self.tabs.order.members(group)
        tabs = [{"url": tab.uri, "title": tab.title} for tab in members if tab.uri]
        self.profile.put_away.add({"name": group.name, "colour": group.colour,
                                   "time": int(time.time()), "tabs": tabs})
        if len(members) == len(self.tabs.order):
            self.open_tab()
        self.tabs.ask_close(members)
        self.toast(f"{group.name or 'The group'} is under Tabs, below the open ones")

    def put_away_groups(self):
        return self.profile.put_away.all()

    def take_out(self, about):
        """Open a group that was put away. Its tabs load when they are looked at."""
        tabs = [self.tabs.open(asleep=(tab["url"], tab["title"] or tab["url"]), background=True)
                for tab in about["tabs"]]
        group = self.tabs.group(tabs)
        group.name, group.colour = about["name"], about["colour"] % 6
        self.profile.put_away.remove(about)
        self.tabs.show(tabs[0])
        self.tabs.emit("arranged")

    def forget_group(self, about):
        self.profile.put_away.remove(about)
        self.tabs.emit("arranged")

    def read_later(self, tabs=None):
        tabs = [tab for tab in tabs or [self.tabs.current] if address.host_of(tab.uri)]
        for tab in tabs:
            self.profile.keep_for_later(tab, self._later_changed)
        if tabs:
            self._say_kept()
            self._later_changed()

    def read_link_later(self, uri, title):
        """Without a copy: the page was not opened."""
        self.reading_list.put(uri, title)
        self._say_kept()
        self._later_changed()

    def _say_kept(self):
        self.toast("Kept for later. It stays when this private window closes." if self.private
                   else "Kept for later. Open the book at the edge to read it.")

    def _later_changed(self):
        if self.side.current == "later":
            self.side.panel.fill()

    def read_now(self, item):
        """The page itself, or the kept copy if there is no connection."""
        self.reading_list.mark(item, read=True)
        copy = self.profile.later_file(item["copy"]) if item["copy"] else None
        online = Gio.NetworkMonitor.get_default().get_network_available()
        self.open_page(copy.as_uri() if copy and copy.exists() and not online else item["url"])
        self._later_changed()

    def drop_later(self, item):
        self.profile.drop_later(item)

    @property
    def given_back(self):
        return self._app.meter.given_back

    def show_memory(self):
        self.side.show_memory(self._app.meter.total)

    def memory_text(self):
        """One line for the start page, once it was measured."""
        meter = self._app.meter
        if not meter.total:
            return ""
        used = f"Pipit uses {meter.total:,.0f} MB"
        return (f"{used}. Sleeping tabs gave back {meter.given_back:,.0f} MB"
                if meter.given_back >= 10 else used)

    # Downloads

    def _on_download(self, _downloads, item):
        """Show it in the window it was started in, or else in the front one."""
        window = item.view.get_root() if item.view else None
        if window is self or not isinstance(window, Window) and (
                self.private or self.profile.windows[0] is self):
            self._downloads.append(item)
            tab = next((t for t in self.tabs.all() if t.view and t.view is item.view), None)
            if tab:
                item.may_save = lambda: self.may_save(tab, item)
            item.connect("changed", self._on_download_changed)
            self._on_download_changed(item)
            self.toolbar.show_downloads()

    def _on_download_changed(self, item):
        active = bool(self.active_downloads())
        self.side.show_downloading(active)
        self.toolbar.show_downloading(active)
        if item.state != "active" and not getattr(item, "listed", False):
            item.listed = True
            if self.private:
                self._finished.insert(0, item.entry())
            else:
                self.profile.download_log.add(item.entry())
            if item.state == "done":
                self.toast(f"Downloaded {item.name}")
                if item.open_when_done:
                    from .ui.side_downloads import open_file
                    open_file(self, item.entry())
            elif item.error:
                self.toast(f"Not downloaded. {item.error}")
            if self.side.current == "downloads":
                self.side.panel.fill()
        elif item.path and self.side.current == "downloads" and not getattr(item, "seen", False):
            item.seen = True
            self.side.panel.fill()

    def active_downloads(self):
        return [item for item in self._downloads if item.state == "active"]

    def finished_downloads(self):
        return list(self._finished) if self.private else self.profile.download_log.all()

    def forget_downloads(self, entry=None):
        """One entry of the list, or all. The files stay."""
        if self.private:
            self._finished = [e for e in self._finished if entry and e is not entry]
        elif entry:
            self.profile.download_log.remove(entry)
        else:
            self.profile.download_log.clear()

    def download(self, uri):
        self.engine.downloads.start(uri)

    def open_downloads_folder(self):
        from .web.downloads import folder
        self.report(launch.open_folder(folder(self.settings)))

    # Layout

    def apply_layout(self):
        """After a change in Settings, or when only the page is to be seen."""
        settings, page_only = self.profile.settings, self._bare or bool(self.web_app)
        self._tab_bar.set_visible(not self.tabs_at_side and not page_only)
        self.side.set_visible(not page_only)
        self.side.rail.set_visible(settings["side_rail"])
        self.side.set_right(settings["side_right"])
        self._middle.reorder_child_after(
            self.side, self.page_bars if settings["side_right"] else None)
        if self.tabs_at_side and not self.side.current:
            self.side.open("tabs", False)
        elif not self.tabs_at_side and self.side.current == "tabs" and self._side_was_home:
            self.side.close()
        self._side_was_home = self.tabs_at_side
        self.toolbar.home.set_visible(settings["home_button"] and not self.web_app)
        self.toolbar.show_buttons([] if self.web_app else settings["toolbar_buttons"])
        self.toolbar.set_visible(not self.kiosk)
        self.show_bookmarks_bar()

    _side_was_home = False

    def show_bookmarks_bar(self):
        wanted = self._wants_bookmarks_bar()
        if wanted:
            self._bookmarks_bar.show_items(self.bookmarks.all())
        self._bookmarks_bar.set_visible(wanted)
        if self.side.current == "bookmarks":
            self.side.panel.fill()

    def _wants_bookmarks_bar(self):
        return (self.profile.settings["bookmarks_bar"] and bool(self.bookmarks.all())
                and not self._bare and not self.web_app)

    def bookmarks_changed(self):
        """After any change: bring all windows of this profile up to date."""
        self._app.bookmarks_changed(self.profile)
        for window in self.profile.windows:
            window.refresh()

    def show_profile(self):
        self.toolbar.profile.show_profile()

    def show_update(self):
        self._update_bar.show_state()

    # User actions

    def navigate(self, text):
        uri = address.resolve(text, self.settings.search_url)
        if uri:
            self.tabs.current.load(uri)
            self.focus_page()

    def _toggle_fullscreen(self):
        if self.kiosk:
            return
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()
            self.toast("Press F11 to leave full screen")

    def _set_reading(self, on):
        def failed():
            self.toast("There is no article to show on this page")
            self.refresh()

        self.tabs.current.set_reading(on, failed)

    def _go_home(self):
        page = self.settings["home_page"]
        if page:
            self.navigate(page)
        else:
            self.open_tab()

    def leave_page(self):
        tab = self.tabs.current
        if tab.can_go_back:
            tab.back()
        else:
            self.open_tab(after=tab)
            self.tabs.close(tab)

    def add_bookmark(self):
        """Add the page, or change its bookmark if it has one."""
        tab = self.tabs.current
        if not tab.uri:
            return
        known = self.bookmarks.find(tab.uri)
        item = known or self.bookmarks.add(tab.uri, tab.title)
        if not known:
            self.bookmarks_changed()
        BookmarkEditor(self, item, new=not known).show_at(self.toolbar.star)

    def _bookmark_all(self):
        """All tabs, into a folder named after today."""
        tabs = [tab for tab in self.tabs.all() if tab.uri]
        name = time.strftime("Tabs of %d %B")
        added, _moved = self.bookmarks.add_all(
            [{"url": tab.uri, "title": tab.title, "folder": [name]} for tab in tabs])
        self.bookmarks_changed()
        self.toast(f"{added} bookmarks added in the folder {name}")

    def _toggle_bookmarks_bar(self):
        settings = self.profile.settings
        settings["bookmarks_bar"] = not settings["bookmarks_bar"]
        self._app.setting_changed("bookmarks_bar")

    def _split(self):
        """Beside the tab used before this one, or beside a new one."""
        tabs, current = self.tabs, self.tabs.current
        if tabs.partner(current):
            tabs.unsplit(current)
            return
        others = sorted((t for t in tabs.all() if t is not current), key=lambda t: -t.last_viewed)
        tabs.split(current, others[0] if others else tabs.open(background=True, after=current))

    def _clear_everything(self):
        def clear():
            for window in {self, *self.profile.windows}:
                window.tabs.close_all()
                window.logins.forget()
            self.profile.vault.lock()
            self.clear_data(lambda ok: self.toast(
                "Everything was cleared" if ok else "Not everything was cleared, try again"))

        self.ask("Clear everything?", "This closes all tabs and deletes history, logins and "
                 "saved site data. Bookmarks, downloaded files and passwords are kept.",
                 "Clear", clear)

    def clear_data(self, done, **choices):
        """See Profile.clear_data. A private window clears its own logins too."""
        self.profile.clear_data(done, private_engine=self.private and self.engine, **choices)

    def show_safety_check(self):
        from .ui.safety_check import SafetyCheck
        SafetyCheck(self, self._app).present()

    def show_add_ons(self, code=""):
        """`code` is a script to look at and add."""
        from .ui.add_ons import AddOns
        AddOns(self, self._app, code).present()

    def show_backup(self, restore=False):
        from .ui.backup import Backup
        Backup(self, restore).present()

    def settings_replaced(self):
        """After a backup came back."""
        for key in ("theme", "vertical_tabs"):
            self._app.setting_changed(key)

    def show_details(self):
        from .ui.details import Details
        Details(self, self.profile.vault).present()

    def show_clear_data(self):
        from .ui.clear_data import ClearData
        ClearData(self).present()

    def _show_help(self):
        from .ui.help import Help
        Help(self).present()

    def _import_data(self):
        from .ui.import_data import ImportData
        ImportData(self, self.profile.vault).present()

    def show_settings(self, page=""):
        from .ui.preferences import Preferences
        Preferences(self, self.profile.settings, self._app, page).present()

    def _add_actions(self):
        tab, tools = lambda: self.tabs.current, self.tools
        simple = {
            "new-tab": self.open_tab,
            "close-tab": lambda: self.tabs.ask_close([tab()]),
            "close-window": self.close,
            "quit": self._app.ask_quit,
            "focus-address": self.toolbar.focus_address,
            "switch-focus": self._switch_focus,
            "profiles": lambda: not self.private and self.toolbar.profile.popup(),
            "next-tab": lambda: self.tabs.step(1),
            "previous-tab": lambda: self.tabs.step(-1),
            "move-tab-right": lambda: self.tabs.shift(1),
            "move-tab-left": lambda: self.tabs.shift(-1),
            "duplicate-tab": lambda: self.tabs.open(asleep=tab().snapshot(), after=tab()),
            "split": self._split,
            "mute-tab": lambda: tab().set_muted(not tab().muted),
            "reload": lambda: tab().reload(),
            "reload-fresh": lambda: tab().reload(fresh=True),
            "stop": lambda: tab().stop(),
            "back": lambda: tab().back(),
            "forward": lambda: tab().forward(),
            "home": self._go_home,
            "bookmark": self.add_bookmark,
            "bookmark-all": self._bookmark_all,
            "bookmarks-bar": self._toggle_bookmarks_bar,
            "show-bookmarks": lambda: self.side.toggle("bookmarks"),
            "show-history": lambda: self.side.toggle("history"),
            "show-downloads": lambda: self.side.toggle("downloads"),
            "show-later": lambda: self.side.toggle("later"),
            "show-memory": lambda: self.side.toggle("memory"),
            "tabs-panel": lambda: self.side.toggle("tabs"),
            "read-later": self.read_later,
            "open-elsewhere": tools.open_elsewhere,
            "settings": self.show_settings,
            "reopen-tab": self.reopen,
            "new-private": self.open_private,
            "new-window": lambda: self._app.open_window(self.profile),
            "translate": tools.translate,
            "zoom-in": lambda: tab().set_zoom(tab().zoom * ZOOM_STEP),
            "zoom-out": lambda: tab().set_zoom(tab().zoom / ZOOM_STEP),
            "zoom-reset": lambda: tab().set_zoom(self.default_zoom),
            "fullscreen": self._toggle_fullscreen,
            "inspect": tools.inspect,
            "source": tools.show_source,
            "find": self.find_bar.open,
            "find-next": self.find_bar.step,
            "find-previous": lambda: self.find_bar.step(False),
            "print": tools.print_page,
            "save-pdf": tools.save_pdf,
            "save-page": tools.save_page,
            "open-file": tools.open_file,
            "screenshot": tools.screenshot,
            "share": tools.share,
            "read-aloud": tools.read_aloud,
            "mini-player": tools.mini_player,
            "install-app": tools.install_app,
            "clear-all": self._clear_everything,
            "clear-data": self.show_clear_data,
            "help": self._show_help,
            "fill-password": self.logins.open,
            "show-passwords": self.logins.show_all,
            "show-details": self.show_details,
            "safety-check": self.show_safety_check,
            "import-data": self._import_data,
            **{f"tab-{n}": lambda n=n: self.tabs.select(n) for n in range(1, 10)},
        }
        self._actions = {}
        for name, callback in simple.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, run=callback: tab() and run())
            self._actions[name] = action
        toggles = {
            "images": lambda on: tab().set_choice("images", on),
            "javascript": lambda on: tab().set_choice("javascript", on),
            "blocking": lambda on: tab().set_choice("blocking", on),
            "remember-site": lambda on: tab().remember_site(on),
            "stay-signed-in": self._stay_signed_in,
            "keep-awake": lambda on: setattr(tab(), "keep_awake", on),
            "reading": self._set_reading,
            "caret": tools.set_caret,
        }
        for name, callback in toggles.items():
            action = Gio.SimpleAction.new_stateful(name, None, GLib.Variant("b", False))
            action.connect("activate", self._on_toggle, callback)
            self._actions[name] = action
        for action in self._actions.values():
            self.add_action(action)

        action = Gio.SimpleAction.new("open-bookmark", GLib.VariantType.new("s"))
        action.connect("activate", lambda _a, url: self.navigate(url.get_string()))
        self.add_action(action)

        # Capture phase: these run before the web page sees the key.
        self._add_shortcuts(Gtk.PropagationPhase.CAPTURE, {**SHORTCUTS, **NUMBERS})
        self._add_shortcuts(Gtk.PropagationPhase.BUBBLE, PAGE_FIRST)

    def _add_shortcuts(self, phase, shortcuts):
        keys = Gtk.ShortcutController(propagation_phase=phase)
        for name, triggers in shortcuts.items():
            for trigger in triggers:
                keys.add_shortcut(Gtk.Shortcut.new(
                    Gtk.ShortcutTrigger.parse_string(trigger),
                    Gtk.NamedAction.new("win." + name)))
        self.add_controller(keys)

    def _on_toggle(self, action, _parameter, callback):
        if self.tabs.current:
            on = not action.get_state().get_boolean()
            action.set_state(GLib.Variant("b", on))
            callback(on)

    def _trust_password_site(self):
        host = address.host_of(self.tabs.current.uri)
        self.settings.trust_password_site(hardening.base_domain(host))
        self.refresh()

    def _stay_signed_in(self, on):
        host = address.host_of(self.tabs.current.uri)
        self.settings.stay_signed_in_on(hardening.base_domain(host), on)
        self.engine.cookies_wanted_changed()

    def signed_in(self, host):
        """The user has just signed in on a page of `host`, as far as can be told."""
        self._stay_bar.ask(hardening.base_domain(host))

    # Keeping the window in step with the current tab

    def refresh(self):
        self._on_current_changed(None, False)

    def _on_current_changed(self, _tabs, switched):
        tab = self.tabs.current
        if not tab or not self._actions:  # Without actions the window has been closed.
            return
        if switched:
            self.find_bar.close()
            self.show_link("")
            self.toolbar.key.popdown()  # Its passwords are for the page before.
        name = ("Pipit (Private)" if self.private and not self.profile.guest else
                f"Pipit ({self.profile.name})" if self.profile.id else "Pipit")
        title = self.own_name or tab.uri and tab.title
        self.set_title(tab.title if self.web_app else f"{title} - {name}" if title else name)
        host = address.host_of(tab.uri)
        domain = hardening.base_domain(host) if host else ""
        copy = self.profile.kept_copy(tab.uri)
        self.toolbar.show_tab(tab, tab.uri in self.bookmarks, switched, domain,
                              copy["url"] if copy else "")
        insecure = address.is_insecure(tab.uri)
        warn = tab.password_notice and (
            insecure or not self.settings.knows_password_site(domain))
        self.logins.update(tab)
        self._stay_bar.update()
        self._notice.show_for(domain if warn else "", insecure)
        self.notice.show_message(self._message(tab, host, copy))
        self._show_reading_bar(tab.reading)
        if switched:
            self.toolbar.sound.update()
        self._actions["back"].set_enabled(tab.can_go_back)
        self._actions["forward"].set_enabled(tab.can_go_forward)
        has_page, is_web = bool(tab.uri), bool(host)
        for name in ("reload", "reload-fresh", "bookmark", "images", "javascript", "keep-awake",
                     "find", "print", "save-pdf", "save-page", "inspect", "screenshot",
                     "duplicate-tab", "read-aloud", "mini-player"):
            self._actions[name].set_enabled(has_page)
        for name in ("blocking", "remember-site", "open-elsewhere", "translate",
                     "source", "share", "read-later", "install-app"):
            self._actions[name].set_enabled(is_web)
        self._actions["reading"].set_enabled(is_web or bool(copy))
        everywhere = self.settings["stay_signed_in"]
        self._actions["stay-signed-in"].set_enabled(
            is_web and not self.private and not everywhere)
        self._actions["fill-password"].set_enabled(bool(tab.login_origin))
        if self.profile.guest:
            for name in NOT_FOR_GUESTS:
                self._actions[name].set_enabled(False)
        for name, state in (("images", tab.choice("images")),
                            ("javascript", tab.choice("javascript")),
                            ("blocking", tab.choice("blocking")),
                            ("remember-site", tab.site_remembered),
                            ("stay-signed-in", not self.private and (
                                everywhere or domain in self.settings.signed_in_sites)),
                            ("keep-awake", tab.keep_awake), ("reading", tab.reading)):
            self._actions[name].set_state(GLib.Variant("b", state))
        if switched and tab.state == LIVE and not self.toolbar.typing:
            tab.view.grab_focus()

    def _show_reading_bar(self, wanted):
        if wanted == bool(self._reading_bar):
            return
        if wanted:
            from .ui.reading_bar import ReadingBar
            self._reading_bar = ReadingBar(self)
            self.page_bars.insert_child_after(self._reading_bar, self._stay_bar)
        else:
            self.page_bars.remove(self._reading_bar)
            discard(self._reading_bar)
            self._reading_bar = None

    def _message(self, tab, host, copy):
        """What the bar above the page should say about it, or None. `copy` is the page to read
        later whose copy this is."""
        def leave_out(what):
            tab.dismissed.add(what)
            self.refresh()

        if tab.question:
            return tab.question
        if tab.stuck and "stuck" not in tab.dismissed:
            return "This page does not answer.", (
                ("Wait", lambda: leave_out("stuck")), ("End this page", tab.end_process))
        if copy and "copy" not in tab.dismissed:
            day = time.strftime("%d %B", time.localtime(copy["time"])).lstrip("0")
            return f"This is the copy from {day}. The page itself may have changed.", (
                ("Fine", lambda: leave_out("copy")),
                ("Open the page itself", lambda: tab.load(copy["url"])))
        if tab.limit and host not in self._app.limits_known:
            def known():
                self._app.limits_known.add(host)
                self.refresh()

            return (f"{tab.limit}. Ubuntu's web engine cannot do this yet.",
                    (("I know", known), ("Open in another browser", self.tools.open_elsewhere)))
        if tab.is_add_on and "add-on" not in tab.dismissed and not self.profile.guest:
            return "This is an add-on: a script or a style that changes web pages.", (
                ("Not now", lambda: leave_out("add-on")),
                ("Look at it and add…", lambda: tab.text(self.show_add_ons)))
        if tab.popups_blocked and "popups" not in tab.dismissed:
            def allow():
                self.settings.choose_for_site(host, popups=True)
                leave_out("popups")
                tab.reload()

            return "This page tried to open another window. Pipit stopped it.", (
                ("Always allow on this site", allow), ("Fine", lambda: leave_out("popups")))
        return self._app.window_message(self)

    # Messages and closing

    def ask(self, message, detail, confirm, action, cancel=None, parent=None):
        dialog = Gtk.AlertDialog(message=message, detail=detail, modal=True,
                                 buttons=["Cancel", confirm], cancel_button=0, default_button=0)

        def answered(_dialog, result):
            try:
                accepted = dialog.choose_finish(result) == 1
            except GLib.Error:
                accepted = False
            if accepted:
                action()
            elif cancel:
                cancel()

        dialog.choose(parent or self, None, answered)

    def report(self, error):
        if error:
            Gtk.AlertDialog(message="That did not work", detail=error).show(self)

    def _on_close_request(self, _window):
        if self.active_downloads() and not self._may_close:
            self.ask("Stop downloads and quit?", "Unfinished downloads will be lost.", "Quit",
                      self.force_close, self._keep_open)
            return True
        self._suspender.stop()
        self.logins.forget()
        self.side.close_for_good()
        self._app.window_closing(self)
        for item in self.active_downloads():
            item.cancel()
        self.history.flush()
        self.set_focus(None)  # GTK would keep the page alive that was clicked last.
        for tab in self.tabs.all():
            tab.close()
        if self._engine:
            self._engine.downloads.disconnect(self._added)
            self._engine = None  # The profile ends it after the last window.
        return False

    def force_close(self):
        self._may_close = True
        self.close()

    def _keep_open(self):
        if self._engine and not self.tabs.current:
            self.open_tab()
