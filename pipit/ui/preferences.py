"""Settings window."""

import os

from gi.repository import Gio, GLib, Gtk

from .. import APP_ID, __version__
from ..core.settings import CUSTOM, SEARCH_ENGINES
from ..web.downloads import folder
from .widgets import box, close_on_escape, label


class Preferences(Gtk.Window):
    def __init__(self, parent, settings, on_clear, app):
        super().__init__(title="Settings", transient_for=parent, modal=True,
                         default_width=760, default_height=520, destroy_with_parent=True)
        self._settings, self._on_change = settings, app.setting_changed
        self._stack = Gtk.Stack(hexpand=True, vhomogeneous=False)
        self._rows = 0

        self._heading("Look")
        look = self._grid
        theme = Gtk.DropDown.new_from_strings(["Light", "Dark"])
        theme.set_selected(int(settings["dark_theme"]))
        theme.connect("notify::selected", lambda d, _p: self._set(
            "dark_theme", bool(d.get_selected())))
        self._add("Theme", theme)
        self._switch("Tabs at the side", "vertical_tabs", "Easier to read with many tabs.")
        self._switch("Bookmarks bar", "bookmarks_bar", "Shown once you have a bookmark.")

        self._number("Page size (%)", "default_zoom", 50, 300, "For new tabs. Ctrl++ and "
                     "Ctrl+- change one tab.", 10)

        self._heading("Search and start")
        engines = [*SEARCH_ENGINES, CUSTOM]
        engine = Gtk.DropDown.new_from_strings(engines)
        engine.set_selected(engines.index(settings["search_engine"]))
        engine.connect("notify::selected", lambda d, _p: self._set(
            "search_engine", engines[d.get_selected()]))
        self._add("Search engine", engine)
        self._text(f"Address for \"{CUSTOM}\"", "custom_search",
                   "https://example.org/?q=%s", "With %s where the search words go.")
        self._switch("Reopen tabs from last time", "restore_tabs",
                     "They stay asleep until you select them.")
        self._result(_make_default, "Make default",
                     "Links from other apps then open in Pipit.", "Default browser")

        self._heading("Downloads and typing")
        self._folder_row()
        self._switch("Ask where to save each file", "ask_download")
        self._switch("Check spelling", "spell_check",
                     "Underlines mistakes in the language of your system. Needs a restart.")

        self._heading("Memory")
        self._switch("Put background tabs to sleep", "suspend_enabled",
                     "Frees their memory. The page loads again when you return.")
        self._number("Sleep after (minutes)", "suspend_minutes", 1, 240)
        self._number("Background tabs to keep awake", "awake_tabs", 0, 50,
                     "Older ones beyond this sleep after a minute.")
        self._switch("Low memory graphics", "low_memory_graphics",
                     "Turn off if video or scrolling is slow. Needs a restart.")

        self._heading("Privacy")
        self._switch("Stay signed in everywhere", "stay_signed_in",
                     "Off is safer: logins end when Pipit closes, except on sites you choose "
                     "with the shield beside the address. Needs a restart.")
        self._switch("Offer to save passwords", "offer_passwords",
                     "Pipit asks each time. Saved ones are under Passwords in the menu.")
        self._result(on_clear, "Clear data",
                     "Deletes history, logins, cache and remembered sites. Keeps bookmarks and passwords.",
                     "Browsing data")

        self._heading("Ad blocking")
        self._switch("Block ads and trackers", "block_ads", "Applies from the next page load.")
        self._switch("Update ad filters weekly", "update_filters",
                     "Contacts easylist.to when Pipit starts.")
        self._result(app.update_filters, "Update now", "EasyList, EasyPrivacy and your extra list.",
                     "Ad filters")
        self._text("Extra ad filter list", "blocklist_url", "https://…",
                   "Optional. For advanced users.")

        self._heading("Updates")
        self._add("Version", label(__version__))
        self._switch("Check for a new version daily", "check_updates",
                     "Asks github.com for a small file. Pipit's maker sees only how many people "
                     "did that, not who. GitHub sees your network address, as with any visit.")
        self._result(app.updates.check_now, "Check now", "", "New version")

        if app.profiles.all()[1:]:
            look.attach(label(
                "Theme, graphics, ad filters and updates are the same for all profiles.",
                "muted", wrap=True, max_width_chars=50, margin_top=8), 0, 99, 2, 1)
        side = Gtk.StackSidebar(stack=self._stack, width_request=190)
        self.set_child(box(children=(side, self._stack)))
        close_on_escape(self)

    def _heading(self, text):
        self._grid = Gtk.Grid(row_spacing=16, column_spacing=24, margin_top=24, margin_bottom=24,
                              margin_start=28, margin_end=28)
        self._stack.add_titled(Gtk.ScrolledWindow(
            child=self._grid, hscrollbar_policy=Gtk.PolicyType.NEVER), text, text)
        self._rows = 0

    def _text(self, title, key, example, detail):
        entry = Gtk.Entry(text=self._settings[key], width_chars=26, placeholder_text=example)
        entry.connect("changed", lambda e: self._set(key, e.get_text().strip()))
        self._add(title, entry, detail)

    def _folder_row(self):
        button = Gtk.Button(label=os.path.basename(folder(self._settings)),
                            tooltip_text=folder(self._settings))

        def chosen(dialog, result):
            try:
                path = dialog.select_folder_finish(result).get_path()
            except GLib.Error:
                return  # Cancelled.
            self._set("downloads_folder", path or "")
            button.set_label(os.path.basename(folder(self._settings)))
            button.set_tooltip_text(folder(self._settings))

        button.connect("clicked", lambda _b: Gtk.FileDialog(
            title="Folder for downloads").select_folder(self, None, chosen))
        self._add("Save files in", button)

    def _number(self, title, key, low, high, detail="", step=1):
        spin = Gtk.SpinButton.new_with_range(low, high, step)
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
