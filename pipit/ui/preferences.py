"""Settings window."""

from gi.repository import Gio, GLib, Gtk

from .. import APP_ID
from ..core.settings import SEARCH_ENGINES
from .widgets import label


class Preferences(Gtk.Window):
    def __init__(self, parent, settings, on_clear, on_update_list, on_change):
        """`on_change(key)` runs after a setting has changed."""
        super().__init__(title="Settings", transient_for=parent, modal=True, resizable=False,
                         destroy_with_parent=True)
        self._settings, self._on_change = settings, on_change
        self._grid = Gtk.Grid(row_spacing=14, column_spacing=24, margin_top=12,
                              margin_bottom=24, margin_start=24, margin_end=24)
        self._rows = 0

        self._heading("Look")
        theme = Gtk.DropDown.new_from_strings(["Light", "Dark"])
        theme.set_selected(int(settings["dark_theme"]))
        theme.connect("notify::selected", lambda d, _p: self._set(
            "dark_theme", bool(d.get_selected())))
        self._add("Theme", theme)
        self._switch("Tabs at the side", "vertical_tabs", "Easier to read with many tabs.")
        self._switch("Bookmarks bar", "bookmarks_bar", "Shown once you have a bookmark.")

        self._heading("Search and start")
        engines = list(SEARCH_ENGINES)
        engine = Gtk.DropDown.new_from_strings(engines)
        engine.set_selected(engines.index(settings["search_engine"]))
        engine.connect("notify::selected", lambda d, _p: self._set(
            "search_engine", engines[d.get_selected()]))
        self._add("Search engine", engine)
        self._switch("Reopen tabs from last time", "restore_tabs",
                     "They stay asleep until you select them.")
        self._result(_make_default, "Make default",
                     "Links from other apps then open in Pipit.", "Default browser")

        self._heading("Memory")
        self._switch("Put background tabs to sleep", "suspend_enabled",
                     "Frees their memory. The page loads again when you return.")
        self._number("Sleep after (minutes)", "suspend_minutes", 1, 240)
        self._number("Background tabs to keep awake", "awake_tabs", 0, 50,
                     "Older ones beyond this sleep after a minute.")
        self._switch("Low memory graphics", "low_memory_graphics",
                     "Turn off if video or scrolling is slow. Needs a restart.")

        self._heading("Privacy")
        self._switch("Stay signed in after closing", "stay_signed_in",
                     "Off is safer: logins are kept in memory only. Needs a restart.")
        self._switch("Offer to save passwords", "offer_passwords",
                     "Pipit asks each time. Saved ones are under Passwords in the menu.")
        self._result(on_clear, "Clear data",
                     "Deletes history, logins, cache and remembered sites. Keeps bookmarks and passwords.",
                     "Browsing data")

        self._heading("Ad blocking")
        self._switch("Block ads and trackers", "block_ads", "Applies from the next page load.")
        self._switch("Update ad filters weekly", "update_filters",
                     "Contacts easylist.to when Pipit starts.")
        self._result(on_update_list, "Update now", "EasyList, EasyPrivacy and your extra list.",
                     "Ad filters")
        url = Gtk.Entry(text=settings["blocklist_url"], width_chars=26,
                        placeholder_text="https://…")
        url.connect("changed", lambda e: self._set("blocklist_url", e.get_text().strip()))
        self._add("Extra ad filter list", url, "Optional. For advanced users.")
        self.set_child(Gtk.ScrolledWindow(
            child=self._grid, hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True, propagate_natural_width=True,
            max_content_height=600))

    def _heading(self, text):
        self._grid.attach(label(text, "section", margin_top=12), 0, self._rows, 2, 1)
        self._rows += 1

    def _number(self, title, key, low, high, detail=""):
        spin = Gtk.SpinButton.new_with_range(low, high, 1)
        spin.set_value(self._settings[key])
        spin.connect("value-changed", lambda s: self._set(key, s.get_value_as_int()))
        self._add(title, spin, detail)

    def _set(self, key, value):
        self._settings[key] = value
        self._on_change(key)

    def _add(self, title, widget, detail=""):
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True,
                       valign=Gtk.Align.CENTER)
        text.append(Gtk.Label(label=title, xalign=0))
        if detail:
            note = Gtk.Label(label=detail, xalign=0, wrap=True, max_width_chars=42)
            note.add_css_class("muted")
            text.append(note)
        widget.set_halign(Gtk.Align.END)
        widget.set_valign(Gtk.Align.CENTER)
        self._grid.attach(text, 0, self._rows, 1, 1)
        self._grid.attach(widget, 1, self._rows, 1, 1)
        self._rows += 1

    def _switch(self, title, key, detail=""):
        switch = Gtk.Switch(active=self._settings[key])
        switch.connect("notify::active", lambda s, _p: self._set(key, s.get_active()))
        self._add(title, switch, detail)

    def _result(self, action, text, detail, title):
        """A button whose outcome is reported on the button itself."""
        button = Gtk.Button(label=text)

        def finished(message):
            button.set_label(message)
            button.set_sensitive(True)

        def clicked(_button):
            button.set_sensitive(False)
            button.set_label("Working…")
            action(finished)

        button.connect("clicked", clicked)
        self._add(title, button, detail)


def _make_default(done):
    app = next((a for a in Gio.AppInfo.get_all() if a.get_id() == APP_ID + ".desktop"), None)
    if not app:
        done("Install Pipit first")
        return
    try:
        for kind in ("x-scheme-handler/http", "x-scheme-handler/https", "text/html"):
            app.set_as_default_for_type(kind)
        done("Pipit is the default")
    except GLib.Error as error:
        done(error.message[:60])
