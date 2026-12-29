"""Window that brings data over from other browsers."""

import threading

from gi.repository import Gdk, GLib, Gtk

from ..core import logins, other_browsers
from .widgets import box, label

STEPS = (
    ("Chrome, Chromium, Brave",
     "Open chrome://password-manager/settings (Brave: brave://password-manager/settings) "
     "and choose Download file next to Export passwords."),
    ("Edge", "Open edge://wallet/passwords, press ⋯ and choose Export passwords."),
    ("Firefox", "Open about:logins, press ⋯ at the top right and choose Export passwords."),
)


class ImportData(Gtk.Window):
    """`parent` is the browser window."""

    def __init__(self, parent, vault):
        super().__init__(title="Import from another browser", transient_for=parent, modal=True,
                         default_width=600, destroy_with_parent=True)
        self._parent, self._vault = parent, vault
        content = box(True, 10, margin_top=16, margin_bottom=20, margin_start=24, margin_end=24)
        content.append(label("Bookmarks and history", "section"))
        profiles = other_browsers.find()
        for profile in profiles:
            content.append(self._profile_row(profile))
        content.append(label(
            "Read on this computer only. The other browser is not changed." if profiles else
            "No other browser was found for this user.", "muted", wrap=True))

        content.append(label("Passwords", "section", margin_top=12))
        content.append(label(
            "Other browsers keep passwords encrypted, so ask that browser to export them to a "
            "file, then choose the file here.", wrap=True, max_width_chars=60))
        for name, steps in STEPS:
            content.append(box(True, 0, (label(name), label(steps, "muted", wrap=True,
                                                            selectable=True, max_width_chars=60))))
        choose = Gtk.Button(label="Choose password file…", halign=Gtk.Align.START)
        choose.add_css_class("suggested-action")
        choose.connect("clicked", lambda _b: self._choose())
        content.append(choose)
        self.note = label("", wrap=True, max_width_chars=60)
        content.append(self.note)
        content.append(label("Not copied", "section", margin_top=12))
        content.append(label("Signed-in sessions, extensions, payment cards and open tabs. "
                             "Sign in once on each site.", "muted", wrap=True, max_width_chars=60))
        self.set_child(Gtk.ScrolledWindow(
            child=content, hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True, max_content_height=640))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape
                     and (self.close() or True))
        self.add_controller(keys)

    # Bookmarks and history

    def _profile_row(self, profile):
        button = Gtk.Button(label="Import")
        button.connect("clicked", lambda _b: self._read(profile, button))
        return box(spacing=12, children=(label(profile.name, hexpand=True), button))

    def _read(self, profile, button):
        button.set_sensitive(False)
        button.set_label("Reading…")

        def work():
            found = None
            try:
                found = other_browsers.read(profile)
                icons = other_browsers.icons(profile, [b["url"] for b in found[0]])
            except Exception as error:  # Any damaged or unknown file format.
                print(f"pipit: could not read {profile.folder}: {error}")
                icons = {}
            GLib.idle_add(finished, found, icons)

        def finished(found, icons):
            if found is None:
                button.set_label("Could not be read")
            else:
                bookmarks, moved = self._parent.bookmarks.add_all(found[0])
                pages = self._parent.profile.history.add_all(found[1])
                for url, picture in icons.items():
                    self._parent.icons.store(url, picture)
                self._parent.bookmarks_changed()
                folders = f", {moved} put in folders" if moved else ""
                button.set_label(f"{bookmarks} bookmarks{folders}, {pages} pages added")
            return GLib.SOURCE_REMOVE

        threading.Thread(target=work, daemon=True).start()

    # Passwords

    def _choose(self):
        def chosen(dialog, result):
            try:
                self.import_file(dialog.open_finish(result))
            except GLib.Error as error:
                if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    self.note.set_text(error.message)
        Gtk.FileDialog(title="Password file from another browser").open(self, None, chosen)

    def import_file(self, file):
        try:
            _ok, data, _tag = file.load_contents(None)
            found, skipped = logins.read_export(data.decode("utf-8"))
        except GLib.Error as error:
            self.note.set_text(error.message)
            return
        except ValueError as error:
            self.note.set_text("This is not a text file." if isinstance(error, UnicodeDecodeError)
                               else str(error))
            return

        def opened(is_open, error):
            if not is_open:
                self.note.set_text(error or "Nothing was imported: the passwords stayed locked.")
                return
            known = set(self._vault.keys())
            new = {key: text for key, text in found.items() if key not in known}
            kept = len(found) - len(new)
            self._vault.save(new, lambda count, error: finished(count, kept, error))

        def finished(count, kept, error):
            if count is None:
                self.note.set_text(error)
                return
            parts = [f"{count} passwords added"]
            if kept:
                parts.append(f"{kept} were already in Pipit and kept as they are")
            if skipped:
                parts.append(f"{skipped} left out (no password, or not a website)")
            self.note.set_text(". ".join(parts) + ".")
            self._offer_delete(file)

        self._vault.unlock(opened)

    def _offer_delete(self, file):
        def delete():
            try:
                file.delete(None)
                self.note.set_text(self.note.get_text() + " The file was deleted.")
            except GLib.Error as error:
                self.note.set_text(f"The file could not be deleted: {error.message}")

        self._parent.ask(
            "Delete the exported file?", f"{file.get_basename()} holds your passwords without "
            "any protection. Anyone who opens it can read them all.", "Delete file", delete,
            parent=self)
