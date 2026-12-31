"""Button beside the address: is this page safe, and what may it do?"""

from gi.repository import Gtk

from ..core import address
from .widgets import box, empty_popover, fitting, label, text_button

SWITCHES = (
    ("Block ads and trackers", "Turn off if this site does not work properly.", "win.blocking"),
    ("Stay signed in on this site", "Keeps its logins on this computer when Pipit closes.",
     "win.stay-signed-in"),
    ("Show images", "Turn off to use less memory and data.", "win.images"),
    ("Run JavaScript", "Turn off for speed. Many sites need it.", "win.javascript"),
    ("Remember images and JavaScript", "Use these two choices on every visit.",
     "win.remember-site"),
)
CHOICES = (  # Key, title, and the texts for: the usual, yes, no
    ("camera", "Camera", ("Ask", "Allow", "Block")),
    ("microphone", "Microphone", ("Ask", "Allow", "Block")),
    ("location", "Location", ("Ask", "Allow", "Block")),
    ("notifications", "Notifications", ("Ask", "Allow", "Block")),
    ("popups", "Windows it opens by itself", ("Stop", "Allow", "Stop always")),
    ("sound", "Sound", ("Play", "Play always", "Mute")),
    ("sleep", "Sleep in the background", ("Yes", "Yes, always", "Never")),
)


def choice_row(settings, place, key, title, texts, changed=lambda: None):
    """One permission of a site, as a list to pick from. `place`: see address.place_of."""
    now = settings.site(place).get(key)
    if key in settings["never_ask"]:
        texts = "Do not ask", *texts[1:]
    pick = Gtk.DropDown.new_from_strings(texts)
    pick.set_selected({None: 0, True: 1, False: 2}[now])
    pick.set_valign(Gtk.Align.CENTER)

    def picked(*_):
        settings.choose_for_site(place, **{key: (None, True, False)[pick.get_selected()]})
        changed()

    pick.connect("notify::selected", picked)
    return box(spacing=24, children=(label(title, hexpand=True), pick))


class SitePanel(Gtk.MenuButton):
    def __init__(self, window):
        super().__init__(has_frame=False, focus_on_click=False,
                         tooltip_text="Site safety and ad blocking")
        self._window = window
        self._icon = Gtk.Image()
        self._warning = label("Not secure", "not-secure", visible=False)
        self.set_child(box(spacing=6, children=(self._icon, self._warning)))
        self._domain, self._tab = "", None
        self._popover = Gtk.Popover()
        self._popover.connect("closed", empty_popover)
        self.set_popover(self._popover)
        self.set_create_popup_func(lambda _b: self._popover.set_child(
            fitting(self._content(), self)))

    def show_site(self, tab, domain):
        self._tab, self._domain = tab, domain
        uri, insecure = tab.uri, address.is_insecure(tab.uri)
        self.set_sensitive(bool(uri))
        self._warning.set_visible(insecure)
        self._icon.set_from_icon_name("pipit-{}-symbolic".format(
            "search" if not uri else "warning" if insecure else
            "shield" if tab.choice("blocking") else "shield-off"))

    def _content(self):
        tab, host = self._tab, address.host_of(self._tab.uri)
        if address.is_insecure(tab.uri):
            text = "Not encrypted. Others on the network can read what you send. " \
                   "Do not type passwords here."
        elif tab.uri.startswith("https://"):
            text = "The connection is encrypted. Still check that this is the site you meant."
        else:
            text = "This page is on your computer." if tab.uri.startswith("file:") else \
                "Another page made this one. Do not type passwords here." if \
                not host or tab.uri.startswith("blob:") else \
                "This page is from this computer or your own network."
        content = box(True, 10, (label(self._domain or "This page", "big-title"),
                                 label(text, "muted", wrap=True, max_width_chars=42)),
                      margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        if tab.uri.startswith("https://") and tab.view:
            content.append(text_button("Show the certificate", self._show_certificate,
                                       halign=Gtk.Align.START))
        content.append(Gtk.Separator())
        for title, detail, action in SWITCHES:
            switch = Gtk.Switch(action_name=action, valign=Gtk.Align.CENTER)
            words = box(True, 0, (label(title), label(detail, "muted", "small")), hexpand=True)
            content.append(box(spacing=24, children=(words, switch)))
        if host:
            more = box(True, 8, margin_top=8)
            for key, title, texts in CHOICES:
                more.append(choice_row(self._window.settings, address.place_of(tab.uri), key,
                                       title, texts,
                                       lambda: tab.site_choices_changed()))
            more.append(text_button("Delete what this site stored here", self._forget,
                                    halign=Gtk.Align.START))
            content.append(Gtk.Expander(label="What this site may do", child=more))
        return content

    def _forget(self):
        self._popover.popdown()
        window, domain, tab = self._window, self._domain, self._tab

        def done(ok):
            window.toast(f"Deleted. You are signed out of {domain}" if ok else
                         "That did not work")
            if ok:
                tab.reload(fresh=True)

        window.ask(f"Delete what {domain} stored?", "This signs you out there and removes its "
                   "cookies and files from this computer.", "Delete",
                   lambda: window.engine.forget_site(domain, done))

    def _show_certificate(self):
        from .certificate import Certificate
        self._popover.popdown()
        Certificate(self._window, self._tab.view, self._domain).present()
