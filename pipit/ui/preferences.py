"""Settings window: one long page with sections, a list to jump to them, and a search."""

import os

from gi.repository import Gio, GLib, Gtk, Pango

from .. import APP_ID, __version__
from ..core import filenames
from ..core.settings import CHOICES, CUSTOM, DEFAULTS, LIMITS
from ..updates import ISSUES
from .menu import KNOWN
from .site_panel import CHOICES as SITE_CHOICES
from .theme import ACCENTS, THEMES
from .widgets import box, clear, as_dialog, label, scrolled, short_label, text_button

PRESETS = (  # Name, detail and what it sets
    ("Lightest", "Tabs sleep after 2 minutes, none stays awake",
     {"suspend_enabled": True, "suspend_minutes": 2, "awake_tabs": 0}),
    ("Balanced", "Tabs sleep after 10 minutes, one stays awake",
     {"suspend_enabled": True, "suspend_minutes": 10, "awake_tabs": 1}),
    ("Fast", "Tabs sleep after an hour, ten stay awake",
     {"suspend_enabled": True, "suspend_minutes": 60, "awake_tabs": 10}),
)


class Preferences(Gtk.Window):
    def __init__(self, parent, settings, app, page=""):
        """`page` is the section to start with."""
        super().__init__(title="Settings", transient_for=parent, modal=True,
                         default_width=860, default_height=620, destroy_with_parent=True)
        self._window, self._settings, self._app = parent, settings, app
        self._sections = {}  # Name -> (its box, its rows as (widget, words))
        self._content = box(True, 26, margin_top=8, margin_bottom=40, margin_start=26,
                            margin_end=26)
        self._places = Gtk.ListBox(vexpand=True)
        self._places.add_css_class("settings-list")
        self._places.connect("row-activated", lambda _l, row: self.go_to(row.name))
        self.search = Gtk.SearchEntry(placeholder_text="Search the settings")
        self.search.connect("search-changed", lambda _e: self._filter())
        self.search.connect("stop-search", lambda _e: self.close())
        self._nothing = label("No setting has these words.", "muted", visible=False)
        self._content.append(self._nothing)
        for fill in (self._look, self._pages, self._start, self._memory, self._privacy,
                     self._sites, self._ads, self._downloads, self._apps, self._add_ons,
                     self._backup, self._updates):
            fill()
        self._scroller = scrolled(self._content, hexpand=True, vexpand=True)
        side = box(True, 10, (self.search, scrolled(self._places)), width_request=210,
                   margin_top=14, margin_start=14, margin_bottom=14)
        self.set_child(box(children=(side, self._scroller)))
        self._places.select_row(self._places.get_row_at_index(0))
        as_dialog(self)
        if page:
            GLib.idle_add(lambda: self.go_to(page) and False)

    # The frame

    def _section(self, name, detail=""):
        self._rows = []
        self._card = box(True)
        self._card.add_css_class("settings-card")
        parts = [label(name, "side-title", margin_bottom=8)]
        if detail:
            parts.append(label(detail, "muted", wrap=True, max_width_chars=60, margin_bottom=8))
        section = box(True, children=(*parts, self._card))
        self._content.append(section)
        self._sections[name] = section, self._rows
        row = Gtk.ListBoxRow(child=label(name, valign=Gtk.Align.CENTER))
        row.name = name
        self._places.append(row)

    def _filter(self):
        words = self.search.get_text().lower().split()
        for name, (section, rows) in self._sections.items():
            for widget, text in rows:
                widget.set_visible(all(word in f"{name.lower()} {text}" for word in words))
            section.set_visible(any(widget.get_visible() for widget, _text in rows))
        self._scroller.get_vadjustment().set_value(0)
        self._nothing.set_visible(not any(
            section.get_visible() for section, _rows in self._sections.values()))

    def go_to(self, name):
        section, _rows = self._sections[name]
        self.search.set_text("")
        self._filter()
        found, area = section.compute_bounds(self._content)
        if found:
            self._scroller.get_vadjustment().set_value(area.get_y() - 8)
        for row in self._places:
            if row.name == name:
                self._places.select_row(row)

    def _set(self, key, value):
        self._settings[key] = value
        self._app.setting_changed(key)

    def _add(self, title, widget, detail="", below=False):
        """A row with its control at the right, or below the text."""
        text = box(True, 1, (label(title),), hexpand=True, valign=Gtk.Align.CENTER)
        if detail:
            text.append(label(detail, "muted", "small", wrap=True, max_width_chars=54))
        if not below:
            widget.set_halign(Gtk.Align.END)
            widget.set_valign(Gtk.Align.CENTER)
        row = box(below, 8 if below else 20, (text, widget))
        row.add_css_class("settings-row")
        self._card.append(row)
        self._rows.append((row, f"{title} {detail}".lower()))
        return widget

    # Kinds of rows

    def _switch(self, title, key, detail=""):
        switch = Gtk.Switch(active=self._settings[key])
        switch.connect("notify::active", lambda s, _p: self._set(key, s.get_active()))
        return self._add(title, switch, detail)

    def _choice(self, title, key, detail="", names=None):
        """`names` maps the values to texts, if they differ."""
        values = list(names or CHOICES[key])
        pick = Gtk.DropDown.new_from_strings([names[v] if names else v for v in values])
        pick.set_selected(values.index(self._settings[key]))
        pick.connect("notify::selected", lambda d, _p: self._set(key, values[d.get_selected()]))
        return self._add(title, pick, detail)

    def _number(self, title, key, detail="", step=1):
        spin = Gtk.SpinButton.new_with_range(*LIMITS[key], step)
        spin.set_value(self._settings[key])
        spin.connect("value-changed", lambda s: self._set(key, s.get_value_as_int()))
        return self._add(title, spin, detail)

    def _text(self, title, key, example="", detail="", read=None, write=None):
        """`read` and `write` turn the setting into a text and back."""
        entry = Gtk.Entry(text=(write or str)(self._settings[key]), width_chars=26,
                          placeholder_text=example)
        entry.connect("changed", lambda e: self._set(key, (read or str)(e.get_text().strip())))
        return self._add(title, entry, detail)

    def _button(self, title, text, run, detail=""):
        return self._add(title, text_button(text, run), detail)

    def _result(self, title, text, action, detail=""):
        """A button whose outcome is reported on the button itself."""
        def finished(message):
            button.set_label(message)
            button.set_sensitive(True)

        def clicked():
            button.set_sensitive(False)
            button.set_label("Working…")
            action(finished)

        button = text_button(text, clicked)
        return self._add(title, button, detail)

    # The sections

    def _look(self):
        shared = "For all profiles." if self._app.profiles.all()[1:] else ""
        self._section("Look")
        self._choice("Theme", "theme", shared, THEMES)
        colours, first = box(spacing=6), None
        for name, (light, _dark) in ACCENTS.items():
            dot = label("", "dot", halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            dot.add_css_class(f"accent-{name.lower()}")
            pick = Gtk.ToggleButton(child=dot, group=first, tooltip_text=name, has_frame=False,
                                    active=self._settings["accent"] == name)
            pick.add_css_class("colour")
            pick.connect("toggled", lambda b, n=name: b.get_active() and self._set("accent", n))
            first = first or pick
            colours.append(pick)
        self._add("Colour", colours, shared)
        self._switch("Tabs at the side", "vertical_tabs", "Easier to read with many tabs.")
        self._switch("Rail", "side_rail", "Buttons for tabs, bookmarks, history and memory.")
        self._choice("Rail and panels are", "side_right",
                     names={False: "At the left", True: "At the right"})
        self._switch("Bookmarks bar", "bookmarks_bar", "Shown once you have a bookmark.")
        self._switch("Pictures of tabs", "tab_previews",
                     "When the pointer rests on a tab. Sleeping tabs show only their title.")
        self._add("Buttons beside the address", self._button_picks(),
                  "Everything else stays in the menu.", below=True)
        self._switch("Home button", "home_button")
        self._text("Home page", "home_page", "The start page", "Also for Alt+Home.")
        ground = self._choice("Ground of the start page", "start_ground",
                              "The start page itself has more choices, at its end.")
        ground.connect("notify::selected", lambda *_: self._set("start_picture", False))

    def _button_picks(self):
        """One for each entry of the main menu."""
        picks = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6,
                            min_children_per_line=4, row_spacing=4, column_spacing=4,
                            homogeneous=True)

        def toggled(button, name):
            others = [n for n in self._settings["toolbar_buttons"] if n != name]
            self._set("toolbar_buttons", [*others, name] if button.get_active() else others)

        for name, (icon, text) in KNOWN.items():
            pick = Gtk.ToggleButton(
                active=name in self._settings["toolbar_buttons"], tooltip_text=text,
                child=box(True, 4, (Gtk.Image(icon_name=f"pipit-{icon}-symbolic"),
                                    short_label(text.rstrip("…"), 10, "small", xalign=0.5))))
            pick.connect("toggled", toggled, name)
            picks.append(pick)
        return picks

    def _pages(self):
        self._section("Pages")
        self._number("Page size (%)", "default_zoom", "Ctrl with +, - or the mouse wheel changes "
                     "it for one site.", 10)
        font = Gtk.FontDialogButton(dialog=Gtk.FontDialog(), level=Gtk.FontLevel.FAMILY)
        font.set_font_desc(Pango.FontDescription.from_string(
            self._settings["font_family"] or "Serif"))
        font.connect("notify::font-desc", lambda b, _p: self._set(
            "font_family", b.get_font_desc().get_family() or ""))
        self._add("Font", font, "For pages that do not bring their own.")
        self._number("Size of text", "font_size")
        self._number("Smallest text", "minimum_font_size", "0 lets pages decide.")
        self._choice("Films and sound", "autoplay", names={
            "allow": "May start by themselves", "silent": "May start without sound",
            "never": "Only when I press play"})
        self._text("Languages for pages", "languages", "en, hi", "The first one is asked for "
                   "first. Empty means the language of your system.",
                   lambda text: [part.strip() for part in text.split(",") if part.strip()],
                   ", ".join)
        self._switch("Check spelling", "spell_check", "Underlines mistakes in the language of "
                     "your system. From the next start.")
        self._switch("Offer to translate", "offer_translation", "A button beside the address of "
                     "pages in a language you do not read. Nothing is sent before you press it.")
        self._switch("Strong outline", "focus_outline",
                     "Around what the keyboard is on, for using pages without a mouse.")
        self._switch("Swipe with two fingers", "swipe_back", "Goes back and forward on a "
                     "touchpad. Keeps a picture of each page for this, which takes memory.")
        self._choice("Email links", "mail_site", "Where to write when you click an email address.",
                     {**{name: name for name in CHOICES["mail_site"]}, "": "Ubuntu's program"})
        self._text(f"Email site for \"{CUSTOM}\"", "custom_mail",
                   "https://mail.example.org/?to=%s", "With %s where the email link goes.")
        self._choice("Reading view: letters", "reading_font",
                     names={"serif": "With serifs", "sans-serif": "Without serifs"})
        self._number("Reading view: size", "reading_size")
        self._choice("Reading view: ground", "reading_ground", names={
            "like Pipit": "Like Pipit", "light": "Light", "sepia": "Paper", "dark": "Dark"})

    def _start(self):
        from .word_list import WordList
        self._section("Search and start")
        self._choice("Search engine", "search_engine")
        self._text(f"Address for \"{CUSTOM}\"", "custom_search", "https://example.org/?q=%s",
                   "With %s where the search words go.")
        self._switch("Suggestions from the search engine", "online_suggestions",
                     "Sends what you type in the address bar to it. Off, all suggestions come "
                     "from this computer.")
        self._add("Search words of your own", WordList(
            self._settings["keywords"], lambda words: self._set("keywords", words)),
            "Type the word, a space and what you look for. Pipit already knows w (Wikipedia), "
            "yt (YouTube), g (Google), d (DuckDuckGo), map, img, gh (GitHub) and tr "
            "(translate).", below=True)
        self._switch("Reopen tabs from last time", "restore_tabs",
                     "They stay asleep until you select them.")
        self._text("Pages to start with", "startup_pages", "example.org, example.com",
                   "Addresses with commas between them. Empty shows the start page.",
                   lambda text: [part.strip() for part in text.split(",") if part.strip()],
                   ", ".join)
        self._result("Default browser", "Make default", _make_default,
                     "Links from other apps then open in Pipit.")

    def _memory(self):
        self._section("Memory", "Sleeping tabs give their memory back. They load again when "
                      "you return to them. If your computer runs short of memory, they "
                      "sleep sooner.")
        presets, first = box(spacing=8, homogeneous=True), None
        for name, detail, values in PRESETS:
            pick = Gtk.ToggleButton(group=first, active=all(
                self._settings[key] == value for key, value in values.items()),
                child=box(True, 2, (label(name, "section", xalign=0.5), label(
                    detail, "muted", "small", wrap=True, xalign=0.5, max_width_chars=20,
                    justify=Gtk.Justification.CENTER)), margin_top=6, margin_bottom=6))
            pick.connect("toggled", lambda b, v=values: b.get_active() and self._preset(v))
            first = first or pick
            presets.append(pick)
        self._add("How much should Pipit save?", presets, below=True)
        self._controls = {
            "suspend_enabled": self._switch("Put background tabs to sleep", "suspend_enabled"),
            "suspend_minutes": self._number("Sleep after (minutes)", "suspend_minutes"),
            "awake_tabs": self._number("Background tabs to keep awake", "awake_tabs",
                                       "Older ones beyond this sleep after a minute.")}
        self._number("Memory goal (MB)", "memory_goal", "Above it, the tab you have not used for "
                     "longest goes to sleep. 0 means no goal.", 100)
        self._switch("Save more on battery", "battery_saver",
                     "Without the charger, tabs sleep in a third of the time.")
        self._choice("Graphics", "graphics", "Smooth lets the graphics chip draw pages and videos. "
                     "Least memory saves 100 to 200 MB for every open page, but large videos "
                     "stutter. From the next start.", {"auto": "Automatic", "smooth": "Smooth", "least": "Least memory"})

    def _preset(self, values):
        for key, value in values.items():
            control = self._controls[key]
            control.set_active(value) if isinstance(value, bool) else control.set_value(value)

    def _privacy(self):
        window = self._window
        self._section("Privacy and safety")
        self._button("Safety check", "Check now",
                     lambda: self._instead(window.show_safety_check),
                     "Looks at passwords, permissions, updates and lists.")
        self._switch("Warn about dangerous sites", "warn_dangerous",
                     "Compares sites with a list on your computer. Once a day the list is "
                     "fetched from raw.githubusercontent.com. The sites you visit are told to "
                     "nobody.")
        self._switch("Stay signed in everywhere", "stay_signed_in",
                     "As in other browsers. Whoever can use your computer account can use these "
                     "logins too. If off, Pipit asks when you sign in to a site, and all other "
                     "logins end when it closes.")
        self._switch("Offer to save passwords", "offer_passwords",
                     "Pipit asks each time. Saved ones are under Passwords in the menu.")
        self._switch("Offer addresses and cards", "offer_details",
                     "On forms that ask for them. Nothing is filled in before you choose it.")
        self._button("Browsing data", "Clear data…", lambda: self._instead(
            window.show_clear_data), "History, logins, stored files and more, by time.")

    def _instead(self, show):
        self.close()
        show()

    def _sites(self):
        from .site_list import SiteList
        self._section("Sites", "What you chose for single sites, and what they keep on this "
                      "computer.")
        self._add("They may ask for", self._asks(), "What is off here is refused at once, "
                  "except on sites where you allowed it.", below=True)
        self._add("Your choices", SiteList(self._window), below=True)

    def _asks(self):
        """One button for each thing a site may ask for."""
        def toggled(button, name):
            others = [n for n in self._settings["never_ask"] if n != name]
            self._set("never_ask", others if button.get_active() else [*others, name])

        picks = box(spacing=6, homogeneous=True)
        for name, title, texts in SITE_CHOICES:
            if texts[0] != "Ask":
                continue
            pick = Gtk.ToggleButton(label=title, active=name not in self._settings["never_ask"])
            pick.connect("toggled", toggled, name)
            picks.append(pick)
        return picks

    def _ads(self):
        self._section("Ad blocking")
        self._switch("Block ads and trackers", "block_ads", "Applies from the next page load.")
        self._switch("Update ad filters weekly", "update_filters",
                     "Contacts easylist.to when Pipit starts.")
        self._result("Ad filters", "Update now", self._app.update_filters,
                     "EasyList, EasyPrivacy and your extra list.")
        self._text("Extra ad filter list", "blocklist_url", "https://…",
                   "Optional. For advanced users.")

    def _downloads(self):
        from ..web.downloads import folder
        self._section("Downloads")
        button = Gtk.Button()

        def show():
            path = folder(self._settings)
            button.set_label(os.path.basename(path) or path)
            button.set_tooltip_text(path)

        def chosen(dialog, result):
            try:
                self._set("downloads_folder", dialog.select_folder_finish(result).get_path() or "")
            except GLib.Error:
                return  # Cancelled.
            show()

        button.connect("clicked", lambda _b: Gtk.FileDialog(
            title="Folder for downloads").select_folder(self, None, chosen))
        show()
        self._add("Save files in", button)
        self._switch("Ask where to save each file", "ask_download")
        self._switch("Open PDF files in Pipit", "open_pdf", "Off, they are saved like others.")
        self._text("Open when finished", "open_kinds", "ics, torrent", "Kinds of files, by their "
                   "ending. Programs never open by themselves.", _kinds, ", ".join)

    def _apps(self):
        from ..core import web_app
        self._section("Apps", "Pages that you keep as apps have their own window and their own "
                      "entry in the menu of your system. Add one with \"Keep as an app\" in "
                      "the menu.")
        profile, rows = self._window.profile, box(True, 6)

        def fill():
            clear(rows)
            for name, uri in web_app.all_of(profile.id):
                rows.append(box(spacing=8, children=(
                    short_label(name, 36, hexpand=True, tooltip_text=uri),
                    text_button("Open", lambda u=uri: (
                        self.close(), self._app.open_web_app(profile, u))),
                    text_button("Remove", lambda u=uri: (
                        web_app.remove(u, profile.id), fill())))))
            if not rows.get_first_child():
                rows.append(label("None yet.", "muted"))

        fill()
        self._add("Your apps", rows, below=True)

    def _add_ons(self):
        self._section("Add-ons", "Small scripts and styles that change pages, such as those for "
                      "Tampermonkey. They can read the pages they run on, so use only those you "
                      "trust.")
        self._button("Scripts and styles", "Open…", lambda: self._instead(
            self._window.show_add_ons), f"{len(self._window.profile.scripts.all())} added.")

    def _backup(self):
        self._section("Backup", "Pipit has no account and sends nothing to a cloud. To move to "
                      "another computer, save a file here and open it there.")
        self._button("Save everything", "Save…", lambda: self._instead(
            self._window.show_backup), "Bookmarks, settings, history and, if you want, "
            "passwords, locked with a password of your choice.")
        self._button("Bring it back", "Open…", lambda: self._instead(
            lambda: self._window.show_backup(restore=True)))
        self._button("From another browser", "Import…", lambda: self._instead(
            lambda: self._window.activate_action("win.import-data", None)),
            "Bookmarks, passwords and history of Chrome, Firefox and others.")

    def _updates(self):
        self._section("Updates")
        self._add("Version", label(__version__))
        self._switch("Check for a new version daily", "check_updates",
                     "Asks github.com for a small file. Pipit's maker sees only how many people "
                     "did that, not who. GitHub sees your network address, as with any visit.")
        self._result("New version", "Check now", self._app.updates.check_now)
        self._button("Something is wrong?", "Tell us…", lambda: self._instead(
            lambda: self._window.open_tab(ISSUES)), "Opens the page where faults and wishes are "
            "collected, on github.com. Nothing is sent by itself.")
        self._button("All settings", "Back to the start", self._ask_reset,
                     "Your data stays. Only the choices on this page change.")

    def _ask_reset(self):
        def reset():
            for key, value in DEFAULTS.items():
                if self._settings[key] != value:
                    self._set(key, value.copy() if isinstance(value, (list, dict)) else value)
            self.close()
            self._window.show_settings()

        self._window.ask("Set everything back?", "All choices in Settings become what they were "
                         "at first. Bookmarks, history, logins and passwords stay.", "Set back",
                         reset, parent=self)


def _kinds(text):
    """Endings of files from what the user typed, such as ".ics, *.PDF"."""
    return list(filter(None, (filenames.kind("a." + part.strip(" .*"))
                              for part in text.split(","))))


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
