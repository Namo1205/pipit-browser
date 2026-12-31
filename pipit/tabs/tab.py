"""One tab: empty (start page), live (has a web view) or suspended."""

import time
import weakref

from gi.repository import Gdk, GLib, GObject, Gtk

from ..core import address, dangerous, limits, logins
from ..ui.discard import discard
from ..ui.error_page import ErrorPage
from ..ui.start_page import StartPage
from ..web import hardening, reader

EMPTY, LIVE, SUSPENDED = "empty", "live", "suspended"
SOURCE = "view-source:"
WEB_SCHEMES = ("http", "https", "file", "about", "blob", "data")  # Others open in programs.


class Tab(GObject.Object):
    """`browser` provides settings, engine, history, bookmarks and callbacks."""

    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "close-requested": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.widget = Gtk.Box()
        self.view = None
        self.state = EMPTY
        self.uri = ""
        self.title = "New Tab"
        self.last_viewed = time.monotonic()
        self.edited = False
        self.keep_awake = False
        self.overrides = {}      # Choices made in this tab: images, javascript, blocking
        self._session = None     # WebKit session state while suspended
        self._history_flags = (False, False)
        self._crashed = False
        self._title_before = "", ""   # Address and title from before a sleep, while it loads
        self.password_notice = False  # A password field is in use here
        self.login_field = False      # So is a field for a user name or password
        self.detail_field = ""        # So is one for an "address" or a "card"
        self.language = ""       # That the page says it is in
        self._origins = ("", "")      # Sites of this page and the one before
        self._sent_by = frozenset()   # Sites that sent the user elsewhere to sign in
        self._opened_by = ""          # The site that opened this pop-up
        self._kept_for_tab = ""       # By the page, while it sleeps: see web/tab_storage.py
        self._giving_back = None      # The script that returns it
        self._upgraded = ""      # http:// address being tried as https://
        self.family = weakref.WeakSet([self])  # Tabs that may share a web process
        self.icon = None         # The site's icon
        self.pinned = False
        self.group = None        # See core/tab_order.py
        self.opener = None       # Weak reference to the tab it was opened from
        self.reading = False     # Showing the reading view
        self._reading_next = False
        self.zoom = browser.default_zoom
        self.muted = False
        self.stuck = False       # The page does not answer
        self.popups_blocked = 0  # On this page
        self.allowed = {}        # What the user allowed until the tab leaves this site
        self.waiting = []        # Questions after this one
        self.by_click = False    # Did a click start what is loading?
        self.keeps_opener = False  # The link just clicked says rel=opener
        self.unasked = 0         # Files this page saved without a click
        self.question = None     # Something the page asks for: see Window.ask_permission
        self.dismissed = set()   # Messages about this page that were closed
        self.mini = None         # The small window with this tab's video: ui/mini_player.py
        self.host = ""           # Of the page that is here
        self._place = ""         # The same with its port: see address.place_of
        self._arrived = ""       # The address of the page that is here
        self._kept = None        # The address to show until the next page is here
        self._wants_source = False
        self._filter = None      # Content filter the current view uses
        self._stops_video_ads = False  # Whether the current view has that script
        self._show(StartPage(browser, self.load))

    # Navigation

    def load(self, uri, keep=None):
        """Open an address the user asked for, which is shown at once.

        If a page asked for it, `keep` is the address to show until the new page is here.
        Otherwise the old page could be seen under the name of another site.
        """
        if not uri:
            return
        self._wants_source = uri.startswith(SOURCE)
        uri = uri.removeprefix(SOURCE)
        self._upgraded = ""
        if self._must_encrypt(uri):
            self._upgraded, uri = uri, address.encrypted(uri)
        if self._is_dangerous(uri):
            self._show_danger(uri)
            return
        self._kept = keep
        if keep is None:
            self.uri, self.by_click = uri, True
        if self.state == SUSPENDED:
            self._session = None
        if not self.view:
            self._attach(self._new_view())
        self._crashed = False
        self._show_loading()
        self.apply_choices(uri)
        view = self.view

        def start():
            if view is self.view:
                view.load_uri(uri)

        self.browser.engine.when_ready(start)
        self.emit("changed")

    def _must_encrypt(self, uri):
        return (address.needs_encryption(uri)
                and address.host_of(uri) not in self.browser.engine.http_allowed)

    def _offer_insecure(self, uri):
        def proceed():
            self.browser.engine.http_allowed.add(address.host_of(uri))
            self.load(uri)

        self._upgraded = ""
        self._show_error(
            "This site is not encrypted",
            f"{address.host_of(uri)} has no secure version that works. Anyone on the network "
            "could read what you send, including passwords.", uri,
            ("Continue without encryption", proceed))

    def adopt(self, view, opener):
        """Use a view that WebKit asked for, such as a pop-up."""
        self.family = opener.family
        self.family.add(self)
        self._opened_by = opener.site
        self._attach(view)
        self._kept = ""  # The page that opened it can write into it until its own page is here.
        self._show(view)
        self._follow_sign_in(view.get_uri() or "", False)

    def back(self):
        self.wake()
        if self.view and self.view.can_go_back():
            self.view.go_back()

    def forward(self):
        self.wake()
        if self.view and self.view.can_go_forward():
            self.view.go_forward()

    def reload(self, fresh=False):
        """`fresh` leaves out everything that was stored of the page."""
        if self.state == SUSPENDED:
            self.wake()
        elif self.view:
            if self._showing_error() or self.uri.startswith(SOURCE):
                self.load(self.uri)
            elif fresh:
                self.view.reload_bypass_cache()
            else:
                self.view.reload()

    def nearby(self, back=True):
        """Pages before or after this one, the nearest first: [(title, uri, item)]."""
        if not self.view:
            return []
        pages = self.view.get_back_forward_list()
        found = pages.get_back_list_with_limit(12) if back else \
            pages.get_forward_list_with_limit(12)
        return [(item.get_title() or item.get_uri(), item.get_uri(), item) for item in found]

    def go_to(self, item):
        if self.view:
            self.view.go_to_back_forward_list_item(item)

    def stop(self):
        if self.view:
            self.view.stop_loading()

    @property
    def loading(self):
        return bool(self.view and self.view.is_loading())

    @property
    def progress(self):
        return self.view.get_estimated_load_progress() if self.loading else 0.0

    @property
    def can_go_back(self):
        return self.view.can_go_back() if self.view else self._history_flags[0]

    @property
    def can_go_forward(self):
        return self.view.can_go_forward() if self.view else self._history_flags[1]

    # Suspension

    @property
    def is_pdf(self):
        main = self.view and self.view.get_main_resource()
        response = main and main.get_response()
        return bool(response) and response.get_mime_type() == "application/pdf"

    def can_suspend(self):
        view = self.view
        if (self.state != LIVE or self.edited or self.keep_awake or self.mini
                or self._showing_error()):
            return False
        choices = self.browser.settings.site(address.place_of(self.uri))
        # A page that may always show notifications can only do so while it is awake.
        if choices.get("sleep", not choices.get("notifications")) is False:
            return False
        if view.is_loading() or view.is_playing_audio():
            return False
        if any(int(state) for state in (view.get_camera_capture_state(),
                                        view.get_microphone_capture_state(),
                                        view.get_display_capture_state())):
            return False
        return not any(item.view is view for item in self.browser.active_downloads())

    def suspend(self):
        """Give the page's memory back, keeping its address and history."""
        self.browser.going_to_sleep()
        self._history_flags = (self.view.can_go_back(), self.view.can_go_forward())
        self._session = self.view.get_session_state()
        self._drop_view(keep=True)
        self.state = SUSPENDED
        self.emit("changed")

    def wake(self):
        if self.state != SUSPENDED:
            return
        session, self._session = self._session, None
        self._title_before = self.uri, self.title
        self._attach(self._new_view())
        self._show(self.view)
        self.apply_choices(self.uri)
        if self._kept_for_tab:
            from ..web import tab_storage
            self._giving_back = tab_storage.give_back(self.view, self._kept_for_tab)
            self._kept_for_tab = ""
        item = None
        if session:
            self.view.restore_session_state(session)
            item = self.view.get_back_forward_list().get_current_item()
        if item:
            self.view.go_to_back_forward_list_item(item)
        else:
            self.load(self.uri)
        self.emit("changed")

    def sleep_at(self, uri, title, session=None):
        """Start out suspended: the page loads when the tab is first viewed."""
        self.uri, self.title, self._session = uri, title, session
        self.state = SUSPENDED
        self._show(None)
        self.emit("changed")

    def snapshot(self):
        """What is needed to open this tab again: (uri, title, session)."""
        return self.uri, self.title, self.view.get_session_state() if self.view else self._session

    def picture(self, done):
        """`done(paintable)` with what the page looks like now, also in the background."""
        from gi.repository import WebKit

        def taken(view, result):
            try:
                done(view.get_snapshot_finish(result))
            except GLib.Error:
                pass  # The page has just gone.

        if self.view:
            self.view.get_snapshot(WebKit.SnapshotRegion.VISIBLE, WebKit.SnapshotOptions.NONE,
                                   None, taken)

    def try_zoom(self, zoom):
        """Until the page changes. See set_zoom."""
        self.zoom = min(max(zoom, 0.3), 4.0)
        if self.view:
            self.view.set_zoom_level(self.zoom)
        self.emit("changed")

    def set_zoom(self, zoom):
        """For this site, in all tabs and on later visits."""
        self.try_zoom(zoom)
        usual = abs(self.zoom - self.browser.default_zoom) < 0.01
        self.browser.settings.choose_for_site(
            address.host_of(self.uri), zoom=None if usual else round(self.zoom * 100))

    def _site_changed(self, place):
        """The page of another site is here: its own zoom and sound."""
        self.host, self._place = address.host_in(place), place
        self.allowed, self.unasked = {}, 0
        choices = self.browser.settings.site(place)
        self.zoom = choices["zoom"] / 100 if "zoom" in choices else self.browser.default_zoom
        self.view.set_zoom_level(self.zoom)
        self.set_muted(choices.get("sound") is False)

    def site_choices_changed(self):
        """After a change in the panel beside the address."""
        if self.view:
            self.set_muted(self.browser.settings.site(self.host).get("sound") is False)

    def set_muted(self, muted):
        self.muted = muted
        if self.view:
            self.view.set_is_muted(muted)
        self.emit("changed")

    def set_reading(self, on, failed):
        """Switch the reading view. `failed()` runs if there is no article."""
        view, uri = self.view, self.uri
        if not view or on == self.reading:
            return
        if not on:
            self.load(uri)
            return

        def done(_view, result):
            try:
                text = view.evaluate_javascript_finish(result).to_string()
            except GLib.Error:
                text = ""
            page = reader.build(text, self.browser.settings, self.browser.dark)
            if view is not self.view or uri != self.uri:
                return
            if page:
                self._reading_next = True
                view.load_alternate_html(page, uri, None)
            else:
                failed()

        view.evaluate_javascript(reader.SCRIPT, -1, reader.WORLD, None, None, done)

    def restyle_reading(self):
        """After a change in the bar above the reading view."""
        if self.reading and self.view:
            self.view.evaluate_javascript(reader.restyle(
                self.browser.settings, self.browser.dark), -1, reader.WORLD, None, None, None)

    @property
    def login_origin(self):
        """The site logins may be filled in on, or nothing."""
        usable = self.state == LIVE and not self._showing_error() and not self.reading
        return logins.origin_of(self._arrived) if usable else ""

    def fill_login(self, key, password, done, fresh=False):
        """See web/login_forms.py. The user chose this login for this page."""
        from ..web import login_forms
        view = self.view

        def filled(outcome):
            if view is self.view and not outcome.startswith(("none", "moved")):
                self.edited = True  # Do not suspend it with the form filled in.
            done(outcome)

        login_forms.fill(view, key, password, filled, fresh)

    def fill_details(self, values, done):
        """See web/detail_forms.py. The user chose this address or card for this page."""
        from ..web import detail_forms
        view, origin = self.view, self.login_origin

        def filled(count):
            if view is self.view and count > 0:
                self.edited = True
            done(count)

        if origin:
            detail_forms.fill(view, origin, values, filled)

    @property
    def playing(self):
        return bool(self.view and self.view.is_playing_audio())

    def close(self):
        self._drop_view()
        self._session = None
        self.state = EMPTY

    # Per-site choices

    def choice(self, name, uri=None):
        """Is images, javascript or blocking on for the current page, or the one at `uri`?"""
        if name in self.overrides:
            return self.overrides[name]
        site = self.browser.settings.site(address.host_of(self.uri if uri is None else uri))
        default = self.browser.settings["block_ads"] if name == "blocking" else True
        return site.get(name, default)

    def set_choice(self, name, value):
        """Images and JavaScript belong to the tab; blocking to the site."""
        host = address.host_of(self.uri)
        if name != "blocking":
            self.overrides[name] = value
        if name == "blocking" or self.site_remembered:
            self.browser.settings.choose_for_site(host, **{name: value})
        self.apply_choices(self.uri)
        if self.state == LIVE:
            self.reload()
        self.emit("changed")

    @property
    def site_remembered(self):
        site = self.browser.settings.site(address.host_of(self.uri))
        return "images" in site or "javascript" in site

    def remember_site(self, remember):
        self.browser.settings.choose_for_site(address.host_of(self.uri), **{
            name: self.choice(name) if remember else None for name in ("images", "javascript")})
        self.emit("changed")

    def apply_choices(self, uri):
        """Set up the view for the page at `uri`, before that page arrives."""
        if not self.view:
            return
        settings = self.view.get_settings()
        for name, get, put in (
                ("images", settings.get_auto_load_images, settings.set_auto_load_images),
                ("javascript", settings.get_enable_javascript, settings.set_enable_javascript)):
            if get() != self.choice(name, uri):
                put(self.choice(name, uri))
        blocking, content = self.choice("blocking", uri), self.view.get_user_content_manager()
        if blocking != self._stops_video_ads:
            from ..web import video_ads
            video_ads.follow(content, blocking)
            self._stops_video_ads = blocking
        wanted = self.browser.engine.blocker.filter if blocking else None
        if wanted is not self._filter:
            content.remove_all_filters()
            if wanted:
                content.add_filter(wanted)
            self._filter = wanted

    # View handling

    def _new_view(self, related=None):
        from ..web import view_factory
        return view_factory.create(self.browser.engine, related)

    def scripts_changed(self):
        """An open page uses them from its next load."""
        if self.view:
            from ..web import view_factory
            view_factory.dress(self.browser.engine, self.view.get_user_content_manager())
            self._stops_video_ads = False
            self.apply_choices(self.uri)

    def _attach(self, view):
        from ..web import hanging
        self.view = view
        self.state = LIVE
        self._filter, self._stops_video_ads = None, False
        view.set_zoom_level(self.zoom)
        view.set_is_muted(self.muted)
        view.connect("load-changed", self._on_load_changed)
        view.connect("load-failed", self._on_load_failed)
        view.connect("load-failed-with-tls-errors", self._on_tls_error)
        view.connect("web-process-terminated", self._on_crash)
        view.connect("decide-policy", self._on_policy)
        view.connect("create", self._on_create)
        view.connect("close", self._on_close)
        view.connect("mouse-target-changed", self._on_hover)
        view.connect("permission-request", self._on_permission)
        view.connect("query-permission-state", self._on_query)
        view.connect("context-menu", self._on_context_menu)
        view.connect("show-notification", self._on_notification)
        view.connect("enter-fullscreen",
                     lambda *_: self.browser.set_page_fullscreen(True, self.host))
        view.connect("leave-fullscreen", lambda *_: self.browser.set_page_fullscreen(False))
        for name in ("title", "uri", "estimated-load-progress", "is-loading",
                     "is-playing-audio", "favicon", "is-web-process-responsive"):
            view.connect(f"notify::{name}", self._on_notify)
        hanging.watch(view, self._on_stuck)
        view.get_user_content_manager().connect(
            "script-message-received::pipitEdited", self._on_edited)
        view.get_user_content_manager().connect(
            "script-message-received::pipitPassword", self._on_password)
        view.get_user_content_manager().connect(
            "script-message-received::pipitLogin", self._on_login)
        view.get_user_content_manager().connect(
            "script-message-received::pipitLanguage", self._on_language)

    def lend_view(self, instead):
        """The view goes to another window; show something else here."""
        self._show(instead)

    def show_view(self):
        if self.view:
            self._show(self.view)

    def _drop_view(self, keep=False):
        """With `keep`, ask the page first what it stored for this tab."""
        view, self.view = self.view, None
        self._kept_for_tab, self._giving_back = "", None
        self._arrived, self._kept = "", None
        if self.mini:
            self.mini.close()
        self.edited = self.password_notice = self.login_field = self.reading = False
        self.stuck, self.detail_field = False, ""
        if view:
            played = view.is_playing_audio()
            view.stop_loading()
            if keep:
                from ..web import tab_storage
                tab_storage.read(view, lambda text: self._end_process(view, text))
            else:
                self._end_process(view)
            if played:
                self.browser.sound_changed()
        self._show(None)

    def _end_process(self, view, kept=""):
        if self.state == SUSPENDED and not self.view:
            self._kept_for_tab = kept
        # WebKit would keep the process for a later visit to the same site.
        if not any(tab.view for tab in self.family if tab is not self):
            view.terminate_web_process()

    def _show(self, widget):
        """Show one widget: the start page, the web view or an error."""
        if self.mini:
            self.mini.close()  # It gives the web view back first.
        child = self.widget.get_first_child()
        if child is widget:
            return
        root = self.widget.get_root()
        focus = root.get_focus() if root else None
        had_focus = focus is not None and focus.is_ancestor(self.widget)
        if child:
            self.widget.remove(child)
            if child.__gtype__.name != "WebKitWebView":
                discard(child)
        if widget:
            self.widget.append(widget)
            if had_focus:  # Without it the window would not notice any key.
                getattr(widget, "button", widget).grab_focus()

    def _show_loading(self):
        """The page before stays until the next one is here. If an error is shown instead of
        it, that stays: the page behind it must not come back under another address."""
        if not self._showing_error():
            self._show(self.view)

    def _address(self):
        """What to show as the address of the view.

        WebKit names the page to come as soon as Pipit itself loads it. If a page wanted that,
        its own address stays until then: see `load`.
        """
        uri = self.view.get_uri() or self.uri
        if self._kept is None or uri == "about:blank" or address.same_site(uri, self._arrived):
            return uri
        return self._kept

    def _showing_error(self):
        return isinstance(self.widget.get_first_child(), ErrorPage)

    def _show_error(self, heading, detail, uri, extra=None, retry=None, page=None):
        """`extra` and `retry` are (text, action); by default the page can be tried again.
        `page` is shown instead of the text."""
        self.uri = uri
        self.title = address.name_of(uri)
        self.password_notice = self.login_field = False
        self._show(page or ErrorPage(heading, detail, retry or ("Try again", self.reload), extra))
        self.emit("changed")

    def text(self, done):
        """`done(text)` with what the server sent for this page."""
        view, resource = self.view, self.view.get_main_resource() if self.view else None

        def got(_resource, result):
            try:
                found = bytes(resource.get_data_finish(result)).decode("utf-8", "replace")
            except GLib.Error as error:
                found = error.message
            if view is self.view:
                done(found)

        if resource:
            resource.get_data(None, got)

    def _show_source(self, view):
        """Replace the page by the text it was made from."""
        uri = view.get_uri()
        self.text(lambda text: view.load_alternate_html(
            reader.source_page(text, uri, self.browser.dark), SOURCE + uri, None))

    @property
    def is_add_on(self):
        """The page is the text of a script or style for web pages."""
        return (self.state == LIVE and not self._showing_error() and self._arrived == self.uri
                and self.uri.partition("?")[0].endswith((".user.js", ".user.css"))
                and not self.uri.startswith(SOURCE))

    # Signals from WebKit. A view that was dropped may still send some.

    def _on_notify(self, view, prop):
        if view is not self.view:
            return
        if prop.name == "uri" and address.same_site(view.get_uri() or "", self._arrived):
            self._arrived = view.get_uri()  # Changed by the page itself, or a part of it
        if prop.name == "favicon":
            self.icon = view.get_favicon()
            if self.icon and not self._showing_error():
                self.browser.keep_icon(self._arrived, self.icon)
        if prop.name == "is-web-process-responsive":
            self._on_stuck(view, not view.get_is_web_process_responsive())
        if prop.name == "is-playing-audio":
            self.browser.sound_changed()
        if prop.name == "title" and view.get_title():
            self.browser.history.set_title(self._arrived, view.get_title())
        if not self._showing_error():
            self.uri = self._address()
            self._find_title(view)
        self.emit("changed")

    def _find_title(self, view):
        before = self._title_before[1] if self._title_before[0] == self.uri else ""
        self.title = view.get_title() or before or address.name_of(self.uri) or "New Tab"

    def _on_load_changed(self, view, event):
        from gi.repository import WebKit
        if view is not self.view:
            return
        if event in (WebKit.LoadEvent.STARTED, WebKit.LoadEvent.REDIRECTED) \
                and self._is_dangerous(view.get_uri()):
            view.stop_loading()
            self._show_danger(view.get_uri())
            return
        if event != WebKit.LoadEvent.FINISHED:
            if event == WebKit.LoadEvent.STARTED:
                self._crashed = False
                self._show_loading()
            if event == WebKit.LoadEvent.COMMITTED:
                self._arrived, self._kept = view.get_uri() or "", None
                self._show(view)
            if not self._showing_error():
                self.uri = self._address()
            self.apply_choices(view.get_uri() or self.uri)
            self._follow_sign_in(view.get_uri() or "", event == WebKit.LoadEvent.COMMITTED)
            if event == WebKit.LoadEvent.COMMITTED:
                self.reading, self._reading_next = self._reading_next, False
                self.popups_blocked, self.question = 0, None
                self.waiting.clear()
                self.by_click = False
                self.dismissed.clear()
                place = address.place_of(self._arrived)
                if place != self._place:
                    self._site_changed(place)
                left = address.host_of(self._origins[0])
                if (self.edited and self.login_field and logins.is_sign_in_host(left)
                        and address.host_of(view.get_uri() or "") != left):
                    self.browser.signed_in(left)  # Perhaps without a password.
                self.edited = self.password_notice = self.login_field = False
                self.detail_field = self.language = ""
                self._origins = (logins.origin_of(view.get_uri() or ""), self._origins[0])
                self._upgraded = ""
                self.browser.history.add(view.get_uri() or "", view.get_title())
        else:
            if self._giving_back and not self._showing_error():
                from ..web import tab_storage
                tab_storage.stop(view, self._giving_back)
                self._giving_back = None
            self._title_before = "", ""
            if not self._showing_error():
                self._find_title(view)
            self.browser.page_loaded()
            if self._wants_source:
                self._wants_source = False
                self._show_source(view)
        self.emit("changed")

    @property
    def site(self):
        """The site of the page shown, such as example.org for www.example.org."""
        return hardening.base_domain(self.host) if self.host else ""

    def _follow_sign_in(self, uri, arrived):
        """Notice signing in to one site through another, such as Google. No password is
        typed on the first one then. Without `arrived` the page is only on its way."""
        host = address.host_of(uri)
        site = hardening.base_domain(host) if host else ""
        if logins.asks_another_site(uri):  # Perhaps one after the other
            self._sent_by |= {self.site, self._opened_by} - {"", site}
        elif arrived and site in self._sent_by:
            self._sent_by = frozenset()
            self.browser.signed_in(site)

    def _on_load_failed(self, view, _event, uri, error):
        from gi.repository import WebKit
        if view is not self.view:
            return True
        # Cancelled by the user, or turned into a download.
        if (error.matches(WebKit.network_error_quark(), WebKit.NetworkError.CANCELLED)
                or error.matches(WebKit.policy_error_quark(),
                                 WebKit.PolicyError.FRAME_LOAD_INTERRUPTED_BY_POLICY_CHANGE)):
            if self._arrived and not self._showing_error():
                self.uri = self._address()  # The page before is still here.
                self.emit("changed")
            return False
        from ..ui import offline_page
        host = address.host_of(uri)
        if host and not address.is_at_home(host) and not offline_page.is_online():
            self._show_error("", "", self._upgraded or uri,
                             page=offline_page.OfflinePage(self.reload))
        elif self._upgraded:
            self._offer_insecure(self._upgraded)
        else:
            self._show_error("This page could not be opened", error.message, uri)
        return True

    def _on_tls_error(self, view, uri, certificate, _errors):
        host = address.host_of(uri)
        if view is self.view and self._upgraded:
            self._offer_insecure(self._upgraded)
        elif view is self.view:
            def trust():
                self.browser.engine.session.allow_tls_certificate_for_host(certificate, host)
                self.load(uri)

            own = address.is_at_home(host)  # Routers and printers sign their own certificates.
            self._show_error(
                "This connection is not safe",
                f"{host} is in your own network and vouches for itself. If this is your router, "
                "printer or another device of yours, that is normal." if own else
                f"The certificate for {host} is not valid. Someone could be "
                "pretending to be this site, so the page was not opened.", uri,
                ("It is my device, continue", trust) if own else None)
        return True

    def _show_danger(self, uri):
        def proceed():
            self.browser.engine.danger_accepted.add(address.host_of(uri))
            self.load(uri)

        self._show_error(
            "This site is on a list of dangerous sites",
            f"{address.host_of(uri)} was reported for stealing passwords, fraud or harmful "
            "programs. Pipit checked this on your computer and told nobody.", uri,
            ("Open it anyway", proceed), retry=("Go back", self.browser.leave_page))

    def _on_stuck(self, view, stuck):
        """The page does not answer, or does again."""
        if view is self.view and stuck != self.stuck:
            self.stuck = stuck
            self.dismissed.discard("stuck")
            self.emit("changed")

    def end_process(self):
        """For a page that does not answer."""
        if self.view:
            self.view.terminate_web_process()

    def _on_crash(self, view, reason):
        from gi.repository import WebKit
        if view is self.view and not self._crashed:
            self._crashed = True
            self.stuck = False
            ended = reason == WebKit.WebProcessTerminationReason.TERMINATED_BY_API
            self._show_error("You ended this page" if ended else "This page stopped working",
                             "Its memory is free again." if ended else
                             "Its process ended unexpectedly. Other tabs are not affected.",
                             self.uri)

    def _on_permission(self, view, request):
        """Camera, microphone, location and notifications ask; the rest is denied."""
        from gi.repository import WebKit
        wanted = []
        if isinstance(request, WebKit.UserMediaPermissionRequest):
            wanted = [name for name, on in (
                ("camera", WebKit.user_media_permission_is_for_video_device(request)),
                ("microphone", WebKit.user_media_permission_is_for_audio_device(request))) if on]
        elif isinstance(request, WebKit.GeolocationPermissionRequest):
            wanted = ["location"]
        elif isinstance(request, WebKit.NotificationPermissionRequest):
            wanted = ["notifications"]
        if wanted and view is self.view:  # Not self.uri: another page may be on its way.
            self.browser.ask_permission(self, self._place, wanted, request)
        else:
            request.deny()
        return True

    def _on_query(self, _view, query):
        """A page asks what it may do, without asking the user."""
        from gi.repository import WebKit
        name = {"geolocation": "location"}.get(query.get_name(), query.get_name())
        settings = self.browser.settings
        choice = settings.site(self._place).get(name, False if name in settings["never_ask"]
                                               else None)
        query.finish(WebKit.PermissionState.PROMPT if choice is None else
                     WebKit.PermissionState.GRANTED if choice else WebKit.PermissionState.DENIED)
        return True

    def _on_context_menu(self, _view, menu, target):
        from ..ui.page_menu import extend
        self.by_click = True  # "Save" in this menu needs no question.
        extend(self, menu, target)
        return False

    def _on_notification(self, _view, notification):
        self.browser.show_notification(self, notification)
        return True

    def _on_hover(self, view, target, _modifiers):
        if view is self.view:
            self.browser.show_link(target.get_link_uri() if target.context_is_link() else "")

    def _on_language(self, _content, value):
        self.language = value.to_string()[:20]
        self.emit("changed")

    # WebKit sends the messages of a page's pop-ups to the tab that opened them.

    def _in_front(self):
        front = self.browser.tabs.current
        for tab in self.family:  # A pop-up may also be in another window.
            if tab.view and tab.browser.is_active() and tab is tab.browser.tabs.current:
                return tab
        return front if front in self.family and front.view else self

    def _on_edited(self, _content, value):
        if value.is_string():  # A link that wants to stay in touch with the page it opens
            self._in_front().keeps_opener = True
        else:
            self._in_front().edited = True

    def _on_password(self, *_):
        tab = self._in_front()
        tab.password_notice = True
        tab.emit("changed")

    def _on_login(self, _content, value):
        from ..web import login_forms
        message = login_forms.read_message(value)
        origin = message and message["origin"]
        for tab in sorted(self.family, key=lambda t: t is not self._in_front()):
            if tab.view and origin in tab._origins:
                tab._read_login(message)
                return

    def _read_login(self, message):
        # The page may just have been replaced by the one after the login.
        if not message or not message["origin"] or message["origin"] not in self._origins:
            return
        if message["kind"] == "sent":
            self.browser.signed_in(address.host_of(message["origin"]))
            self.browser.logins.typed(
                logins.Key(message["origin"], message["username"].strip()), message["password"])
        elif message["kind"] == "field":
            if not self.login_field or self.detail_field:
                self.login_field, self.detail_field = True, ""
                self.emit("changed")
        elif self.detail_field != message["kind"]:
            self.detail_field = message["kind"]
            self.emit("changed")

    def _on_close(self, view):
        if view is self.view:
            if self._opened_by in self._sent_by:  # A pop-up to sign in that is done
                self.browser.signed_in(self._opened_by)
            self.emit("close-requested")

    def _on_create(self, view, action):
        """target="_blank" and window.open(). Only after a click, or on sites allowed to."""
        if not (action.is_user_gesture()
                or self.browser.settings.site(self.host).get("popups")):
            self.popups_blocked += 1
            self.emit("changed")
            return None
        new_view = self._new_view(related=view)
        new_view.connect("ready-to-show", self._on_ready)
        return new_view

    def _on_ready(self, view):
        if view.get_parent():
            return  # WebKit can send this more than once.
        from ..web import view_factory
        spare = view_factory.has_spare_reference(view)
        self.browser.adopt_view(view, self)
        if spare and view.get_parent():
            view_factory.drop_reference(view)

    def _on_policy(self, view, decision, kind):
        from gi.repository import WebKit
        from ..web.downloads import wants_download
        if kind == WebKit.PolicyDecisionType.RESPONSE:
            uri = decision.get_response().get_uri()
            if self._is_dangerous(uri):  # Also where a script or a server has led to
                decision.ignore()
                if decision.is_main_frame_main_resource() and view is self.view:
                    GLib.idle_add(lambda: self._show_danger(uri) and False)
                return True  # Or a frame in a page that is fine: only that is left out.
            if decision.is_main_frame_main_resource() and self._must_encrypt(uri):
                decision.ignore()
                if view is self.view:
                    tried = address.host_of(self._upgraded) == address.host_of(uri)
                    kept = self.uri if self._kept is None else self._kept
                    GLib.idle_add(lambda: (self._offer_insecure(uri) if tried else
                                           self.load(uri, kept)) and False)
                return True
            if wants_download(decision) or not self._opens(decision):
                decision.download()
                return True
            return False
        action = decision.get_navigation_action()
        self.by_click |= action.is_user_gesture()  # A typed address counts too: see `load`.
        related, self.keeps_opener = self.keeps_opener, False
        uri = action.get_request().get_uri()
        scheme = (GLib.uri_peek_scheme(uri) or "").lower()
        if scheme not in WEB_SCHEMES:
            decision.ignore()
            if action.is_user_gesture() and scheme != "javascript":
                self.browser.open_external(uri)
            return True
        sent = action.get_request().get_http_method() == "POST"
        link = action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED
        if (sent or link) and self._is_dangerous(uri):  # Others: once the answer is here.
            decision.ignore()
            if view is self.view:
                GLib.idle_add(lambda: self._show_danger(uri) and False)
            return True
        if sent and self._must_encrypt(uri):
            decision.ignore()  # Stopped before anything is sent.
            if view is self.view:
                GLib.idle_add(lambda: self._show_error(
                    "Sending this form was stopped",
                    f"It would have gone to {address.host_of(uri)} without encryption, "
                    "where others could read it.", view.get_uri() or uri) and False)
            return True
        if self._goes_out_plainly(action, uri):
            decision.ignore()
            if kind == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
                self.browser.open_tab(uri, after=self)
            elif view is self.view:
                GLib.idle_add(lambda: self.load(uri, self._arrived) and False)
            return True
        ctrl = action.get_modifiers() & Gdk.ModifierType.CONTROL_MASK
        if link and (action.get_mouse_button() == 2 or ctrl):
            decision.ignore()
            self.browser.open_tab(uri, background=True, after=self)
            return True
        if (link and kind == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION
                and action.is_user_gesture() and address.host_of(uri) and not related):
            # A tab of its own: with its own warnings, its own ad blocking and its own memory.
            decision.ignore()
            self.browser.open_tab(uri, after=self)
            return True
        return False

    def _goes_out_plainly(self, action, uri):
        """Would this link or form leave an encrypted page without encryption?"""
        from gi.repository import WebKit
        return (action.get_navigation_type() in (WebKit.NavigationType.LINK_CLICKED,
                                                 WebKit.NavigationType.FORM_SUBMITTED)
                and not action.is_redirect() and self._must_encrypt(uri)
                and action.get_request().get_http_method() == "GET"
                and not address.is_insecure(self.view and self.view.get_uri() or ""))

    def _opens(self, decision):
        """PDF files are saved instead, if the user wants that."""
        return (self.browser.settings["open_pdf"] or not decision.is_main_frame_main_resource()
                or decision.get_response().get_mime_type() != "application/pdf")

    def _is_dangerous(self, uri):
        host = address.host_of(uri or "")
        return (bool(host) and self.browser.settings["warn_dangerous"]
                and dangerous.lists(host) and host not in self.browser.engine.danger_accepted)

    # What Pipit cannot do here

    @property
    def limit(self):
        """Why this site does not work in Pipit, or nothing. See core/limits.py."""
        return limits.reason(address.host_of(self.uri)) if self.state == LIVE else ""
