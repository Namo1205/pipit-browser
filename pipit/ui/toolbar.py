"""Address bar and buttons. Reports user actions; never touches WebKit."""

from gi.repository import Gdk, Gio, Gtk, Pango

from ..core import address
from .downloads_button import DownloadsButton
from .logins import KeyButton
from .site_panel import SitePanel
from .suggestions import Suggestions
from .widgets import box, label


def _button(icon, action, tooltip):
    return Gtk.Button(icon_name=icon, action_name=action, tooltip_text=tooltip,
                      focus_on_click=False, has_frame=False)


class Toolbar(Gtk.HeaderBar):
    def __init__(self, on_navigate, find, private, profile):
        """`find(text)` returns history and bookmarks that match. `profile` is a button."""
        super().__init__()
        self._on_navigate = on_navigate
        self._uri = ""
        self._typed = False      # The user has changed the text
        self._updating = False

        self.pack_start(_button("go-previous-symbolic", "win.back", "Back (Alt+Left)"))
        self.pack_start(_button("go-next-symbolic", "win.forward", "Forward (Alt+Right)"))
        self._reload = _button("view-refresh-symbolic", "win.reload", "Reload (Ctrl+R)")
        self.pack_start(self._reload)

        self.entry = Gtk.Entry(hexpand=True, width_chars=20, max_width_chars=200,
                               input_purpose=Gtk.InputPurpose.URL,
                               has_frame=False,
                               placeholder_text="Search or type an address")
        self.entry.connect("activate", self._on_activate)
        self.entry.connect("changed", self._on_changed)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.entry.add_controller(keys)

        self._suggestions = Suggestions(self.entry, find, on_navigate)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _c: self._suggestions.popdown())
        self.entry.add_controller(focus)

        if private:
            badge = label("Private", "private", margin_top=6, margin_bottom=6,
                          tooltip_text="Nothing from this window is remembered.")
            self.pack_start(badge)
        self._site = SitePanel()
        self._mode = label("", "page-mode", visible=False)
        self._reader = Gtk.ToggleButton(icon_name="accessories-dictionary-symbolic", has_frame=False,
                                        action_name="win.reading", focus_on_click=False,
                                        tooltip_text="Reading view (Ctrl+Alt+R)")
        self.key = KeyButton()
        self.star = _button("non-starred-symbolic", "win.bookmark", "")
        address_bar = box(hexpand=True, valign=Gtk.Align.CENTER, children=(
            self._site, self.entry, self._mode, self.key, self._reader, self.star))
        address_bar.add_css_class("address-bar")
        self.set_title_widget(address_bar)

        self.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Menu (F10)",
                                     menu_model=_menu(), primary=True, has_frame=False))
        self.profile = profile
        self.pack_end(profile)
        self.downloads = DownloadsButton()
        self.pack_end(self.downloads)

    def focus_address(self):
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def show_tab(self, tab, bookmarked, switched, domain):
        """Update everything to match a tab. `domain` is shown in bold."""
        self._uri = tab.uri
        if switched or not self._typed:
            self._set_text(tab.uri)
        self._emphasise("" if self._typed else domain)
        self.entry.set_progress_fraction(tab.progress if tab.progress < 1 else 0)
        self._reload.set_icon_name(
            "process-stop-symbolic" if tab.loading else "view-refresh-symbolic")
        self._reload.set_action_name("win.stop" if tab.loading else "win.reload")
        self._reload.set_tooltip_text("Stop" if tab.loading else "Reload (Ctrl+R)")
        self._site.show_site(tab.uri, domain, address.is_insecure(tab.uri), tab.choice("blocking"))
        self._reader.set_visible(bool(domain))
        off = [text for name, text in (("javascript", "JavaScript off"), ("images", "Images off"))
               if tab.uri and not tab.choice(name)]
        if abs(tab.zoom - tab.browser.default_zoom) > 0.01:
            off.append(f"{tab.zoom:.0%}")
        self._mode.set_text(" · ".join(off))
        self._mode.set_visible(bool(off))
        self.star.set_visible(bool(tab.uri))
        self.star.set_icon_name("starred-symbolic" if bookmarked else "non-starred-symbolic")
        self.star.set_tooltip_text(
            "Edit bookmark (Ctrl+D)" if bookmarked else "Bookmark this page (Ctrl+D)")

    def _emphasise(self, domain):
        """Make the site's real owner stand out from the rest of the address."""
        attributes = Pango.AttrList()
        text = self.entry.get_text()
        host_end = len(text.split("/", 3)[0] + "//" + text.split("/", 3)[2]) \
            if text.count("/") >= 2 else 0
        start = text.rfind(domain, 0, host_end) if domain else -1
        if start >= 0:
            bold = Pango.attr_weight_new(Pango.Weight.BOLD)
            bold.start_index = len(text[:start].encode())
            bold.end_index = bold.start_index + len(domain.encode())
            attributes.insert(bold)
        self.entry.set_attributes(attributes)

    def _set_text(self, text):
        self._typed = False
        if self.entry.get_text() != text:
            self._updating = True
            self.entry.set_text(text)
            self._updating = False

    def _on_changed(self, _entry):
        if not self._updating:
            self._typed = True
            self._emphasise("")
            self._suggestions.update(self.entry.get_text())

    def _on_activate(self, entry):
        self._typed = False
        self._suggestions.popdown()
        self._on_navigate(entry.get_text())

    def _on_key(self, _controller, key, _code, _state):
        if key in (Gdk.KEY_Down, Gdk.KEY_Up):
            url = self._suggestions.move(1 if key == Gdk.KEY_Down else -1)
            if url:
                self._set_text(url)
                self._typed = True
                self.entry.set_position(-1)
            return True
        if key == Gdk.KEY_Escape:
            self._suggestions.popdown()
            self._set_text(self._uri)
            self.entry.select_region(0, -1)
            return True
        return False


def _menu():
    menu = Gio.Menu()
    for section in (
            (("New tab", "win.new-tab"), ("New window", "win.new-window"),
             ("New private window", "win.new-private"),
             ("Reopen closed tab", "win.reopen-tab")),
            (("Bookmarks", "win.show-bookmarks"), ("History", "win.show-history"),
             ("Downloads", "win.show-downloads"), ("Passwords", "win.show-passwords")),
            (("Find in page", "win.find"), ("Zoom in", "win.zoom-in"),
             ("Zoom out", "win.zoom-out"), ("Translate this page", "win.translate"),
             ("Print or save as PDF", "win.print"),
             ("More tools", (
                 ("Take a screenshot", "win.screenshot"), ("Save page", "win.save-page"),
                 ("Open file", "win.open-file"), ("Full screen", "win.fullscreen"),
                 ("Open in another browser", "win.open-elsewhere"),
                 ("Developer tools", "win.inspect")))),
            (("Clear everything", "win.clear-all"),),
            (("Import from another browser", "win.import-data"), ("Settings", "win.settings"),
             ("What Pipit can do", "win.help"))):
        menu.append_section(None, _part(section))
    return menu


def _part(items):
    part = Gio.Menu()
    for text, target in items:
        if isinstance(target, str):
            part.append(text, target)
        else:
            part.append_submenu(text, _part(target))
    return part
