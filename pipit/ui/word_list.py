"""Editor for the user's own search words."""

from gi.repository import Gtk

from .discard import discard
from .widgets import box, icon_button, text_button


class WordList(Gtk.Box):
    def __init__(self, words, changed):
        """`words` maps a word to an address with %s; `changed(words)` after each valid change."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._changed = changed
        self._entries = []
        self._rows = box(True, 6)
        self.append(self._rows)
        self.append(text_button("Add a word", self.add, halign=Gtk.Align.START))
        for word, url in words.items():
            self.add(word, url)

    def add(self, word="", url=""):
        name = Gtk.Entry(text=word, width_chars=8, max_width_chars=8, placeholder_text="Word")
        target = Gtk.Entry(text=url, hexpand=True,
                           placeholder_text="https://example.org/search?q=%s")
        pair = name, target
        row = box(spacing=6, children=(name, target, icon_button(
            "close", "Remove", lambda: self._remove(pair, row))))
        for entry in pair:
            entry.connect("changed", lambda _e: self._save())
        self._entries.append(pair)
        self._rows.append(row)
        if not word:
            name.grab_focus()

    def _remove(self, pair, row):
        self._entries.remove(pair)
        self._rows.remove(row)
        discard(row)
        self._save()

    def _save(self):
        found = {}
        for name, target in self._entries:
            word, url = name.get_text().strip().lower(), target.get_text().strip()
            if word and " " not in word and url.startswith("https://") and "%s" in url:
                found[word] = url
        self._changed(found)

