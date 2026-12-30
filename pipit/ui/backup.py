"""Window to save everything into one locked file, or to bring it back."""

from gi.repository import Gio, GLib, Gtk

from .. import background
from ..core import backup
from ..core.logins import Key
from ..core.settings import DEFAULTS
from .widgets import box, as_dialog, label, text_button

SAVE_TEXT = ("One file with your bookmarks, history, settings, pages to read, sites on the start "
             "page, groups and add-ons. It is encrypted with a password that you choose. Without "
             "that password nobody can open the file, not even you.")
BACK_TEXT = ("Open a file that Pipit saved. Bookmarks, history and passwords are added to those "
             "you have now. Settings are replaced, except those for downloads, warnings and "
             "updates. Add-ons come back turned off.")

# Not taken from a file, because a file from somebody else could weaken Pipit with them.
KEPT = "downloads_folder", "open_kinds", "blocklist_url", "warn_dangerous", "check_updates"


class Backup(Gtk.Window):
    def __init__(self, parent, restore=False):
        super().__init__(title="Bring everything back" if restore else "Save everything",
                         transient_for=parent, modal=True, resizable=False,
                         destroy_with_parent=True)
        self._parent, self._profile = parent, parent.profile
        self.password = Gtk.PasswordEntry(placeholder_text="Password for the file",
                                          show_peek_icon=True, width_chars=34)
        self.again = Gtk.PasswordEntry(placeholder_text="The same again", visible=not restore)
        self.with_logins = Gtk.CheckButton(label="Also my saved passwords, addresses and cards",
                                           visible=not restore)
        self.note = label("", "muted", wrap=True, max_width_chars=46)
        self._go = text_button("Open a file…" if restore else "Save…",
                               self._pick if restore else self._check, "suggested-action",
                               halign=Gtk.Align.END)
        self.set_child(box(True, 12, (
            label(BACK_TEXT if restore else SAVE_TEXT, "muted", wrap=True, max_width_chars=46),
            self.password, self.again, self.with_logins, self.note, self._go),
            margin_top=20, margin_bottom=20, margin_start=24, margin_end=24))
        as_dialog(self)

    def _busy(self, text):
        self.note.set_text(text)
        self._go.set_sensitive(False)

    def _failed(self, text):
        self.note.set_text(text)
        self._go.set_sensitive(True)

    @staticmethod
    def _in_thread(work, done):
        """GnuPG takes a second on purpose, against guessing."""
        def run():
            try:
                return work(), ""
            except Exception as error:  # Whatever a damaged file causes, the window says so.
                return None, getattr(error, "message", "") or str(error)

        background.start(run, lambda result: done(*result))

    # Saving

    def _check(self):
        password = self.password.get_text()
        if len(password) < 8:
            self._failed("Choose a password with at least 8 characters.")
        elif password != self.again.get_text():
            self._failed("The two passwords are not the same.")
        elif self.with_logins.get_active():
            self._profile.vault.unlock(lambda opened, error: self._read_logins({}, None)
                                       if opened else self._failed(error or "Not unlocked."))
        else:
            self._choose({})

    def _read_logins(self, found, waiting):
        """One after the other: {key: password}, then on to the file."""
        vault = self._profile.vault
        waiting = [*vault.keys(), *vault.details("pipit:address"), *vault.details("pipit:card")] \
            if waiting is None else waiting
        if not waiting:
            self._choose({"passwords": [[*key, text] for key, text in found.items()]})
            return
        key = waiting.pop()

        def got(text, _error):
            if text:
                found[key] = text
            self._read_logins(found, waiting)

        vault.password(key, got)

    def contents(self):
        """What a file holds besides the passwords."""
        profile = self._profile
        return {"settings": {key: profile.settings[key] for key in DEFAULTS},
                "bookmarks": profile.bookmarks.all(), "history": profile.history.recent(count=5000),
                "reading": profile.reading_list.all(), "groups": profile.put_away.all(),
                "shortcuts": profile.shortcuts.all(), "scripts": profile.scripts.all()}

    def _choose(self, logins):
        def chosen(dialog, result):
            try:
                file = dialog.save_finish(result)
            except GLib.Error:
                return  # Cancelled.
            self._busy("Saving…")
            password, contents = self.password.get_text(), {**self.contents(), **logins}

            def work():
                file.replace_contents(backup.lock(contents, password), None, False,
                                      Gio.FileCreateFlags.PRIVATE, None)

            def done(_result, error):
                if error:
                    self._failed(error)
                else:
                    self._parent.toast(f"Saved as {file.get_basename()}")
                    self.close()

            self._in_thread(work, done)

        Gtk.FileDialog(title="Save everything", initial_name="Pipit backup.gpg").save(
            self, None, chosen)

    # Bringing it back

    def _pick(self):
        def chosen(dialog, result):
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return  # Cancelled.
            self._busy("Opening…")
            password = self.password.get_text()

            def work():
                _ok, data, _tag = file.load_contents(None)
                return backup.unlock(bytes(data), password)

            self._in_thread(work, lambda found, error: self.restore(found) if found
                            else self._failed(error))

        if not self.password.get_text():
            self._failed("Type the password of the file first.")
            return
        Gtk.FileDialog(title="Open a backup").open(self, None, chosen)

    def restore(self, found):
        """Add what a file holds, and replace the settings."""
        profile, count, off = self._profile, 0, 0
        wrong = [part for part in found if part not in ("settings",)
                 and not isinstance(found[part], list)]
        for part in wrong:
            del found[part]
        for key, value in (found.get("settings") or {}).items():
            if key in DEFAULTS and key not in KEPT:
                profile.settings.put_checked(key, value)
        marks = [b for b in found.get("bookmarks", ()) if isinstance(b, dict) and b.get("url")]
        count += profile.bookmarks.add_all(marks)[0]
        pages = [i for i in found.get("history", ()) if isinstance(i, dict)
                 and isinstance(i.get("url"), str) and isinstance(i.get("time"), (int, float))]
        profile.history.add_all([{**i, "title": str(i.get("title") or i["url"])} for i in pages])
        for part, kept in (("reading", profile.reading_list), ("groups", profile.put_away),
                           ("shortcuts", profile.shortcuts)):
            known = kept.all()
            for item in reversed(found.get(part, ())):
                if isinstance(item, dict) and item not in known:
                    kept.add({**item, "copy": ""} if part == "reading" else item)
        known = [(item["name"], item["code"]) for item in profile.scripts.all()]
        for item in found.get("scripts", ()):
            if isinstance(item, dict) and (item.get("name"), item.get("code")) not in known \
                    and item.get("kind") in ("script", "style") \
                    and isinstance(item.get("code"), str):
                profile.scripts.put({**item, "on": False})
                off += 1
        self._parent.bookmarks_changed()
        self._parent.settings_replaced()
        self._note = f"{off} add-ons, still off: see Settings" if off else ""
        logins = {Key(origin, name): text for origin, name, text in (
            entry for entry in found.get("passwords", ()) if isinstance(entry, list)
            and len(entry) == 3 and all(isinstance(t, str) for t in entry))}
        if not logins:
            self._finished(count, 0, "")
            return
        def add(opened, error):
            if not opened:
                self._finished(count, 0, error or "The passwords were left out.")
                return
            # What is saved here may be newer.
            known = {*profile.vault.keys(), *profile.vault.details("pipit:address"),
                     *profile.vault.details("pipit:card")}
            profile.vault.save({k: v for k, v in logins.items() if k not in known},
                               lambda saved, problem: self._finished(count, saved or 0, problem))

        profile.vault.unlock(add)

    def _finished(self, bookmarks, logins, problem):
        self._parent.toast(", ".join(filter(None, (
            f"Everything is back: {bookmarks} new bookmarks",
            logins and f"{logins} new passwords", self._note))))
        if problem:
            self._failed(problem)
        else:
            self.close()
