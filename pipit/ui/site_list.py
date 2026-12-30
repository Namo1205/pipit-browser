"""Sites with choices of their own, and what sites keep on this computer."""

from gi.repository import GLib, Gtk

from .site_panel import CHOICES, choice_row
from .discard import discard
from .widgets import box, clear, icon_button, label, short_label, show_popover, text_button

_NAMES = {key: title for key, title, _texts in CHOICES}
_NAMES.update(images="Images", javascript="JavaScript", blocking="Ad blocking")


def summary(choices):
    """One line about what was chosen for a site."""
    parts = [f"{_NAMES[key]}: {'yes' if value else 'no'}" for key, value in choices.items()
             if key in _NAMES]
    if "zoom" in choices:
        parts.append(f"Page size {choices['zoom']} %")
    return ", ".join(parts)


class SiteList(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._window = window
        self._chosen, self._stored = box(True, 2), box(True, 2)
        self._more = text_button("Show what sites keep here", self._fetch,
                                 halign=Gtk.Align.START)
        for widget in (self._chosen, self._more, self._stored):
            self.append(widget)
        self.fill()

    def fill(self):
        clear(self._chosen)
        settings = self._window.profile.settings
        sites = {host: summary(choices) for host, choices in settings.sites().items()}
        for domains, text in ((settings.signed_in_sites, "Stays signed in"),
                              (settings.never_save_sites, "Passwords are never saved")):
            for domain in domains:
                sites[domain] = ", ".join(t for t in (sites.get(domain), text) if t)
        if not sites:
            self._chosen.append(label("None yet. Use the shield beside an address, or Ctrl++ "
                                      "and Ctrl+-.", "muted"))
        for host, text in sorted(sites.items()):
            row = box(spacing=6, children=(
                box(True, 0, (short_label(host, 40), short_label(text, 52, "muted", "small")),
                    hexpand=True),))
            row.append(icon_button("edit", "Change", lambda h=host, r=row: self._edit(h, r)))
            row.append(icon_button("delete", "Back to the usual", lambda h=host: self._forget(h)))
            self._chosen.append(row)

    def _edit(self, host, row):
        content = box(True, 8, (label(host, "section"),), margin_top=8, margin_bottom=8,
                      margin_start=8, margin_end=8)
        for key, title, texts in CHOICES:
            content.append(choice_row(self._window.profile.settings, host, key, title, texts))
        popover = Gtk.Popover(child=content)
        popover.connect("closed", lambda _p: GLib.idle_add(lambda: self.fill() and False))
        show_popover(popover, row)

    def _forget(self, host):
        settings = self._window.profile.settings
        settings.forget_site(host)
        if host in settings.signed_in_sites:
            settings.stay_signed_in_on(host, False)
            if self._window.used_engine:
                self._window.engine.cookies_wanted_changed()
        self.fill()

    # What sites stored

    def _fetch(self):
        self._more.set_sensitive(False)
        self._window.engine.stored_sites(self._show)

    def _show(self, sites):
        self._more.set_visible(False)
        clear(self._stored)
        self._stored.append(label("Kept on this computer", "section", margin_top=6))
        if not sites:
            self._stored.append(label("Nothing.", "muted"))
        for name, size, _data in sites[:200]:
            row = box(spacing=8, children=(
                short_label(name, 44, hexpand=True),
                label(GLib.format_size(size) if size else "cookies", "muted", "small")))
            row.append(icon_button("delete", "Delete it and sign out there",
                                   lambda n=name, r=row: self._delete(n, r)))
            self._stored.append(row)

    def _delete(self, name, row):
        def done(ok):
            if ok and row.get_parent():
                self._stored.remove(row)
                discard(row)

        self._window.engine.forget_site(name, done)
