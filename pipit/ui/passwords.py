"""Window with all saved passwords."""

from gi.repository import Gdk, Gtk

from ..core import logins
from ..vault import NEW, OPEN
from . import secret_clipboard
from .logins import SETUP_TEXT, site_name
from .widgets import box, label, short_label

HIDDEN = "••••••••"


class Passwords(Gtk.Window):
    def __init__(self, parent, vault):
        super().__init__(title="Passwords", transient_for=parent, modal=True,
                         default_width=620, default_height=520, destroy_with_parent=True)
        self._parent, self._vault = parent, vault
        self._note = label("", "muted", wrap=True, hexpand=True)
        self._stack = Gtk.Stack()

        self._heading = label("", "big-title")
        self._explain = label("", "muted", wrap=True, max_width_chars=50)
        self._open = Gtk.Button(halign=Gtk.Align.START)
        self._open.add_css_class("suggested-action")
        self._open.connect("clicked", lambda _b: self._unlock())
        self._stack.add_named(box(True, 14, (self._heading, self._explain, self._open),
                                  margin_top=40, margin_start=40, margin_end=40), "locked")

        self._search = Gtk.SearchEntry(placeholder_text="Search", hexpand=True)
        self._search.connect("search-changed", lambda _e: self._fill())
        self._search.connect("stop-search", lambda _e: self.close())
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._form = self._make_form()
        add = Gtk.Button(label="Add…")
        add.connect("clicked", lambda _b: self._form.set_visible(not self._form.get_visible()))
        import_button = Gtk.Button(label="Import…")
        import_button.connect("clicked", lambda _b: self._import())
        lock = Gtk.Button(label="Lock now")
        lock.connect("clicked", lambda _b: vault.lock())
        self._stack.add_named(box(True, 10, (
            self._search, Gtk.ScrolledWindow(child=self._list, vexpand=True), self._form,
            box(spacing=8, children=(add, import_button, lock)))), "open")
        self.set_child(box(True, 8, (self._stack, self._note), margin_top=12, margin_bottom=12,
                           margin_start=12, margin_end=12))

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        vault.on_change = self._refresh
        self.connect("close-request", self._on_close)
        self._refresh()

    def _on_close(self, _window):
        self._vault.on_change = lambda: None
        self._list.remove_all()
        return False

    def _on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _refresh(self):
        self._vault.check(self._show)

    def _show(self, state, error):
        self._note.set_text(error)
        if state == OPEN:
            self._stack.set_visible_child_name("open")
            self._fill()
            return
        self._list.remove_all()
        new = state == NEW
        self._heading.set_text("Save passwords safely" if new else "Your passwords are locked")
        self._explain.set_text(SETUP_TEXT if new else
                               "They lock after 10 minutes without use, and when Pipit closes.")
        self._open.set_label("Choose a main password" if new else "Unlock")
        self._open.set_sensitive(not error)
        self._stack.set_visible_child_name("locked")

    def _unlock(self):
        self._vault.unlock(lambda _opened, error: self._note.set_text(error))

    # The list

    def _fill(self):
        self._list.remove_all()
        self._list.set_placeholder(label("Nothing to show.", xalign=0.5, margin_top=24))
        words = self._search.get_text().lower().split()
        for key in self._vault.keys():
            if all(w in f"{key.origin} {key.username}".lower() for w in words):
                self._list.append(self._row(key))

    def _row(self, key):
        secret = short_label(HIDDEN, 24, "muted")
        names = box(True, 0, (short_label(site_name(key.origin), 40),
                              short_label(key.username or "(no user name)", 40, "muted"), secret),
                    hexpand=True)
        row = box(spacing=4, children=(names,))

        def with_password(use):
            self._vault.password(key, lambda text, error: use(text) if text is not None
                                 else self._note.set_text(error or "It could not be read."))

        def copy_password():
            def copied(text):
                secret_clipboard.copy(text)
                self._note.set_text("Password copied. It leaves the clipboard in "
                                    f"{secret_clipboard.SECONDS} seconds.")
            with_password(copied)

        def copy_name():
            self.get_clipboard().set(key.username)
            self._note.set_text("User name copied.")

        def reveal():
            if secret.get_text() != HIDDEN:
                secret.set_text(HIDDEN)
            else:
                with_password(secret.set_text)

        for icon, tip, action in (
                ("avatar-default-symbolic", "Copy user name", copy_name),
                ("edit-copy-symbolic", "Copy password", copy_password),
                ("view-reveal-symbolic", "Show or hide password", reveal),
                ("edit-delete-symbolic", "Delete", lambda: self._delete(key))):
            button = Gtk.Button(icon_name=icon, tooltip_text=tip, has_frame=False,
                                valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _b, run=action: run())
            row.append(button)
        return Gtk.ListBoxRow(child=row, activatable=False)

    def _delete(self, key):
        self._parent.ask(
            "Delete this password?", f"{key.username or 'No user name'} on "
            f"{site_name(key.origin)}. This cannot be undone.", "Delete",
            lambda: self._vault.remove(key, lambda _ok, error: self._note.set_text(error)),
            parent=self)

    # Adding

    def _make_form(self):
        site = Gtk.Entry(placeholder_text="Site, such as example.com", hexpand=True)
        name = Gtk.Entry(placeholder_text="User name or email", hexpand=True)
        password = Gtk.PasswordEntry(placeholder_text="Password", show_peek_icon=True, hexpand=True)
        create = Gtk.Button(label="Create one")
        create.connect("clicked", lambda _b: password.set_text(logins.new_password()))
        save = Gtk.Button(label="Save", halign=Gtk.Align.START)
        save.add_css_class("suggested-action")

        def saved(count, error):
            self._note.set_text("Saved." if count else error)
            if count:
                for entry in (site, name, password):
                    entry.set_text("")
                self._form.set_visible(False)

        def clicked(_button):
            text = site.get_text().strip()
            origin = logins.origin_of(text if "://" in text else "https://" + text)
            if not origin or not password.get_text():
                self._note.set_text("Enter an https:// site and a password.")
                return
            key = logins.Key(origin, name.get_text().strip())
            self._vault.save({key: password.get_text()}, saved)

        save.connect("clicked", clicked)
        return box(True, 8, (site, name, box(spacing=8, children=(password, create)), save),
                   visible=False)

    def _import(self):
        from .import_data import ImportData
        self.close()
        ImportData(self._parent, self._vault).present()
