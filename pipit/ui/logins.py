"""Key button in the address bar, and the bar that offers to save a login."""

from gi.repository import GLib, Gtk

from ..core import address, details, logins
from ..vault import NEW, OPEN
from ..web import hardening
from .widgets import box, clear, label, short_label

FORGET_SECONDS = 120
SETUP_TEXT = ("Your passwords are encrypted with one main password. Ubuntu asks for it, so Pipit "
              "never sees it. If you forget it, nobody can recover the saved passwords.")
KINDS = {"address": (details.ADDRESS, "address", "person"), "card": (details.CARD, "card", "card")}
RESULTS = {"none": "No login fields were found on this page",
           "moved": "The page changed, so nothing was filled in",
           "user": "User name filled in. Use the key again for the password"}


def site_name(origin):
    return origin.removeprefix("https://")


def _base(origin):
    return hardening.base_domain(address.host_of(origin))


class KeyButton(Gtk.MenuButton):
    """`tools` is the Logins object below."""

    def __init__(self):
        super().__init__(icon_name="pipit-key-symbolic", has_frame=False, visible=False,
                         tooltip_text="Saved passwords (Ctrl+Shift+L)")
        self.tools = None
        self._content = box(True, 8, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8,
                            width_request=300)
        self.set_popover(Gtk.Popover(child=self._content))
        self.set_create_popup_func(lambda _button: self.tools.vault.check(self._show))

    def _clear(self):
        clear(self._content)

    def _add_button(self, child, action, *classes):
        button = Gtk.Button(has_frame=bool(classes))
        button.set_child(label(child, xalign=0.5 if classes else 0)
                         if isinstance(child, str) else child)
        for name in classes:
            button.add_css_class(name)

        def clicked(_button):
            self.popdown()
            action()

        button.connect("clicked", clicked)
        self._content.append(button)
        return button

    def _show(self, state, error):
        self._clear()
        origin = self.tools.origin()
        page = self.tools.tab, origin  # What is chosen here goes into this page only.
        if error:
            self._content.append(label("Ubuntu's keyring is not available", "section"))
            self._content.append(label(error, "muted", wrap=True, max_width_chars=40))
            return
        if state != OPEN:
            new = state == NEW
            self._content.append(label("Save passwords safely" if new else
                                       "Your passwords are locked", "section"))
            self._content.append(label(
                SETUP_TEXT if new else "They lock after 10 minutes without use, and when Pipit "
                "closes.", "muted", wrap=True, max_width_chars=40))
            self._add_button("Choose a main password" if new else "Unlock",
                             self.tools.unlock_and_show, "suggested-action").grab_focus()
            return
        if self.tools.detail:
            self._show_details(page, *KINDS[self.tools.detail])
            return
        own, related = self.tools.matching(origin)
        self._content.append(label(
            f"Passwords for {site_name(origin)}" if own or related else
            f"Nothing saved for {site_name(origin)}" if origin else
            "Passwords only work on encrypted pages", "section"))
        first = None
        for key in own + related:
            text = [short_label(key.username or "(no user name)", 34)]
            if key in related:
                text.append(short_label(f"Saved for {site_name(key.origin)}", 38, "muted"))
            button = self._add_button(box(True, 0, text), lambda k=key: self.tools.fill(k, page))
            first = first or button
        self._content.append(Gtk.Separator())
        if origin:
            self._add_button("Create a strong password", lambda: self.tools.create(page))
        last = self._add_button("All passwords…", self.tools.show_all)
        (first or last).grab_focus()

    def _show_details(self, page, kind, name, _icon):
        """Addresses or cards for the form on the page."""
        known = self.tools.vault.details(kind)
        self._content.append(label(f"Fill in {'an' if name[0] == 'a' else 'a'} {name}" if known
                                   else f"No {name} saved yet", "section"))
        first = None
        for key in known:
            button = self._add_button(short_label(key.username, 40),
                                      lambda k=key: self.tools.fill_details(k, page))
            first = first or button
        self._content.append(Gtk.Separator())
        last = self._add_button("Addresses and cards…", self.tools.show_details)
        (first or last).grab_focus()


class SaveBar(Gtk.Box):
    def __init__(self, on_save, on_never, on_close):
        super().__init__(spacing=8, visible=False)
        self.add_css_class("password-notice")
        self._text = label("", hexpand=True, wrap=True)
        self.username = Gtk.Entry(placeholder_text="User name or email", width_chars=22,
                                  valign=Gtk.Align.CENTER)
        self.append(self._text)
        self.append(self.username)
        for text, action in (("Never here", on_never), ("Not now", on_close), ("Save", on_save)):
            button = Gtk.Button(label=text, valign=Gtk.Align.CENTER, focus_on_click=False)
            button.connect("clicked", lambda _b, run=action: run())
            self.append(button)
        button.add_css_class("suggested-action")

    def ask(self, key):
        self._text.set_text(f"Save this password for {site_name(key.origin)}?")
        self.username.set_text(key.username)
        self.set_visible(True)


class Logins:
    """Saved logins for one window: offering, saving and filling."""

    def __init__(self, window, vault, button):
        self.vault = vault
        self._window = window
        self._button = button
        button.tools = self
        self.bar = SaveBar(self._save, self._never, self.forget)
        self._pending = None  # (Key, password) waiting for an answer
        self._timer = 0

    @property
    def tab(self):
        return self._window.tabs.current

    def origin(self):
        return self.tab.login_origin if self.tab else ""

    def _still_there(self, page):
        """Is `page`, a tab and its site, still what the user sees? A page may close its tab
        or open another one while the list of passwords is shown."""
        tab, origin = page
        if origin and tab is self.tab and tab.login_origin == origin:
            return True
        self._window.toast(RESULTS["moved"])
        return False

    @property
    def detail(self):
        """The page has a form for an "address" or a "card" in use, or an empty text."""
        tab = self._window.tabs.current
        return tab.detail_field if tab and self._window.settings["offer_details"] else ""

    def update(self, tab):
        detail = self.detail
        self._button.set_visible(bool((tab.login_field or detail) and tab.login_origin))
        self._button.set_icon_name(
            f"pipit-{KINDS[detail][2] if detail else 'key'}-symbolic")
        self._button.set_tooltip_text(f"Fill in a saved {KINDS[detail][1]}" if detail else
                                      "Saved passwords (Ctrl+Shift+L)")

    def open(self):
        self._button.set_visible(True)
        self._button.popup()

    def unlock_and_show(self):
        self.vault.unlock(lambda opened, error: self.open() if opened else
                          self._window.toast(error) if error else None)

    def show_all(self, check=False):
        from .passwords import Passwords
        Passwords(self._window, self.vault, check).present()

    def show_details(self):
        self._window.show_details()

    def matching(self, origin):
        """Logins saved for exactly this site, and for others of the same owner."""
        if not origin:
            return [], []
        keys, base = self.vault.keys(), _base(origin)
        return ([k for k in keys if k.origin == origin],
                [k for k in keys if k.origin != origin and k.origin.startswith("https://")
                 and origin.startswith("https://") and _base(k.origin) == base])

    # Filling

    def fill(self, key, page):
        """`page` is the (tab, site) that the user chose this login for."""
        tab, origin = page

        def finished(outcome):
            if outcome in RESULTS:
                self._window.toast(RESULTS[outcome])

        def loaded(password, error):
            if password is None:
                self._window.toast(error or "The password could not be read")
            elif self._still_there(page):
                self._window.settings.trust_password_site(_base(origin))
                tab.fill_login(logins.Key(origin, key.username), password, finished)

        if self._still_there(page):
            self.vault.password(key, loaded)

    def fill_details(self, key, page):
        """An address or a card."""
        tab = page[0]

        def finished(count):
            if count < 1:
                self._window.toast("No fields for this were found on this page" if not count else
                                   RESULTS["moved"])

        def loaded(text, error):
            values = details.unpack(key.origin, text or "")
            if not values:
                self._window.toast(error or "It could not be read")
            elif self._still_there(page):
                tab.fill_details(details.for_form(key.origin, values), finished)

        if self._still_there(page):
            self.vault.password(key, loaded)

    def create(self, page):
        """Fill in a new password and offer at once to save it."""
        (tab, origin), password = page, logins.new_password()

        def finished(outcome):
            if outcome.startswith("filled"):
                self._ask(logins.Key(origin, outcome.partition(" ")[2]), password)
            else:
                self._window.toast("No field for a new password was found on this page"
                                   if outcome == "none" else RESULTS[outcome])

        if self._still_there(page):
            tab.fill_login(logins.Key(origin, ""), password, finished, True)

    # Saving

    def typed(self, key, password):
        """A login was just sent on a page."""
        if self._window.private or not self._window.settings.offers_password(_base(key.origin)):
            return
        if key in self.vault.keys():
            self.vault.password(key, lambda known, _error: self._ask(key, password)
                                if known != password else None)
        else:
            self._ask(key, password)

    def _ask(self, key, password):
        self.forget()
        self._pending = key, password
        self._timer = GLib.timeout_add_seconds(FORGET_SECONDS, self._expired)
        self.bar.ask(key)

    def _expired(self):
        self._timer = 0
        self.forget()
        return GLib.SOURCE_REMOVE

    def forget(self):
        """Drop the password that was waiting."""
        self._pending = None
        self.bar.set_visible(False)
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _never(self):
        self._window.settings.never_save_password(_base(self._pending[0].origin))
        self.forget()

    def _save(self):
        key, password = self._pending
        key = key._replace(username=self.bar.username.get_text().strip())

        def saved(count, error):
            if count:
                self.forget()
            self._window.toast("Password saved" if count else error)

        def opened(is_open, error):
            if is_open:
                self.vault.save({key: password}, saved)
            elif error:
                self._window.toast(error)

        def checked(state, error):
            if state == NEW:
                self._window.ask("Choose a main password", SETUP_TEXT, "Continue",
                                 lambda: self.vault.unlock(opened))
            else:
                opened(False, error) if error else self.vault.unlock(opened)

        self.vault.check(checked)
