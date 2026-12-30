"""Bar that asks, once for each site, whether to stay signed in there."""

from gi.repository import Gtk

from .widgets import label


class StayBar(Gtk.Box):
    def __init__(self, window, other):
        """Waits while `other`, the offer to save a password, is shown."""
        super().__init__(spacing=8, visible=False)
        self.add_css_class("password-notice")
        self._window, self._other = window, other
        self._domain = ""
        self._text = label("", hexpand=True, wrap=True)
        self.append(self._text)
        for text, action in (("Sign out when I close", self._leave),
                             ("Stay on every site", self._everywhere),
                             ("Stay signed in", self._stay)):
            button = Gtk.Button(label=text, valign=Gtk.Align.CENTER, focus_on_click=False)
            button.connect("clicked", lambda _b, run=action: run(self._domain))
            self.append(button)
        button.add_css_class("suggested-action")
        other.connect("notify::visible", lambda *_: self.update())

    def ask(self, domain):
        if not self._window.private and self._window.settings.asks_to_stay(domain):
            self._domain = domain
            self._text.set_text(f"Stay signed in to {domain} after you close Pipit?")
        self.update()

    def update(self):
        """The question may have been answered elsewhere, such as in Settings."""
        self.set_visible(self._window.settings.asks_to_stay(self._domain)
                         and not self._other.get_visible())

    def _answered(self):
        self.update()
        self._window.engine.cookies_wanted_changed()
        self._window.refresh()

    def _leave(self, domain):
        self._window.settings.sign_out_of(domain)
        self._answered()

    def _everywhere(self, _domain):
        self._window.settings["stay_signed_in"] = True
        self._answered()

    def _stay(self, domain):
        self._window.settings.stay_signed_in_on(domain, True)
        self._answered()
