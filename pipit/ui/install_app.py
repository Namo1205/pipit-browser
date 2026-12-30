"""Window to keep a page as an app in the system's menu."""

from gi.repository import Gdk, Gtk

from ..core import address, web_app
from .widgets import box, as_dialog, label, text_button

ICON = 128


def _picture(paintable, name):
    """A PNG of the site's icon on a ground of its own, or of its first letter."""
    side = ICON
    snapshot = Gtk.Snapshot()
    from gi.repository import Graphene, Gsk
    area = Graphene.Rect().init(0, 0, side, side)
    ground = Gsk.RoundedRect()
    ground.init_from_rect(area, side * 0.22)
    colour = Gdk.RGBA()
    colour.parse("#ffffff" if paintable else "#1f6f8b")
    snapshot.push_rounded_clip(ground)
    snapshot.append_color(colour, area)
    if paintable:
        room = side * 0.62
        snapshot.translate(Graphene.Point().init((side - room) / 2, (side - room) / 2))
        paintable.snapshot(snapshot, room, room)
    snapshot.pop()
    node = snapshot.to_node()
    renderer = Gsk.CairoRenderer()
    if not node or not renderer.realize(None):
        return None
    data = renderer.render_texture(node, area).save_to_png_bytes().get_data()
    renderer.unrealize()
    return data


class InstallApp(Gtk.Window):
    def __init__(self, parent, tab):
        super().__init__(title="Keep as an app", transient_for=parent, modal=True,
                         resizable=False, destroy_with_parent=True)
        self._parent, self._tab, self._uri = parent, tab, tab.uri
        self._profile = parent.profile.id
        known = web_app.find(self._uri, self._profile)
        self.name = Gtk.Entry(text=web_app.name_of(web_app.app_id(self._uri, self._profile))
                              if known else tab.title[:40], width_chars=32, max_length=60)
        self.name.connect("activate", lambda _e: self.accept())
        buttons = box(spacing=8, margin_top=6)
        if known:
            buttons.append(text_button("Remove the app", self._remove))
        accept = text_button("Save" if known else "Add to the menu", self.accept,
                             "suggested-action", hexpand=True, halign=Gtk.Align.END)
        buttons.append(accept)
        self.set_child(box(True, 12, (
            label("The page gets its own window and its own entry in the menu of your system. It "
                  "uses the logins of this profile and needs no more memory than a tab.",
                  "muted", wrap=True, max_width_chars=44),
            label("Name"), self.name, label(address.host_of(self._uri), "muted", "small"),
            buttons), margin_top=20, margin_bottom=20, margin_start=24, margin_end=24))
        as_dialog(self)

    def accept(self):
        name = self.name.get_text().strip() or address.host_of(self._uri)
        try:
            web_app.create(name, self._uri, _picture(self._tab.icon, name), self._profile)
        except (OSError, ValueError) as error:
            self._parent.report(str(error))
            return
        self._parent.toast(f"{name} is in the menu of your system now")
        self.close()

    def _remove(self):
        web_app.remove(self._uri, self._profile)
        self._parent.toast("The app was removed")
        self.close()
