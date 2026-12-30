"""The field for addresses and searches, in the toolbar and on the start page."""

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from ..core import address, suggest
from .suggestions import Suggestions


class AddressEntry(Gtk.Entry):
    def __init__(self, window, bar=None, **properties):
        """Suggestions open below `bar`, or below the entry itself."""
        super().__init__(input_purpose=Gtk.InputPurpose.URL, has_frame=False, **properties)
        self._window, self._bar = window, bar or self
        self._suggestions = None  # Made with the first key
        self._uri = ""            # What to show again when the user gives up
        self._own = ""            # What the user typed, while a suggestion is shown instead
        self.typed = False        # The user has changed the text
        self._updating = False
        self._deleting = False    # The last key took something away
        self.connect("activate", lambda _e: self.go())
        self.connect("changed", self._on_changed)
        menu = Gio.Menu()
        menu.append("Paste and go", "address.paste-go")
        self.set_extra_menu(menu)
        actions = Gio.SimpleActionGroup()
        paste = Gio.SimpleAction.new("paste-go", None)
        paste.connect("activate", lambda *_: self.get_clipboard().read_text_async(
            None, self._pasted))
        actions.add_action(paste)
        self.insert_action_group("address", actions)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _c: self.close_suggestions())
        self.add_controller(focus)

    def let_go(self):
        """See ui/discard.py."""
        self.insert_action_group("address", None)

    @property
    def suggestions(self):
        if not self._suggestions:
            self._suggestions = Suggestions(self._bar, self._window, self._open)
        return self._suggestions

    def close_suggestions(self):
        if self._suggestions:
            self._suggestions.close()

    @property
    def _picked(self):
        return self._suggestions.picked if self._suggestions else None

    def show_address(self, uri, domain="", force=False):
        """The page's address, unless the user is typing. `domain` is shown in bold."""
        self._uri = uri
        if force or not self.typed:
            self._put(uri)
        self._emphasise("" if self.typed else domain)

    def _put(self, text):
        self.typed = False
        if self.get_text() != text:
            self._updating = True
            self.set_text(text)
            self._updating = False

    def _emphasise(self, domain):
        """Make the site's real owner stand out from the rest of the address."""
        attributes = Pango.AttrList()
        text = self.get_text()
        parts = text.split("/", 3)
        host_end = len(parts[0]) + 2 + len(parts[2]) if len(parts) > 2 else 0
        start = text.rfind(domain, 0, host_end) if domain else -1
        if start >= 0:
            bold = Pango.attr_weight_new(Pango.Weight.BOLD)
            bold.start_index = len(text[:start].encode())
            bold.end_index = bold.start_index + len(domain.encode())
            attributes.insert(bold)
        self.set_attributes(attributes)

    # Typing

    def _on_changed(self, _entry):
        if self._updating:
            return
        self.typed = True
        self._emphasise("")
        self._own = self.get_text()
        # Later, because the cursor is not in its new place yet.
        GLib.idle_add(self._look, self._own, self._deleting, priority=GLib.PRIORITY_HIGH)

    def _look(self, text, deleting):
        """Finish the name of a known site, selected so that typing goes on over it, and
        show what else matches."""
        if self.get_text() == text and self.typed:
            window, rest = self._window, ""
            if not deleting and self.get_position() == len(text):
                rest = suggest.complete(text, window.history.hosts() + [
                    address.host_of(b["url"]) for b in window.bookmarks.all()])
            if rest:
                self._own = text + rest
                self._updating = True
                self.set_text(self._own)
                self.select_region(len(text), -1)
                self._updating = False
            self.suggestions.update(text, rest and text + rest)
        return GLib.SOURCE_REMOVE

    def _resolve(self, text):
        settings = self._window.settings
        return suggest.resolve(text, settings.search_url, settings["keywords"])

    def go(self, new_tab=False):
        """Open what was picked with the arrow keys, or what was typed."""
        picked, text = self._picked, self.get_text()
        self.typed = False
        self.close_suggestions()
        if picked:
            self._open(picked, new_tab)
        elif suggest.place_of(text)[0]:
            first = self.suggestions.first(text)
            if first:
                self._open(first, new_tab)
            else:
                self.typed = True
                self._window.toast("Nothing there matches")
        elif text.lstrip().startswith("="):
            answer = suggest.calc.evaluate(text)
            if answer:
                self._open(suggest.Suggestion("sum", "", "", answer))
        elif text.strip():
            self._open_address(self._resolve(text), new_tab)

    def _open(self, item, new_tab=False):
        """What to do with a suggestion."""
        window = self._window
        self.typed = False
        if item.kind == "place":
            self._put(item.value)
            self.typed = True
            self.grab_focus_without_selecting()
            self.set_position(-1)
            self.suggestions.update(item.value)
        elif item.kind == "tab":
            self._put(self._uri)
            item.value.browser.tabs.show(item.value)
            item.value.browser.present()
        elif item.kind == "action":
            self._put(self._uri)
            window.activate_action("win." + item.value, None)
        elif item.kind == "sum":
            window.get_clipboard().set(item.value.replace(",", ""))
            window.toast(f"{item.value} was copied")
        else:
            self._open_address(item.value, new_tab)

    def _open_address(self, uri, new_tab):
        window = self._window
        if new_tab:
            self._put(self._uri)
            window.open_tab(uri, after=window.tabs.current)
        else:
            window.tabs.current.load(uri)
            window.focus_page()

    def _pasted(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            return
        if text and text.strip():
            self.typed = False
            self._open_address(self._resolve(text), False)

    def _on_key(self, _controller, key, _code, state):
        ctrl, alt, shift = (state & mask for mask in (
            Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.ALT_MASK,
            Gdk.ModifierType.SHIFT_MASK))
        self._deleting = key in (Gdk.KEY_BackSpace, Gdk.KEY_Delete)
        if key in (Gdk.KEY_Down, Gdk.KEY_Up):
            self._pick_other(1 if key == Gdk.KEY_Down else -1)
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and (ctrl or alt):
            text = self.get_text().strip()
            if ctrl and text and not self._picked and all(c.isalnum() or c == "-" for c in text):
                self.typed = False
                self.close_suggestions()
                self._open_address(f"https://www.{text}.com", bool(alt))
            else:
                self.go(new_tab=True)
            return True
        if key == Gdk.KEY_Delete and shift and self._forget_picked():
            return True
        if key == Gdk.KEY_Escape and (self.typed or self._uri):
            self.close_suggestions()
            self._put(self._uri)
            self.select_region(0, -1)
            return True
        return False

    def _pick_other(self, offset):
        if not (self._suggestions and self._suggestions.get_visible()):
            return
        item = self._suggestions.move(offset)
        if item and isinstance(item.value, str) and item.kind not in ("action", "sum"):
            self._put(item.title if item.kind in ("search", "online") else item.value)
        else:
            self._put(self._own)
        self.typed = True
        self.set_position(-1)

    def _forget_picked(self):
        """Take a visited page out of the history."""
        picked = self._picked
        if not picked or picked.kind != "history" or self._window.private:
            return False
        self._window.history.remove(picked.value)
        self._put(self._own)
        self.typed = True
        self.suggestions.update(self._own)
        return True
