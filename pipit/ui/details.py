"""Window with saved addresses and cards."""

from gi.repository import Gtk

from ..core import details
from ..core.logins import Key
from . import secret_clipboard
from .vault_window import VaultWindow
from .widgets import box, clear, icon_button, label, scrolled, short_label, text_button

KINDS = ((details.ADDRESS, "Addresses", "person", "Add an address"),
         (details.CARD, "Cards", "card", "Add a card"))
NOTE = ("They are encrypted together with your passwords. Pipit offers them on forms and fills "
        "in nothing before you choose it. It never keeps the three digits on the back of a card.")


class Details(VaultWindow):
    LOCKED, OFFER = "Your addresses and cards are locked", "Save addresses and cards safely"

    def __init__(self, parent, vault):
        super().__init__(parent, vault, "Addresses and cards")

    def build(self):
        self._content = box(True, 6)
        return scrolled(self._content, vexpand=True)

    def empty(self):
        clear(self._content)

    def fill(self):
        clear(self._content)
        self._content.append(label(NOTE, "muted", wrap=True, max_width_chars=70,
                                   margin_bottom=8))
        for kind, title, icon, add in KINDS:
            self._content.append(label(title, "section", margin_top=8))
            rows = [self._row(kind, icon, key) for key in self.vault.details(kind)]
            if rows:
                card = box(True, children=rows)
                card.add_css_class("settings-card")
                self._content.append(card)
            self._content.append(text_button(add, lambda k=kind: self._edit(k),
                                             halign=Gtk.Align.START))

    def _row(self, kind, icon, key):
        row = box(spacing=8, children=(
            Gtk.Image(icon_name=f"pipit-{icon}-symbolic"),
            short_label(key.username, 56, hexpand=True)))
        if kind == details.CARD:
            row.append(icon_button("copy", "Copy the number", lambda: self._with(
                kind, key, lambda values: self._copy(values["number"]))))
        row.append(icon_button("edit", "Change", lambda: self._with(
            kind, key, lambda values: self._edit(kind, values, key))))
        row.append(icon_button("delete", "Delete", lambda: self.parent.ask(
            "Delete this?", f"{key.username}. This cannot be undone.", "Delete",
            lambda: self.vault.remove(key, lambda _ok, error: self.note.set_text(error)),
            parent=self)))
        row.add_css_class("settings-row")
        return row

    def _with(self, kind, key, run):
        def got(text, error):
            values = details.unpack(kind, text or "")
            if values:
                run(values)
            else:
                self.note.set_text(error or "It could not be read.")

        self.vault.password(key, got)

    def _copy(self, number):
        secret_clipboard.copy(number)
        self.note.set_text(f"Number copied. It leaves the clipboard in "
                           f"{secret_clipboard.SECONDS} seconds.")

    def _edit(self, kind, values=None, old=None):
        """The form takes the place of the list until it is saved."""
        clear(self._content)
        entries, form = {}, Gtk.Grid(row_spacing=8, column_spacing=12)
        for number, (name, title) in enumerate(details.FIELDS[kind]):
            entries[name] = Gtk.Entry(text=(values or {}).get(name, ""), hexpand=True)
            form.attach(label(title, mnemonic_widget=entries[name]), 0, number, 1, 1)
            form.attach(entries[name], 1, number, 1, 1)
        self._content.append(form)

        def save():
            checked, problem = details.clean(
                kind, {name: entry.get_text() for name, entry in entries.items()})
            if problem:
                self.note.set_text(problem)
                return
            key = Key(kind, details.title(kind, checked))
            self.vault.save({key: details.pack(checked)}, lambda count, error: saved(
                count, error, key))

        def saved(count, error, key):
            self.note.set_text("Saved." if count else error)
            if count and old and old != key:
                self.vault.remove(old, lambda _ok, problem: self.note.set_text(
                    problem or "Saved."))

        self._content.append(box(spacing=8, margin_top=6, children=(
            text_button("Back", self.fill), text_button("Save", save, "suggested-action"))))
        next(iter(entries.values())).grab_focus()
