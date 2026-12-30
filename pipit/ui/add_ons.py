"""Window for the user's own scripts and styles for web pages."""

from gi.repository import GLib, Gtk

from ..core import scripts
from .widgets import box, clear, as_dialog, icon_button, label, scrolled, short_label, \
    text_button

ABOUT = ("Add-ons change web pages: they hide things, add buttons or change colours. Pipit runs "
         "scripts made for Tampermonkey or Greasemonkey, and styles in CSS. Extensions from "
         "Chrome's store do not work. A script can read the pages it runs on, so add only what "
         "you trust.")
EXAMPLE = {"script": "// ==UserScript==\n// @name   My script\n// @match  https://example.org/*\n"
           "// ==/UserScript==\n\n", "style": "body {\n    \n}\n"}


class AddOns(Gtk.Window):
    def __init__(self, parent, app, code=""):
        super().__init__(title="Add-ons", transient_for=parent, modal=True, default_width=680,
                         default_height=600, destroy_with_parent=True)
        self._parent, self._app = parent, app
        self._scripts = parent.profile.scripts
        self._stack = Gtk.Stack(margin_top=16, margin_bottom=16, margin_start=20, margin_end=20)
        self._list = box(True, 6)
        self._stack.add_named(box(True, 12, (
            label(ABOUT, "muted", wrap=True, max_width_chars=70),
            scrolled(self._list, vexpand=True),
            box(spacing=8, children=(
                text_button("New script", lambda: self.edit("script")),
                text_button("New style", lambda: self.edit("style")),
                text_button("Open a file…", self._open_file))))), "list")
        self._stack.add_named(self._make_editor(), "editor")
        self.set_child(self._stack)
        as_dialog(self)
        self.fill()
        if code:
            self.edit("style" if "==UserStyle==" in code else "script", code)

    def fill(self):
        clear(self._list)
        items = self._scripts.all()
        if not items:
            self._list.append(label("Nothing added yet.", "muted", margin_top=20, xalign=0.5))
        for place, item in enumerate(items):
            switch = Gtk.Switch(active=item["on"], valign=Gtk.Align.CENTER,
                                tooltip_text="Use this add-on")
            switch.connect("notify::active", lambda s, _p, n=place, i=item: self._save(
                {**i, "on": s.get_active()}, n))
            sites = ", ".join("all sites" if s == scripts.EVERYWHERE else scripts.shown(s)
                              for s in item["sites"])
            row = box(spacing=10, children=(switch, box(True, 0, (
                short_label(item["name"], 44),
                short_label(f"{item['kind'].capitalize()} for {sites or 'no site yet'}", 60,
                            "muted", "small")), hexpand=True),
                icon_button("edit", "Change", lambda n=place: self.edit(place=n)),
                icon_button("delete", "Delete", lambda n=place: self._delete(n))))
            row.add_css_class("settings-row")
            self._list.append(row)

    def _save(self, item, place=None):
        saved = self._scripts.put(item, place)
        self._app.scripts_changed(self._parent.profile)
        return saved

    def _delete(self, place):
        name = self._scripts.all()[place]["name"]

        def delete():
            self._scripts.remove(place)
            self._app.scripts_changed(self._parent.profile)
            self.fill()

        self._parent.ask(f"Delete {name}?", "This cannot be undone.", "Delete", delete,
                         parent=self)

    # The editor

    def _make_editor(self):
        self.name = Gtk.Entry(placeholder_text="Name, or empty to use the one in the text",
                              hexpand=True)
        self.sites = Gtk.Entry(placeholder_text="Sites, such as example.org, or * for all",
                               hexpand=True)
        self.code = Gtk.TextView(monospace=True, left_margin=8, right_margin=8, top_margin=8,
                                 bottom_margin=8, vexpand=True)
        self._problem = label("", "danger", visible=False, wrap=True)
        return box(True, 10, (
            self.name, self.sites, Gtk.ScrolledWindow(child=self.code, vexpand=True),
            self._problem, box(spacing=8, children=(
                text_button("Back", self._show_list),
                text_button("Save", self.accept, "suggested-action")))))

    def _show_list(self):
        self.fill()
        self._stack.set_visible_child_name("list")

    def edit(self, kind="script", code="", place=None):
        """A new one of this kind, or the one at `place`."""
        item = self._scripts.all()[place] if place is not None else {
            "kind": kind, "name": "", "sites": [], "code": code or EXAMPLE[kind], "on": True}
        self._item, self._place = item, place
        self.name.set_text(item["name"])
        self.sites.set_text(", ".join(map(scripts.shown, item["sites"])))
        self.code.get_buffer().set_text(item["code"])
        self._problem.set_visible(False)
        self._stack.set_visible_child_name("editor")

    def accept(self):
        buffer = self.code.get_buffer()
        code = buffer.get_text(*buffer.get_bounds(), False)
        wanted = [part.strip() for part in self.sites.get_text().split(",") if part.strip()]
        wrong = [part for part in wanted if not scripts.pattern(part)]
        if wrong or not wanted and not scripts.about(code)["sites"]:
            self._problem.set_text(f"This is not a site: {wrong[0]}" if wrong else
                                   "Say on which sites it should work.")
            self._problem.set_visible(True)
            return
        self._save({**self._item, "name": self.name.get_text().strip(), "sites": wanted,
                    "code": code}, self._place)
        self._show_list()
        self._parent.toast("It works from the next time a page loads")

    def _open_file(self):
        def chosen(dialog, result):
            try:
                file = dialog.open_finish(result)
                _ok, data, _tag = file.load_contents(None)
                code = bytes(data).decode("utf-8")
            except GLib.Error:
                return  # Cancelled.
            except UnicodeDecodeError:
                self._parent.report("This file is not a script or a style.")
                return
            self.edit("style" if file.get_basename().endswith(".css") else "script", code)

        Gtk.FileDialog(title="Open a script or a style").open(self, None, chosen)
