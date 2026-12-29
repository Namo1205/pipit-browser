"""The browser window: layout, actions and shortcuts."""

import os

from gi.repository import Gio, GLib, Gtk

from .core import address, filenames
from .core.history import NoHistory
from .tabs.manager import TabManager
from .tabs.suspender import Suspender
from .tabs.tab import LIVE
from .ui import launch
from .ui.bookmarks_bar import BookmarksBar
from .ui.find_bar import FindBar
from .ui.page_overlay import PageOverlay
from .ui.logins import Logins
from .ui.password_notice import PasswordNotice
from .ui.toolbar import Toolbar
from .web import hardening

# Menus show the last key of each entry.
SHORTCUTS = {
    "new-tab": ("<Control>t",),
    "close-tab": ("<Control>w",),
    "focus-address": ("<Control>l", "<Alt>d"),
    "next-tab": ("<Control>Tab", "<Control>Page_Down"),
    "previous-tab": ("<Control><Shift>Tab", "<Control><Shift>ISO_Left_Tab", "<Control>Page_Up"),
    "reload": ("<Control>r", "F5"),
    "back": ("<Alt>Left",),
    "forward": ("<Alt>Right",),
    "bookmark": ("<Control>d",),
    "show-history": ("<Control>h",),
    "show-downloads": ("<Control>j",),
    "reopen-tab": ("<Control><Shift>t",),
    "new-private": ("<Control><Shift>p", "<Control><Shift>n"),
    "zoom-in": ("<Control>KP_Add", "<Control>equal", "<Control>plus"),
    "zoom-out": ("<Control>KP_Subtract", "<Control>minus"),
    "zoom-reset": ("<Control>0", "<Control>KP_0"),
    "fullscreen": ("F11",),
    "inspect": ("F12", "<Control><Shift>i"),
    "reading": ("<Control><Alt>r",),
    "tabs-panel": ("<Control><Shift>a",),
    "screenshot": ("<Control><Shift>s",),
    "clear-all": ("<Control><Shift>Delete",),
    "fill-password": ("<Control><Shift>l",),
    "settings": ("<Control>comma",),
    "help": ("F1",),
}
# Pages may use these themselves, so they come second.
PAGE_FIRST = {
    "find": ("<Control>f",),
    "find-next": ("<Control>g", "F3"),
    "print": ("<Control>p",),
    "save-page": ("<Control>s",),
    "open-file": ("<Control>o",),
}
ZOOM_STEP = 1.1


class Window(Gtk.ApplicationWindow):
    """Also the `browser` object that tabs talk to."""

    def __init__(self, app, private=False):
        super().__init__(application=app, title="Pipit", default_width=1100, default_height=750)
        self.private = private
        self.settings = app.settings.private_copy() if private else app.settings
        self.history = NoHistory(app.history) if private else app.history
        self.app_history = app.history
        self.bookmarks = app.bookmarks
        self._app = app
        self._engine = None
        self._allowed = {}  # (host, permission) -> answer, until the window closes
        self._downloads = None
        self._may_close = False

        self.toolbar = Toolbar(self.navigate, self._find_addresses, private)
        self.set_titlebar(self.toolbar)
        self.tabs = TabManager(self)
        self.tabs.connect("current-changed", self._on_current_changed)
        self.tabs.connect("empty", lambda _tabs: self.close())
        self._notice = PasswordNotice(self._trust_password_site, self._leave_page)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self._notice)
        self.logins = Logins(self, app.vault, self.toolbar.key)
        content.append(self.logins.bar)
        self._find_bar = FindBar(self._find, self._find_step, self._find_closed)
        self._find_controller = None
        self._bookmarks_bar = BookmarksBar(
            lambda url, background: self.open_tab(url, True, self.tabs.current)
            if background else self.navigate(url), self._show_bookmarks)
        content.prepend(self._bookmarks_bar)
        self._overlay = PageOverlay(self.tabs.widget)
        content.append(self._overlay)
        content.append(self._find_bar)
        self.set_child(content)
        self.apply_layout()
        self._suspender = Suspender(self.tabs, self.settings)
        self._add_actions()
        self.connect("close-request", self._on_close_request)

    # Services for tabs

    @property
    def engine(self):
        """Created with the first page. See web/engine.py."""
        if self._engine is None:
            self._engine = self._app.new_engine(self.settings, self.private)
        engine = self._engine
        if self._downloads is None:
            from .web.downloads import Downloads
            self._downloads = Downloads(engine.session)
            self._downloads.connect(
                "added", lambda _downloads, item: self.toolbar.downloads.add(item))
        return engine

    def active_downloads(self):
        return self._downloads.active() if self._downloads else []

    def open_tab(self, uri="", background=False, after=None):
        tab = self.tabs.open(uri, background, after)
        if not background:
            self._focus_content(tab)
        return tab

    def adopt_view(self, view, opener):
        self._focus_content(self.tabs.open(after=opener, view=view))

    def open_external(self, uri):
        shown = uri if len(uri) <= 200 else uri[:200] + "…"
        self.ask("Open another application?", f"This page wants to open:\n{shown}", "Open",
                  lambda: self._report(launch.open_uri(uri)))

    def ask_permission(self, tab, host, what, request):
        def answer(allow):
            self._allowed[host, what] = allow
            request.allow() if allow else request.deny()

        known = self._allowed.get((host, what))
        if known is not None:
            answer(known)
        elif tab is not self.tabs.current or not host:
            request.deny()
        else:
            self.ask(f"Allow {host} to {what}?", "Your answer lasts until this window closes.",
                      "Allow", lambda: answer(True), lambda: answer(False))

    def set_page_fullscreen(self, on):
        self.tabs.widget.set_show_tabs(not on)
        self._bookmarks_bar.set_visible(not on and self._wants_bookmarks_bar())

    def show_link(self, uri):
        self._overlay.show_link(uri)

    def toast(self, text):
        self._overlay.toast(text)

    # Layout

    def apply_layout(self):
        self.tabs.set_vertical(self._app.settings["vertical_tabs"])
        self._bookmarks_bar.show_items(self.bookmarks.all())
        self._bookmarks_bar.set_visible(self._wants_bookmarks_bar())

    def _wants_bookmarks_bar(self):
        return self._app.settings["bookmarks_bar"] and bool(self.bookmarks.all())

    # User actions

    def navigate(self, text):
        uri = address.resolve(text, self.settings.search_url)
        if uri:
            self.tabs.current.load(uri)
            self._focus_content(self.tabs.current)

    def _find_addresses(self, text):
        words = text.lower().split()
        found = [b for b in self.bookmarks.all()
                 if all(x in (b["title"] + " " + b["url"]).lower() for x in words)][:3]
        seen = {item["url"] for item in found}
        return found + [i for i in self.history.recent(text, 7) if i["url"] not in seen][:6]

    # Find in page

    def _open_find(self):
        if self.tabs.current.view:
            self._find_bar.open()
            self._find(self._find_bar.entry.get_text())

    def _find(self, text):
        from gi.repository import WebKit
        view = self.tabs.current.view
        controller = view.get_find_controller() if view else None
        if controller is not self._find_controller:
            self._find_closed()
            self._find_controller = controller
            if controller:
                self._find_signals = [
                    controller.connect("found-text", lambda _c, n: self._find_bar.show_count(n)),
                    controller.connect("failed-to-find-text",
                                       lambda _c: self._find_bar.show_count(0))]
        if controller and text:
            controller.search(text, WebKit.FindOptions.CASE_INSENSITIVE
                              | WebKit.FindOptions.WRAP_AROUND, 1000)
        elif controller:
            controller.search_finish()
            self._find_bar.show_count(0)

    def _find_step(self, forward=True):
        controller = self._find_controller
        if controller and controller.get_search_text():
            controller.search_next() if forward else controller.search_previous()

    def _find_closed(self):
        controller, self._find_controller = self._find_controller, None
        if controller:
            for signal in self._find_signals:
                controller.disconnect(signal)
            controller.search_finish()
            if self.tabs.current and self.tabs.current.view and not self._find_bar.get_visible():
                self.tabs.current.view.grab_focus()

    # Page tools

    def _print(self):
        from gi.repository import WebKit
        if self.tabs.current.view:
            WebKit.PrintOperation.new(self.tabs.current.view).run_dialog(self)

    def _save_page(self):
        from gi.repository import WebKit
        tab = self.tabs.current
        if not tab.view:
            return

        def chosen(dialog, result):
            try:
                file = dialog.save_finish(result)
            except GLib.Error:
                return  # Cancelled.
            tab.view.save_to_file(file, WebKit.SaveMode.MHTML, None, saved)

        def saved(view, result):
            try:
                view.save_to_file_finish(result)
            except GLib.Error as error:
                self._report(error.message)

        name = filenames.sanitise(tab.title.replace("/", "-") + ".mhtml")
        Gtk.FileDialog(title="Save page", initial_name=name).save(self, None, chosen)

    def _open_file(self):
        def chosen(dialog, result):
            try:
                self.open_tab(dialog.open_finish(result).get_uri())
            except GLib.Error:
                pass  # Cancelled.
        Gtk.FileDialog(title="Open file").open(self, None, chosen)

    def _inspect(self):
        view = self.tabs.current.view
        if view:
            view.get_settings().set_enable_developer_extras(True)
            view.get_inspector().show()

    def _toggle_fullscreen(self):
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()
            self._overlay.toast("Press F11 to leave full screen")

    def _screenshot(self):
        from gi.repository import WebKit
        from .web.downloads import folder
        tab = self.tabs.current
        if not tab.view:
            return

        def taken(view, result):
            try:
                os.makedirs(folder(), exist_ok=True)
                path = filenames.unique(
                    folder(), f"Screenshot {tab.title.replace('/', '-')[:60]}.png")
                if not view.get_snapshot_finish(result).save_to_png(path):
                    raise OSError("The picture could not be saved.")
                self._overlay.toast(f"Saved in Downloads: {os.path.basename(path)}")
            except (GLib.Error, OSError) as error:
                self._report(str(error))

        tab.view.get_snapshot(WebKit.SnapshotRegion.FULL_DOCUMENT, WebKit.SnapshotOptions.NONE,
                              None, taken)

    def _set_reading(self, on):
        def failed():
            self._overlay.toast("There is no article to show on this page")
            self._on_current_changed(None, False)

        self.tabs.current.set_reading(on, failed)

    def _clear_everything(self):
        def clear():
            self.tabs.close_all()
            self.logins.forget()
            self._app.vault.lock()
            self._clear_data(lambda result: self._overlay.toast(
                "Everything was cleared" if result == "Cleared" else result))

        self.ask("Clear everything?", "This closes all tabs and deletes history, logins and "
                 "saved site data. Bookmarks, downloads and saved passwords are kept.",
                 "Clear", clear)

    def _show_help(self):
        from .ui.help import Help
        Help(self).present()

    def _import_data(self):
        from .ui.import_data import ImportData
        ImportData(self, self._app.vault).present()

    def _focus_content(self, tab):
        if tab.view:
            tab.view.grab_focus()
        else:
            self.toolbar.focus_address()

    def _add_actions(self):
        tab = lambda: self.tabs.current  # noqa: E731
        simple = {
            "new-tab": self.open_tab,
            "close-tab": lambda: self.tabs.close(tab()),
            "focus-address": self.toolbar.focus_address,
            "next-tab": lambda: self.tabs.step(1),
            "previous-tab": lambda: self.tabs.step(-1),
            "reload": lambda: tab().reload(),
            "stop": lambda: tab().stop(),
            "back": lambda: tab().back(),
            "forward": lambda: tab().forward(),
            "bookmark": self._toggle_bookmark,
            "show-bookmarks": self._show_bookmarks,
            "show-history": self._show_history,
            "show-downloads": lambda: self.toolbar.downloads.popup(),
            "open-elsewhere": self._open_elsewhere,
            "settings": self._show_settings,
            "reopen-tab": self.tabs.reopen,
            "new-private": self._app.open_private,
            "zoom-in": lambda: tab().set_zoom(tab().zoom * ZOOM_STEP),
            "zoom-out": lambda: tab().set_zoom(tab().zoom / ZOOM_STEP),
            "zoom-reset": lambda: tab().set_zoom(1.0),
            "fullscreen": self._toggle_fullscreen,
            "inspect": self._inspect,
            "find": self._open_find,
            "find-next": self._find_step,
            "print": self._print,
            "save-page": self._save_page,
            "open-file": self._open_file,
            "screenshot": self._screenshot,
            "tabs-panel": self.tabs.open_panel,
            "clear-all": self._clear_everything,
            "help": self._show_help,
            "fill-password": self.logins.open,
            "show-passwords": self.logins.show_all,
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
            "keep-awake": lambda on: setattr(tab(), "keep_awake", on),
            "reading": self._set_reading,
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

        numbers = {f"tab-{n}": (f"<Control>{n}", f"<Alt>{n}") for n in range(1, 10)}
        # Capture phase: these run before the web page sees the key.
        self._add_shortcuts(Gtk.PropagationPhase.CAPTURE, {**SHORTCUTS, **numbers})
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
        self._on_current_changed(None, False)

    def _leave_page(self):
        tab = self.tabs.current
        if tab.can_go_back:
            tab.back()
        else:
            self.open_tab(after=tab)
            self.tabs.close(tab)

    def _toggle_bookmark(self):
        tab = self.tabs.current
        if tab.uri:
            added = self.bookmarks.toggle(tab.uri, tab.title)
            self._overlay.toast("Bookmarked" if added else "Bookmark removed")
            self.apply_layout()
            self._on_current_changed(None, False)

    def _show_bookmarks(self):
        from .ui.bookmarks_window import BookmarksWindow
        window = BookmarksWindow(self, self.bookmarks, self.navigate)
        window.connect("close-request", lambda _w: (
            self.apply_layout(), self._on_current_changed(None, False)) and False)
        window.present()

    def _show_history(self):
        from .ui.library import Library
        Library(self, "History", self.history.recent, self.history.remove, self.navigate).present()

    def _open_elsewhere(self):
        """Let the user pick another installed browser for this page."""
        from .ui.app_chooser import choose_browser
        if address.host_of(self.tabs.current.uri):
            choose_browser(self, self.tabs.current.uri, self._report)

    def _show_settings(self):
        from .ui.preferences import Preferences
        Preferences(self, self._app.settings, self._clear_data, self._update_blocklist,
                    self._app.setting_changed).present()

    def _clear_data(self, done):
        self._app.history.clear()
        self._app.settings.forget_all_sites()
        self.engine.clear_data(lambda ok: done("Cleared" if ok else "Failed, try again"))

    def _update_blocklist(self, done):
        self._app.update_filters(done)

    # Keeping the window in step with the current tab

    def _on_current_changed(self, _tabs, switched):
        tab = self.tabs.current
        if not tab:
            return
        if switched:
            self._find_bar.close()
            self.show_link("")
        name = "Pipit (Private)" if self.private else "Pipit"
        self.set_title(f"{tab.title} - {name}" if tab.uri else name)
        host = address.host_of(tab.uri)
        domain = hardening.base_domain(host) if host else ""
        self.toolbar.show_tab(tab, tab.uri in self.bookmarks, switched, domain)
        insecure = address.is_insecure(tab.uri)
        warn = tab.password_notice and (
            insecure or not self.settings.knows_password_site(domain))
        self.logins.update(tab)
        self._notice.show_for(domain if warn else "", insecure)
        self._actions["back"].set_enabled(tab.can_go_back)
        self._actions["forward"].set_enabled(tab.can_go_forward)
        has_page, is_web = bool(tab.uri), bool(address.host_of(tab.uri))
        for name in ("reload", "bookmark", "images", "javascript", "keep-awake", "find",
                     "print", "save-page", "inspect", "screenshot"):
            self._actions[name].set_enabled(has_page)
        for name in ("blocking", "remember-site", "open-elsewhere", "reading"):
            self._actions[name].set_enabled(is_web)
        self._actions["fill-password"].set_enabled(bool(tab.login_origin))
        for name, state in (("images", tab.choice("images")),
                            ("javascript", tab.choice("javascript")),
                            ("blocking", tab.choice("blocking")),
                            ("remember-site", tab.site_remembered),
                            ("keep-awake", tab.keep_awake), ("reading", tab.reading)):
            self._actions[name].set_state(GLib.Variant("b", state))
        if switched and tab.state == LIVE:
            tab.view.grab_focus()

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

    def _report(self, error):
        if error:
            Gtk.AlertDialog(message="That did not work", detail=error).show(self)

    def _on_close_request(self, _window):
        if self.active_downloads() and not self._may_close:
            self.ask("Stop downloads and quit?", "Unfinished downloads will be lost.", "Quit",
                      self._force_close, self._keep_open)
            return True
        self._suspender.stop()
        self.logins.forget()
        self._app.window_closing(self)
        for item in self.active_downloads():
            item.cancel()
        self.history.flush()
        for tab in self.tabs.all():
            tab.close()
        return False

    def _force_close(self):
        self._may_close = True
        self.close()

    def _keep_open(self):
        if not self.tabs.current:
            self.open_tab()
