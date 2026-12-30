"""Window with all saved passwords."""

import os

from gi.repository import GLib, Gtk

from ..core import logins
from . import secret_clipboard
from .logins import site_name
from .vault_window import VaultWindow
from .widgets import box, clear, icon_button, label, scrolled, short_label, text_button

HIDDEN = "••••••••"


class Passwords(VaultWindow):
    LOCKED, OFFER = "Your passwords are locked", "Save passwords safely"

    def __init__(self, parent, vault, check=False):
        """`check` starts looking for weak ones as soon as they are open."""
        self._check_next = check
        super().__init__(parent, vault, "Passwords")

    def build(self):
        self._search = Gtk.SearchEntry(placeholder_text="Search", hexpand=True)
        self._search.connect("search-changed", lambda _e: self.fill())
        self._search.connect("stop-search", lambda _e: self.close())
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE,
                                 valign=Gtk.Align.START)
        self._list.add_css_class("settings-card")
        self._form = self._make_form()
        self._results = box(True, 10, visible=False)
        self._scroller = scrolled(self._list, vexpand=True)
        self._tools = box(spacing=8, children=(
            text_button("Add…", lambda: self._show_form(not self._form.get_visible())),
            text_button("Import…", self._import), text_button("Export…", self._export),
            text_button("Check them", self.check),
            text_button("Lock now", self.vault.lock)))
        return box(True, 10, (self._search, self._scroller, self._results, self._form,
                              self._tools))

    def empty(self):
        self._list.remove_all()
        self._show_form(False)

    def fill(self):
        if self._check_next:
            self._check_next = False
            self.check()
            return
        self._results.set_visible(False)
        for widget in (self._scroller, self._search, self._tools):
            widget.set_visible(True)
        self._list.remove_all()
        self._list.set_placeholder(label("Nothing to show.", xalign=0.5, margin_top=20,
                                         margin_bottom=20))
        words = self._search.get_text().lower().split()
        for key in self.vault.keys():
            if all(w in f"{key.origin} {key.username}".lower() for w in words):
                self._list.append(self._row(key))

    def check(self):
        from .password_check import PasswordCheck
        for widget in (self._scroller, self._search, self._form, self._tools):
            widget.set_visible(False)
        clear(self._results)
        self._results.append(PasswordCheck(self, self.fill))
        self._results.set_visible(True)

    def _row(self, key):
        secret = short_label(HIDDEN, 24, "muted")
        names = box(True, 0, (short_label(site_name(key.origin), 40),
                              short_label(key.username or "(no user name)", 40, "muted"), secret),
                    hexpand=True)
        row = box(spacing=4, children=(names,))

        def with_password(use):
            def got(text, error):
                if text is None:
                    self.note.set_text(error or "It could not be read.")
                elif self.vault.unlocked:  # It may have been locked in the meantime.
                    use(text)

            self.vault.password(key, got)

        def copy_password():
            def copied(text):
                secret_clipboard.copy(text)
                self.note.set_text("Password copied. It leaves the clipboard in "
                                   f"{secret_clipboard.SECONDS} seconds.")
            with_password(copied)

        def copy_name():
            self.get_clipboard().set(key.username)
            self.note.set_text("User name copied.")

        def reveal():
            if secret.get_text() != HIDDEN:
                secret.set_text(HIDDEN)
            else:
                with_password(secret.set_text)

        for icon, tip, action in (
                ("person", "Copy user name", copy_name), ("copy", "Copy password", copy_password),
                ("eye", "Show or hide password", reveal),
                ("edit", "Change", lambda: with_password(
                    lambda text: self._show_form(True, key, text))),
                ("delete", "Delete", lambda: self._delete(key))):
            row.append(icon_button(icon, tip, action))
        whole = Gtk.ListBoxRow(child=row, activatable=False)
        whole.add_css_class("settings-row")
        return whole

    def _delete(self, key):
        self.parent.ask(
            "Delete this password?", f"{key.username or 'No user name'} on "
            f"{site_name(key.origin)}. This cannot be undone.", "Delete",
            lambda: self.vault.remove(key, lambda _ok, error: self.note.set_text(error)),
            parent=self)

    # Adding and changing

    def _show_form(self, shown, key=None, password=""):
        """Empty, or with the login of `key` to change it."""
        self._changing = key
        for entry, text in zip(self._entries, (*(key or ("", "")), password)):
            entry.set_text(text)
        self._form.set_visible(shown)
        if shown:
            self._entries[2 if key else 0].grab_focus()

    def _make_form(self):
        site = Gtk.Entry(placeholder_text="Site, such as example.com", hexpand=True)
        name = Gtk.Entry(placeholder_text="User name or email", hexpand=True)
        password = Gtk.PasswordEntry(placeholder_text="Password", show_peek_icon=True,
                                     hexpand=True)
        self._entries = site, name, password

        def saved(count, error, key, old):
            self.note.set_text("Saved." if count else error)
            if count:
                if old not in (None, key):
                    self.vault.remove(old, lambda _ok, problem: problem
                                      and self.note.set_text(problem))
                self._show_form(False)

        def save():
            text = site.get_text().strip()
            origin = logins.origin_of(text if "://" in text else "https://" + text)
            if not origin or not password.get_text():
                self.note.set_text("Enter an https:// site and a password.")
                return
            key = logins.Key(origin, name.get_text().strip())
            self.vault.save({key: password.get_text()},
                            lambda count, error, old=self._changing: saved(
                                count, error, key, old))

        return box(True, 8, (site, name, box(spacing=8, children=(password, text_button(
            "Create one", lambda: password.set_text(logins.new_password())))),
            text_button("Save", save, "suggested-action", halign=Gtk.Align.START)),
            visible=False)

    def _export(self):
        """For another browser. The file cannot be encrypted, or that one could not read it."""
        def pick():
            Gtk.FileDialog(title="File for your passwords", initial_name="passwords.csv").save(
                self, None, chosen)

        def chosen(dialog, result):
            try:
                path = dialog.save_finish(result).get_path()
            except GLib.Error:
                return  # Cancelled.
            self.vault.passwords(lambda found: self.write(path, found))

        self.parent.ask(
            "Write your passwords into a file?", "Another browser can read that file, and so can "
            "anybody who finds it, because it is not encrypted. Delete it as soon as the other "
            "browser has your passwords.", "Choose the file…", pick, parent=self)

    def write(self, path, found):
        try:
            # Nobody else on this computer may read it, from the first moment on.
            with open(path, "w", encoding="utf-8", newline="",
                      opener=lambda name, flags: os.open(name, flags, 0o600)) as file:
                os.fchmod(file.fileno(), 0o600)
                file.write(logins.write_export(found))
            self.note.set_text(f"{len(found)} passwords written to {os.path.basename(path)}. "
                               "Delete the file when you do not need it any more.")
        except (OSError, TypeError) as error:
            self.note.set_text(getattr(error, "strerror", "")
                               or "Choose a folder on this computer.")

    def _import(self):
        from .import_data import ImportData
        self.close()
        ImportData(self.parent, self.vault).present()
