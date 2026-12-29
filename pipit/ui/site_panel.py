"""Button beside the address: is this page safe, and what may it do?"""

from gi.repository import Gtk

from .widgets import box, label

SWITCHES = (
    ("Block ads and trackers", "Turn off if this site does not work properly.", "win.blocking"),
    ("Stay signed in on this site", "Keeps its logins on this computer when Pipit closes.",
     "win.stay-signed-in"),
    ("Show images", "Turn off to use less memory and data.", "win.images"),
    ("Run JavaScript", "Turn off for speed. Many sites need it.", "win.javascript"),
    ("Remember images and JavaScript", "Use these two choices on every visit.",
     "win.remember-site"),
    ("Keep this tab awake", "Never put it to sleep in the background.", "win.keep-awake"),
)


class SitePanel(Gtk.MenuButton):
    def __init__(self):
        super().__init__(has_frame=False, tooltip_text="Site safety and ad blocking")
        self._icon = Gtk.Image()
        self._warning = label("Not secure", "not-secure", visible=False)
        self.set_child(box(spacing=6, children=(self._icon, self._warning)))

        self._site = label("", "big-title")
        self._status = label("", "muted", wrap=True, max_width_chars=42)
        content = box(True, 12, (self._site, self._status, Gtk.Separator()), margin_top=8,
                      margin_bottom=8, margin_start=8, margin_end=8)
        for title, detail, action in SWITCHES:
            switch = Gtk.Switch(action_name=action, valign=Gtk.Align.CENTER)
            text = box(True, 0, (label(title), label(detail, "muted")), hexpand=True)
            content.append(box(spacing=24, children=(text, switch)))
        self.set_popover(Gtk.Popover(child=content))

    def show_site(self, uri, domain, insecure, blocking):
        self.set_sensitive(bool(uri))
        self._warning.set_visible(insecure)
        self._icon.set_from_icon_name(
            "system-search-symbolic" if not uri else
            "channel-insecure-symbolic" if insecure else
            "security-high-symbolic" if blocking else "security-low-symbolic")
        self._site.set_text(domain or "This page")
        if insecure:
            text = "Not encrypted. Others on the network can read what you send. " \
                   "Do not type passwords here."
        elif uri.startswith("https://"):
            text = "The connection is encrypted. Still check that this is the site you meant."
        else:
            text = "This page is on your computer."
        self._status.set_text(text)
