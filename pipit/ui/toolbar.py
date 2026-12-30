"""Address bar and buttons. Reports user actions; never touches WebKit."""

from gi.repository import Gtk

from ..core import address
from ..web import hardening
from .address_entry import AddressEntry
from .logins import KeyButton
from .menu import KNOWN, MainMenu, shortcut
from .site_panel import SitePanel
from .sound_button import SoundButton
from .translate_button import TranslateButton
from .widgets import box, clear, context_menu, icon_button, label, set_class


def _button(icon, action, tooltip):
    return Gtk.Button(icon_name=f"pipit-{icon}-symbolic", action_name=action,
                      tooltip_text=tooltip, focus_on_click=False, has_frame=False)


class Toolbar(Gtk.HeaderBar):
    def __init__(self, window, app, profile):
        """`profile` is the button for profiles."""
        super().__init__()
        self._window = window
        self._packed = []
        back = _button("back", "win.back", "Back (Alt+Left). Right-click for the list")
        forward = _button("forward", "win.forward", "Forward (Alt+Right)")
        for button, is_back in ((back, True), (forward, False)):
            self._list_pages(button, is_back)
            self._pack(self.pack_start, button)
        self._reload = _button("reload", "win.reload", "Reload (Ctrl+R)")
        self._pack(self.pack_start, self._reload)
        self.home = _button("home", "win.home", "Home (Alt+Home)")
        self._pack(self.pack_start, self.home)
        if window.private:
            self._pack(self.pack_start, label(
                "Guest" if window.profile.guest else "Private", "private-badge", margin_top=7,
                margin_bottom=7, tooltip_text="Nothing from this window is remembered."))

        bar = box(hexpand=True, valign=Gtk.Align.CENTER)
        bar.add_css_class("address-bar")
        self.entry = AddressEntry(window, bar, hexpand=True, width_chars=20,
                                  max_width_chars=200,
                                  placeholder_text="Search or type an address")
        self._site = SitePanel(window)
        self._mode = label("", "page-mode", visible=False)
        self._reader = Gtk.ToggleButton(icon_name="pipit-reading-symbolic", has_frame=False,
                                        action_name="win.reading", focus_on_click=False,
                                        tooltip_text="Reading view (Ctrl+Alt+R)")
        self.key = KeyButton()
        self._translate = TranslateButton(window)
        self.star = _button("star", "win.bookmark", "")
        for widget in (self._site, self.entry, self._mode, self.key, self._translate,
                       self._reader, self.star):
            bar.append(widget)
        self._bar = bar
        self.set_title_widget(bar)

        self._menu = MainMenu(window)
        self._pack(self.pack_end, self._menu)
        self.profile = profile
        self._pack(self.pack_end, profile)
        self.sound = SoundButton(window, app)
        self._pack(self.pack_end, self.sound)
        self._own = box(spacing=2, valign=Gtk.Align.CENTER)
        self._pack(self.pack_end, self._own)
        self._shown = None
        right = Gtk.GestureClick(button=3, propagation_phase=Gtk.PropagationPhase.BUBBLE)
        right.connect("pressed", self._on_right_click)
        self.add_controller(right)
        self._downloads = icon_button("downloads", "Downloads (Ctrl+J)",
                                      lambda: window.side.toggle("downloads"), visible=False)
        self._pack(self.pack_end, self._downloads)

    def _pack(self, pack, widget):
        pack(widget)
        self._packed.append(widget)

    def let_go(self):
        """See ui/discard.py."""
        self.set_title_widget(None)
        for widget in self._packed:
            self.remove(widget)
        return *self._packed, self._bar

    def show_buttons(self, names):
        """The user's own choice of buttons: names of actions."""
        names = [name for name in names if name in KNOWN]
        if names != self._shown:
            self._shown = names
            clear(self._own)
            for name in names:
                icon, text = KNOWN[name]
                keys = shortcut(name)
                self._own.append(_button(icon, "win." + name,
                                         f"{text} ({keys})" if keys else text))

    def _on_right_click(self, _gesture, _count, x, y):
        """On the user's own buttons, or beside all of them."""
        found = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        if found and (found.is_ancestor(self._own) or not (
                found.get_ancestor(Gtk.Button) or found.get_ancestor(Gtk.Entry))):
            context_menu(self._menu, [[(
                "Choose the buttons here…", lambda: self._window.show_settings("Look"),
                self._window.lookup_action("settings").get_enabled())]])

    def _list_pages(self, button, back):
        """A right-click or a long press lists the pages before or after this one."""
        def show(*_):
            tab = self._window.tabs.current
            pages = tab.nearby(back)
            if pages:
                context_menu(button, [[(title[:60], lambda i=item: tab.go_to(i), True)
                                       for title, _uri, item in pages]])

        right = Gtk.GestureClick(button=3)
        right.connect("pressed", show)
        button.add_controller(right)
        hold = Gtk.GestureLongPress()
        hold.connect("pressed", show)
        button.add_controller(hold)

    @property
    def typing(self):
        return self.entry.typed

    def focus_address(self):
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def show_downloads(self):
        self._downloads.set_visible(True)

    def show_downloading(self, active):
        set_class(self._downloads, "downloading", active)

    def show_tab(self, tab, bookmarked, switched, domain, copy_of=""):
        """Update everything to match a tab. A page kept as an app has a title instead of
        the address, as long as it stays on its own site. `copy_of` is the address of the page
        that a kept copy was made from."""
        app = self._window.web_app
        at_home = app and domain == hardening.base_domain(address.host_of(app))
        self.set_title_widget(None if at_home else self._bar)
        self.entry.show_address(copy_of or tab.uri, domain, switched)
        self.entry.set_progress_fraction(tab.progress if tab.progress < 1 else 0)
        self._reload.set_icon_name(
            "pipit-stop-symbolic" if tab.loading else "pipit-reload-symbolic")
        self._reload.set_action_name("win.stop" if tab.loading else "win.reload")
        self._reload.set_tooltip_text("Stop (Esc)" if tab.loading else
                                      "Reload (Ctrl+R). With Shift: without stored files")
        self._site.show_site(tab, domain)
        self._reader.set_visible(bool(domain or copy_of) and not tab.is_pdf)
        self._translate.show_tab(tab)
        notes = [text for name, text in (("javascript", "JavaScript off"),
                                         ("images", "Images off"))
                 if tab.uri and not tab.choice(name)]
        if abs(tab.zoom - tab.browser.default_zoom) > 0.01:
            notes.append(f"{tab.zoom:.0%}")
        self._mode.set_text(" · ".join(notes))
        self._mode.set_visible(bool(notes))
        self.star.set_visible(bool(tab.uri))
        self.star.set_icon_name("pipit-star-full-symbolic" if bookmarked else
                                "pipit-star-symbolic")
        self.star.set_tooltip_text(
            "Edit bookmark (Ctrl+D)" if bookmarked else "Bookmark this page (Ctrl+D)")
