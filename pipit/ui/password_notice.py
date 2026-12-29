"""Bar shown when a password field is selected on a site not used before."""

from gi.repository import Gtk


class PasswordNotice(Gtk.Box):
    def __init__(self, on_trust, on_leave):
        super().__init__(spacing=12, visible=False)
        self.add_css_class("password-notice")
        self._text = Gtk.Label(xalign=0, hexpand=True, wrap=True)
        leave = Gtk.Button(label="Leave", valign=Gtk.Align.CENTER, focus_on_click=False)
        leave.connect("clicked", lambda _button: on_leave())
        self._trust = Gtk.Button(label="Yes, I trust it", valign=Gtk.Align.CENTER,
                                 focus_on_click=False)
        self._trust.connect("clicked", lambda _button: on_trust())
        for widget in (self._text, leave, self._trust):
            self.append(widget)

    def show_for(self, domain, insecure):
        """`domain` is empty when there is nothing to say."""
        self.set_visible(bool(domain))
        self._trust.set_visible(not insecure)
        if insecure:
            self._text.set_text(f"Do not type a password here. {domain} is not encrypted, "
                                "so others on the network could read it.")
        else:
            self._text.set_text(f"First password on {domain}. Is this exactly the site you "
                                "meant? Fake sign-in pages use similar names.")
