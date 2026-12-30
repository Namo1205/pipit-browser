"""The results of checking the saved passwords, inside their window."""

from gi.repository import GLib, Gtk

from ..core import password_check
from .logins import site_name
from .widgets import box, clear, label, scrolled, short_label, text_button

LEAK_TEXT = ("Pipit asks the service Have I Been Pwned (api.pwnedpasswords.com), which collects "
             "leaked passwords. Of each password only five characters of a fingerprint are sent. "
             "Hundreds of other passwords share them, so nobody can tell yours, or where you use "
             "it.")


class PasswordCheck(Gtk.Box):
    def __init__(self, window, back):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10, vexpand=True)
        self._window, self._vault = window, window.vault
        self._found = box(True, 14)
        self._leak = text_button("Look for leaked ones too…", self._ask_leaks)
        self.append(scrolled(self._found, vexpand=True))
        self.append(box(spacing=8, children=(text_button("Back to the list", back), self._leak)))
        self._found.append(label("Looking…", "muted"))
        self._vault.passwords(self._show)

    def _section(self, title, rows):
        if rows:
            self._found.append(self._make_section(title, rows))

    @staticmethod
    def _make_section(title, rows):
        return box(True, 14, (label(f"{title} ({len(rows)})", "section"), *(box(True, 0, (
            short_label(f"{site_name(key.origin)}  {key.username}", 60),
            label(why, "muted", "small", wrap=True, max_width_chars=60))) for key, why in rows)))

    def _show(self, passwords):
        clear(self._found)
        same = password_check.reused(passwords)
        weak = [(key, why) for key in sorted(passwords)
                if (why := password_check.weakness(passwords[key], key.username))]
        self._section("Used more than once", [
            (key, "The same as on " + ", ".join(
                sorted({site_name(k.origin) for k in keys if k.origin != key.origin})[:4]))
            for keys in same for key in keys])
        self._section("Easy to guess", weak)
        self._found.append(label(
            f"{len(passwords)} passwords looked at on this computer." if weak or same else
            f"All {len(passwords)} passwords are different and hard to guess." if passwords else
            "There are no saved passwords yet.", "muted"))
        self._leak.set_visible(bool(passwords))
        if weak or same:
            self._found.append(label(
                "To change one, open the site and use the key in the address bar: it can create "
                "a strong password.", "muted", wrap=True, max_width_chars=60))

    # Leaks, only when the user asks for it

    def _ask_leaks(self):
        self._window.parent.ask(
            "Compare with known leaks?", LEAK_TEXT, "Compare",
            lambda: self._vault.passwords(self._ask_service), parent=self._window)

    def _ask_service(self, passwords):
        import gi
        gi.require_version("Soup", "3.0")
        from gi.repository import Soup
        self._leak.set_sensitive(False)
        session = Soup.Session(timeout=15, user_agent="Mozilla/5.0")
        wanted = {}
        for key, password in passwords.items():
            start, rest = password_check.fingerprint(password)
            wanted.setdefault(start, []).append((key, rest))
        passwords.clear()
        total, leaked, failed = len(wanted), [], []

        def next_one():
            if not wanted:
                self._show_leaks(leaked, failed)
                return
            start, items = wanted.popitem()
            self._leak.set_label(f"{total - len(wanted)} of {total}…")
            message = Soup.Message.new("GET", password_check.LEAK_SERVICE + start)
            message.get_request_headers().append("Add-Padding", "true")

            def got(_session, result):
                try:
                    data = session.send_and_read_finish(result).get_data() or b""
                    if message.get_status() != 200:
                        raise GLib.Error("Unexpected answer")
                    for key, rest in items:
                        count = password_check.leaks(rest, data.decode("ascii", "replace"))
                        if count:
                            leaked.append((key, f"Found {count:,} times in leaks. Change it."))
                except GLib.Error:
                    failed.extend(key for key, _rest in items)
                next_one()

            session.send_and_read_async(message, GLib.PRIORITY_DEFAULT, None, got)

        next_one()

    def _show_leaks(self, leaked, failed):
        """Above the rest, because these are the most urgent."""
        self._leak.set_visible(False)
        self._found.prepend(label(
            f"{len(failed)} could not be compared: no answer from the service." if failed else
            "The others are in no known leak." if leaked else
            "None of them is in a known leak.", "muted"))
        if leaked:
            self._found.prepend(self._make_section("Known from leaks", sorted(leaked)))
        self._found.get_ancestor(Gtk.ScrolledWindow).get_vadjustment().set_value(0)
