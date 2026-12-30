"""One tab: empty (start page), live (has a web view) or suspended."""

import time
import weakref

from gi.repository import Gdk, Gio, GLib, GObject, Gtk

from ..core import address, logins
from ..ui.error_page import ErrorPage
from ..ui.start_page import StartPage
from ..web import reader

EMPTY, LIVE, SUSPENDED = "empty", "live", "suspended"
_WEB_SCHEMES = ("http", "https", "file", "about", "blob", "data")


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
        self.password_notice = False  # A password field is in use here
        self.login_field = False      # So is a field for a user name or password
        self._origins = ("", "")      # Sites of this page and the one before
        self._upgraded = ""      # http:// address being tried as https://
        self.family = weakref.WeakSet([self])  # Tabs that may share a web process
        self.icon = None         # The site's icon
        self.pinned = False
        self.reading = False     # Showing the reading view
        self._reading_next = False
        self.zoom = browser.default_zoom
        self.muted = False
        self._filter = None      # Content filter the current view uses
        self._show(StartPage(browser, self.load))

    # Navigation

    def load(self, uri):
        if not uri:
            return
        self._upgraded = ""
        if self._must_encrypt(uri):
            self._upgraded, uri = uri, address.encrypted(uri)
        self.uri = uri
        if self.state == SUSPENDED:
            self._session = None
        if not self.view:
            self._attach(self._new_view())
        self._crashed = False
        self._show(self.view)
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
        self._attach(view)
        self._show(view)

    def back(self):
        self.wake()
        if self.view and self.view.can_go_back():
            self.view.go_back()

    def forward(self):
        self.wake()
        if self.view and self.view.can_go_forward():
            self.view.go_forward()

    def reload(self):
        if self.state == SUSPENDED:
            self.wake()
        elif self.view:
            if self._showing_error():
                self.load(self.uri)
            else:
                self.view.reload()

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

    def can_suspend(self):
        view = self.view
        if self.state != LIVE or self.edited or self.keep_awake or self._showing_error():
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
        self._history_flags = (self.view.can_go_back(), self.view.can_go_forward())
        self._session = self.view.get_session_state()
        self._drop_view()
        self.state = SUSPENDED
        self.emit("changed")

    def wake(self):
        if self.state != SUSPENDED:
            return
        session, self._session = self._session, None
        self._attach(self._new_view())
        self._show(self.view)
        self.apply_choices(self.uri)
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

    def set_zoom(self, zoom):
        self.zoom = min(max(zoom, 0.3), 4.0)
        if self.view:
            self.view.set_zoom_level(self.zoom)
        self.emit("changed")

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
            page = reader.build(text, self.browser.settings["dark_theme"])
            if view is not self.view or uri != self.uri:
                return
            if page:
                self._reading_next = True
                view.load_alternate_html(page, uri, None)
            else:
                failed()

        view.evaluate_javascript(reader.SCRIPT, -1, reader.WORLD, None, None, done)

    @property
    def login_origin(self):
        """The site logins may be filled in on, or nothing."""
        usable = self.state == LIVE and not self._showing_error() and not self.reading
        return logins.origin_of(self.view.get_uri() or "") if usable else ""

    def fill_login(self, key, password, done, fresh=False):
        """See web/login_forms.py. The user chose this login for this page."""
        from ..web import login_forms
        view = self.view

        def filled(outcome):
            if view is self.view and not outcome.startswith(("none", "moved")):
                self.edited = True  # Do not suspend it with the form filled in.
            done(outcome)

        login_forms.fill(view, key, password, filled, fresh)

    @property
    def playing(self):
        return bool(self.view and self.view.is_playing_audio())

    def close(self):
        self._drop_view()
        self._session = None
        self.state = EMPTY

    # Per-site choices

    def choice(self, name):
        """Is images, javascript or blocking on for the current page?"""
        if name in self.overrides:
            return self.overrides[name]
        site = self.browser.settings.site(address.host_of(self.uri))
        default = self.browser.settings["block_ads"] if name == "blocking" else True
        return site.get(name, default)

    def set_choice(self, name, value):
        """Images and JavaScript belong to the tab; blocking to the site."""
        host = address.host_of(self.uri)
        site = self.browser.settings.site(host)
        if name == "blocking":
            self.browser.settings.remember_site(host, {**site, name: value})
        else:
            self.overrides[name] = value
            if self.site_remembered:
                self.browser.settings.remember_site(host, {**site, name: value})
        self.apply_choices(self.uri)
        if self.state == LIVE:
            self.reload()
        self.emit("changed")

    @property
    def site_remembered(self):
        site = self.browser.settings.site(address.host_of(self.uri))
        return "images" in site or "javascript" in site

    def remember_site(self, remember):
        host = address.host_of(self.uri)
        site = self.browser.settings.site(host)
        for name in ("images", "javascript"):
            if remember:
                site[name] = self.choice(name)
            else:
                site.pop(name, None)
        self.browser.settings.remember_site(host, site)
        self.emit("changed")

    def apply_choices(self, uri):
        """Set up the view for the page at `uri`, before that page arrives."""
        if not self.view:
            return
        self.uri = uri
        settings = self.view.get_settings()
        for name, get, put in (
                ("images", settings.get_auto_load_images, settings.set_auto_load_images),
                ("javascript", settings.get_enable_javascript, settings.set_enable_javascript)):
            if get() != self.choice(name):
                put(self.choice(name))
        wanted = self.browser.engine.blocker.filter if self.choice("blocking") else None
        if wanted is not self._filter:
            content = self.view.get_user_content_manager()
            content.remove_all_filters()
            if wanted:
                content.add_filter(wanted)
            self._filter = wanted

    # View handling

    def _new_view(self, related=None):
        from ..web import view_factory
        return view_factory.create(self.browser.engine, related)

    def _attach(self, view):
        self.view = view
        self.state = LIVE
        self._filter = None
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
        view.connect("context-menu", self._on_context_menu)
        view.connect("enter-fullscreen", lambda *_: self.browser.set_page_fullscreen(True))
        view.connect("leave-fullscreen", lambda *_: self.browser.set_page_fullscreen(False))
        for name in ("title", "uri", "estimated-load-progress", "is-loading",
                     "is-playing-audio", "favicon"):
            view.connect(f"notify::{name}", self._on_notify)
        view.get_user_content_manager().connect(
            "script-message-received::pipitEdited", self._on_edited)
        view.get_user_content_manager().connect(
            "script-message-received::pipitPassword", self._on_password)
        view.get_user_content_manager().connect(
            "script-message-received::pipitLogin", self._on_login)

    def _drop_view(self):
        view, self.view = self.view, None
        self.edited = self.password_notice = self.login_field = self.reading = False
        if view:
            view.stop_loading()
            # WebKit would keep the process for a later visit to the same site.
            if not any(tab.view for tab in self.family):
                view.terminate_web_process()
        self._show(None)

    def _show(self, widget):
        """Show one widget: the start page, the web view or an error."""
        child = self.widget.get_first_child()
        if child is widget:
            return
        if child:
            self.widget.remove(child)
        if widget:
            self.widget.append(widget)

    def _showing_error(self):
        return isinstance(self.widget.get_first_child(), ErrorPage)

    def _show_error(self, heading, detail, uri, extra=None):
        self.uri = uri
        self.title = address.host_of(uri) or uri
        self.password_notice = self.login_field = False
        self._show(ErrorPage(heading, detail, self.reload, extra))
        self.emit("changed")

    # Signals from WebKit. A view that was dropped may still send some.

    def _on_notify(self, view, prop):
        if view is not self.view:
            return
        if prop.name == "favicon":
            self.icon = view.get_favicon()
            if self.icon and not self._showing_error():
                self.browser.keep_icon(view.get_uri() or "", self.icon)
        if prop.name == "title" and view.get_title():
            self.browser.history.set_title(view.get_uri() or "", view.get_title())
        if not self._showing_error():
            self.uri = view.get_uri() or self.uri
            self.title = view.get_title() or address.host_of(self.uri) or self.uri or "New Tab"
        self.emit("changed")

    def _on_load_changed(self, view, event):
        from gi.repository import WebKit
        if view is not self.view:
            return
        if event != WebKit.LoadEvent.FINISHED:
            if event == WebKit.LoadEvent.STARTED:
                self._crashed = False
                self._show(view)
            self.apply_choices(view.get_uri() or self.uri)
            if event == WebKit.LoadEvent.COMMITTED:
                self.reading, self._reading_next = self._reading_next, False
                left = address.host_of(self._origins[0])
                if (self.edited and self.login_field and logins.is_sign_in_host(left)
                        and address.host_of(view.get_uri() or "") != left):
                    self.browser.signed_in(left)  # Perhaps without a password.
                self.edited = self.password_notice = self.login_field = False
                self._origins = (logins.origin_of(view.get_uri() or ""), self._origins[0])
                self._upgraded = ""
                self.browser.history.add(view.get_uri() or "", view.get_title())
        self.emit("changed")

    def _on_load_failed(self, view, _event, uri, error):
        from gi.repository import WebKit
        if view is not self.view:
            return True
        # Cancelled by the user, or turned into a download.
        if (error.matches(WebKit.network_error_quark(), WebKit.NetworkError.CANCELLED)
                or error.matches(WebKit.policy_error_quark(),
                                 WebKit.PolicyError.FRAME_LOAD_INTERRUPTED_BY_POLICY_CHANGE)):
            return False
        if self._upgraded:
            self._offer_insecure(self._upgraded)
            return True
        self._show_error("This page could not be opened", error.message, uri)
        return True

    def _on_tls_error(self, view, uri, _certificate, _errors):
        if view is self.view and self._upgraded:
            self._offer_insecure(self._upgraded)
        elif view is self.view:
            self._show_error(
                "This connection is not safe",
                f"The certificate for {address.host_of(uri)} is not valid. Someone could be "
                "pretending to be this site, so the page was not opened.", uri)
        return True

    def _on_crash(self, view, _reason):
        if view is self.view and not self._crashed:
            self._crashed = True
            self._show_error("This page stopped working",
                             "Its process ended unexpectedly. Other tabs are not affected.",
                             self.uri)

    def _on_permission(self, _view, request):
        """Camera, microphone, location and notifications ask; the rest is denied."""
        from gi.repository import WebKit
        if isinstance(request, WebKit.UserMediaPermissionRequest):
            wanted = [name for name, on in (
                ("camera", WebKit.user_media_permission_is_for_video_device(request)),
                ("microphone", WebKit.user_media_permission_is_for_audio_device(request))) if on]
            what = "use your " + " and ".join(wanted) if wanted else ""
        elif isinstance(request, WebKit.GeolocationPermissionRequest):
            what = "know your location"
        elif isinstance(request, WebKit.NotificationPermissionRequest):
            what = "show notifications"
        else:
            what = ""
        if what:
            self.browser.ask_permission(self, address.host_of(self.uri), what, request)
        else:
            request.deny()
        return True

    def _on_context_menu(self, view, menu, target):
        """Add what WebKit's own menu for links and selected text lacks."""
        from gi.repository import WebKit

        def add(position, text, run):
            # Two entries with the same name would do the same thing.
            action = Gio.SimpleAction.new(f"pipit{position}", None)
            action.connect("activate", lambda *_: run())
            menu.insert(WebKit.ContextMenuItem.new_from_gaction(action, text, None), position)

        def search():
            view.evaluate_javascript("String(getSelection())", -1, reader.WORLD, None, None, found)

        def found(_view, result):
            try:
                text = view.evaluate_javascript_finish(result).to_string().strip()
            except GLib.Error:
                return
            if text:
                self.browser.search(text[:500])

        link = target.get_link_uri() if target.context_is_link() else ""
        for number, item in enumerate(menu.get_items()):
            if item.get_stock_action() == WebKit.ContextMenuAction.OPEN_LINK_IN_NEW_WINDOW:
                menu.remove(item)
                add(number, "Open Link in New Tab",
                    lambda: self.browser.open_tab(link, background=True, after=self))
                if address.host_of(link):
                    add(number + 1, "Open Link in Private Window",
                        lambda: self.browser.open_private(link))
        if target.context_is_selection():
            add(0, "Search for Selected Text", search)
        return False

    def _on_hover(self, view, target, _modifiers):
        if view is self.view:
            self.browser.show_link(target.get_link_uri() if target.context_is_link() else "")

    def _on_edited(self, *_):
        self.edited = True

    def _on_password(self, *_):
        self.password_notice = True
        self.emit("changed")

    def _on_login(self, _content, value):
        from ..web import login_forms
        message = login_forms.read_message(value)
        # The page may just have been replaced by the one after the login.
        if not message or not message["origin"] or message["origin"] not in self._origins:
            return
        if message["kind"] == "sent":
            self.browser.signed_in(address.host_of(message["origin"]))
            self.browser.logins.typed(
                logins.Key(message["origin"], message["username"].strip()), message["password"])
        elif not self.login_field:
            self.login_field = True
            self.emit("changed")

    def _on_close(self, view):
        if view is self.view:
            self.emit("close-requested")

    def _on_create(self, view, _action):
        """target="_blank" and window.open(). WebKit has blocked unasked ones."""
        new_view = self._new_view(related=view)
        new_view.connect("ready-to-show", self._on_ready)
        return new_view

    def _on_ready(self, view):
        if not view.get_parent():  # WebKit can send this more than once.
            self.browser.adopt_view(view, self)

    def _on_policy(self, view, decision, kind):
        from gi.repository import WebKit
        from ..web.downloads import wants_download
        if kind == WebKit.PolicyDecisionType.RESPONSE:
            uri = decision.get_response().get_uri()
            if decision.is_main_frame_main_resource() and self._must_encrypt(uri):
                decision.ignore()
                if view is self.view:
                    tried = address.host_of(self._upgraded) == address.host_of(uri)
                    GLib.idle_add(lambda: (self._offer_insecure if tried else self.load)(uri)
                                  and False)
                return True
            if wants_download(decision):
                decision.download()
                return True
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        scheme = (GLib.uri_peek_scheme(uri) or "").lower()
        if scheme not in _WEB_SCHEMES:
            decision.ignore()
            if action.is_user_gesture() and scheme != "javascript":
                self.browser.open_external(uri)
            return True
        if (action.get_request().get_http_method() == "POST" and self._must_encrypt(uri)):
            decision.ignore()  # Stopped before anything is sent.
            if view is self.view:
                GLib.idle_add(lambda: self._show_error(
                    "Sending this form was stopped",
                    f"It would have gone to {address.host_of(uri)} without encryption, "
                    "where others could read it.", view.get_uri() or uri) and False)
            return True
        link = action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED
        ctrl = action.get_modifiers() & Gdk.ModifierType.CONTROL_MASK
        if link and (action.get_mouse_button() == 2 or ctrl):
            decision.ignore()
            self.browser.open_tab(uri, background=True, after=self)
            return True
        return False
