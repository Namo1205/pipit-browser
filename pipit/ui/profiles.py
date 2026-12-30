"""Profile button in the toolbar, and the window to add or change a profile."""

from gi.repository import Gtk

from ..core.profiles import COLOURS, NAME_LENGTH
from .widgets import box, clear, as_dialog, label, short_label

ABOUT = ("A profile has its own bookmarks, history, logins, passwords and settings. "
         "Use one for each person, or one for work and one for home. It is not a lock: "
         "anyone using this computer account can open every profile.")


def avatar(name, colour, *classes):
    return label(name[:1].upper(), "avatar", f"tint-{colour}", *classes, xalign=0.5,
                 valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)


class ProfileButton(Gtk.MenuButton):
    def __init__(self, window, app):
        super().__init__(has_frame=False, visible=not window.private and not window.web_app)
        self._window, self._app = window, app
        self._content = box(True, 4, width_request=250, margin_top=6, margin_bottom=6,
                            margin_start=6, margin_end=6)
        self.set_popover(Gtk.Popover(child=self._content))
        self.set_create_popup_func(lambda _button: self._fill())

    def show_profile(self):
        profile = self._window.profile
        self.set_child(avatar(profile.name, profile.colour))
        self.set_tooltip_text(f"Profile: {profile.name}")

    def _fill(self):
        clear(self._content)
        used = self._window.profile
        edit = Gtk.Button(icon_name="pipit-edit-symbolic", has_frame=False,
                          tooltip_text="Change this profile", valign=Gtk.Align.CENTER)
        edit.connect("clicked", lambda _b: self._open_editor(used.id))
        self._content.append(box(spacing=12, margin_bottom=6, children=(
            avatar(used.name, used.colour, "large"),
            box(True, 0, (short_label(used.name, 20, "section"), label("This window", "muted")),
                hexpand=True, valign=Gtk.Align.CENTER), edit)))
        others = [p for p in self._app.profiles.all() if p["id"] != used.id]
        for profile in others:
            self._add(box(spacing=12, children=(avatar(profile["name"], profile["colour"]),
                                                short_label(profile["name"], 24))),
                      lambda p=profile["id"]: self._app.show_profile(p))
        self._content.append(Gtk.Separator(margin_top=4, margin_bottom=4))
        self._add(label("Add a profile…"), self._open_editor)
        self._add(label("New window"), lambda: self._app.open_window(used))
        self._add(label("New private window"), self._window.open_private)
        self._add(label("Window for a guest"), self._app.open_guest)

    def _add(self, child, action):
        button = Gtk.Button(child=child, has_frame=False)
        button.add_css_class("menu-row")
        button.connect("clicked", lambda _b: (self.popdown(), action()))
        self._content.append(button)

    def _open_editor(self, profile_id=None):
        self.popdown()
        ProfileEditor(self._window, self._app, profile_id).present()


class ProfileEditor(Gtk.Window):
    """Adds a profile if `profile_id` is None."""

    def __init__(self, parent, app, profile_id=None):
        new = profile_id is None
        super().__init__(title="Add a profile" if new else "Change profile", modal=True,
                         transient_for=parent, resizable=False, destroy_with_parent=True)
        self._parent, self._app, self._id = parent, app, profile_id
        about = app.profiles.get(profile_id) if not new else {
            "name": "", "colour": len(app.profiles.all()) % COLOURS}
        self._colour = about["colour"]
        self.name = Gtk.Entry(text=about["name"], max_length=NAME_LENGTH, width_chars=30,
                              placeholder_text="For example: Work")
        self.name.connect("activate", lambda _e: self.accept())
        colours, first = box(spacing=8), None
        for colour in range(COLOURS):
            button = Gtk.ToggleButton(active=colour == self._colour, group=first,
                                      has_frame=False, tooltip_text=f"Colour {colour + 1}")
            button.set_child(avatar("", colour))
            button.add_css_class("colour")
            button.connect("toggled", self._on_colour, colour)
            colours.append(button)
            first = first or button
        self._error = label("", "not-secure", visible=False, wrap=True)
        buttons = box(spacing=8, margin_top=8)
        if profile_id:
            delete = Gtk.Button(label="Delete profile…")
            delete.connect("clicked", lambda _b: self._ask_delete(about["name"]))
            buttons.append(delete)
        accept = Gtk.Button(label="Add" if new else "Save", hexpand=True, halign=Gtk.Align.END)
        accept.add_css_class("suggested-action")
        accept.connect("clicked", lambda _b: self.accept())
        buttons.append(accept)
        self.set_child(box(True, 10, (
            label(ABOUT, "muted", wrap=True, max_width_chars=44),
            label("Name", margin_top=8), self.name, label("Colour"), colours, self._error,
            buttons), margin_top=20, margin_bottom=20, margin_start=24, margin_end=24))
        as_dialog(self)

    def _on_colour(self, button, colour):
        if button.get_active():
            self._colour = colour

    def _show_error(self, text):
        self._error.set_text(text)
        self._error.set_visible(bool(text))

    def accept(self):
        name = self.name.get_text()
        problem = self._app.profiles.problem(name, self._id)
        if problem:
            self._show_error(problem)
            return
        self.close()
        if self._id is None:
            self._app.show_profile(self._app.profiles.add(name, self._colour)["id"])
        else:
            self._app.change_profile(self._id, name, self._colour)

    def _ask_delete(self, name):
        self._parent.ask(
            f"Delete the profile {name}?", "Its bookmarks, history, logins, settings and saved "
            "passwords are deleted for good, and its windows close. Downloaded files stay.",
            "Delete", lambda: self._app.remove_profile(self._id, self._deleted), parent=self)

    def _deleted(self, error):
        if error:
            self._show_error(f"It was not deleted: {error}")
