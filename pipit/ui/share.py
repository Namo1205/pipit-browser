"""Window to pass a page on: copy, a code for the phone, or an email."""

from urllib.parse import quote

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk

from ..core import address, qr
from .widgets import box, as_dialog, label, set_class, text_button

EDGE = 4  # White squares that a QR code needs around it


def text_link(uri, text):
    """The address of a page that opens at some words in it."""
    words = text.split()
    start, end = " ".join(words[:6]), " ".join(words[-4:]) if len(words) > 12 else ""
    marked = quote(start if end else " ".join(words), safe="").replace("-", "%2D")
    if end:
        marked += "," + quote(end, safe="").replace("-", "%2D")
    return f"{uri.partition('#')[0]}#:~:text={marked}"


class Code(Gtk.Widget):
    """A QR code. Always dark on white, as cameras expect."""

    def __init__(self, text, size=232):
        super().__init__(width_request=size, height_request=size, halign=Gtk.Align.CENTER,
                         accessible_role=Gtk.AccessibleRole.IMG)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Code with the address"])
        self.show_text(text)

    def show_text(self, text):
        try:
            rows = qr.encode(text)
        except ValueError:
            rows = []  # Too long
        self.set_visible(bool(rows))
        side = [False] * EDGE
        edge = [[False] * (len(rows) + 2 * EDGE)] * EDGE
        rows = [*edge, *([*side, *row, *side] for row in rows), *edge]
        # One dot for each square, enlarged when it is drawn
        self._picture = Gdk.MemoryTexture.new(
            len(rows), len(rows), Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(
                bytes(0 if dark else 255 for row in rows for dark in row for _ in range(3))),
            3 * len(rows))
        self.queue_draw()

    def do_snapshot(self, snapshot):
        count = self._picture.get_width()
        room = min(self.get_width(), self.get_height())
        size = max(room // count, 1) * count
        snapshot.append_scaled_texture(
            self._picture, Gsk.ScalingFilter.NEAREST, Graphene.Rect().init(
                (self.get_width() - size) // 2, (self.get_height() - size) // 2, size, size))


class Share(Gtk.Window):
    def __init__(self, parent, uri, title, selected=""):
        """`selected` is text on the page that the link may lead to."""
        super().__init__(title="Share this page", transient_for=parent, modal=True,
                         resizable=False, destroy_with_parent=True)
        self._parent, self._title = parent, title
        self._uri = self._shown = uri = address.without_tracking(uri)
        self._code = Code(uri)
        self._address = label(uri, "muted", wrap=True, max_width_chars=44, lines=3,
                              selectable=False, wrap_mode=2, ellipsize=3)
        content = box(True, 14, (label(title, "section", wrap=True, max_width_chars=40),
                                 self._address, self._code,
                                 label("Point the camera of your phone at the code to open the "
                                       "page there. Nothing is sent over the internet for this.",
                                       "muted", "small", wrap=True, max_width_chars=44)),
                      margin_top=20, margin_bottom=20, margin_start=24, margin_end=24)
        if selected:
            check = Gtk.CheckButton(label="Open at the text I selected")
            check.connect("toggled", lambda c: self._show(
                text_link(self._uri, selected) if c.get_active() else self._uri))
            content.append(check)
        copy = text_button("Copy the address", self._copy)
        content.append(box(spacing=8, homogeneous=True, children=(
            copy, text_button("Write an email…", self._mail))))
        set_class(copy, "suggested-action", True)
        self.set_child(content)
        self.set_default_widget(copy)
        as_dialog(self)

    def _show(self, uri):
        self._shown = uri
        self._address.set_text(uri)
        self._code.show_text(uri)

    def _copy(self):
        self.get_clipboard().set(self._shown)
        self._parent.toast("The address was copied")
        self.close()

    def _mail(self):
        self._parent.write_mail(
            f"mailto:?subject={quote(self._title)}&body={quote(self._shown)}")
        self.close()
