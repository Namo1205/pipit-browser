"""Button in the address bar for pages in a language the user does not read."""

from gi.repository import GLib, Gtk

from ..core import address, languages
from .widgets import box, empty_popover, label, text_button


class TranslateButton(Gtk.MenuButton):
    def __init__(self, window):
        super().__init__(icon_name="pipit-translate-symbolic", has_frame=False, visible=False,
                         focus_on_click=False)
        self._window = window
        self._name = self._code = ""
        self._popover = Gtk.Popover()
        self._popover.connect("closed", empty_popover)
        self.set_popover(self._popover)
        self.set_create_popup_func(lambda _b: self._popover.set_child(self._content()))

    def show_tab(self, tab):
        settings, host = self._window.settings, address.host_of(tab.uri)
        self._name = ""
        if settings["offer_translation"] and tab.language and host and not tab.reading:
            own = settings["languages"] or GLib.get_language_names()
            self._code = languages.main_part(tab.language)
            self._name = languages.foreign(self._code, (*own, *settings["languages_read"]))
        self.set_visible(bool(self._name))
        if self._name:
            self.set_tooltip_text(f"This page is in {self._name}. Translate it?")

    def _content(self):
        def translate():
            self._popover.popdown()
            self._window.tools.translate_now()

        def reads_it():
            self._popover.popdown()
            settings = self._window.settings
            settings["languages_read"] = [*settings["languages_read"], self._code]
            self._window.refresh()

        return box(True, 10, (
            label(f"This page is in {self._name}", "section"),
            label("Google can translate it. It is sent the page's address for this and reads the "
                  "page itself, so pages that need you to be signed in do not work.",
                  "muted", wrap=True, max_width_chars=42),
            box(spacing=8, children=(
                text_button("Translate", translate, "suggested-action"),
                text_button(f"I read {self._name}", reads_it)))),
            margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
