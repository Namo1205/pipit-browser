"""What a tab holds, shown when the pointer rests on it."""

from gi.repository import GLib, Gtk

from ..core import address, memory
from ..tabs.tab import LIVE, SUSPENDED
from .widgets import box, label, short_label

WAIT_MS = 450
WIDTH, HEIGHT = 240, 150


class _Picture(Gtk.Widget):
    """A page drawn small. A Gtk.Picture would ask for as much room as the page has."""

    def __init__(self):
        super().__init__(width_request=WIDTH, height_request=HEIGHT, visible=False,
                         overflow=Gtk.Overflow.HIDDEN)
        self.add_css_class("tab-picture")
        self._page = None

    def show_page(self, paintable):
        self._page = paintable
        self.set_visible(True)

    def do_snapshot(self, snapshot):
        wide = self._page.get_intrinsic_width() if self._page else 0
        if wide:
            self._page.snapshot(snapshot, self.get_width(),
                                self._page.get_intrinsic_height() * self.get_width() / wide)


class TabPreview:
    """The picture is taken when it is shown and dropped afterwards, to save memory."""

    def __init__(self, view, beside):
        self._view = view  # The strip or list
        self._side = Gtk.PositionType.RIGHT if beside else Gtk.PositionType.BOTTOM
        self._label = None
        self._timer = 0
        self._popover = None

    def over(self, target):
        """The pointer is on this label, chip or something else."""
        target = target if hasattr(target, "tab") else None
        if target is self._label:
            return
        self.hide()
        self._label = target
        if target and self._view.manager.browser.settings["tab_previews"]:
            self._timer = GLib.timeout_add(WAIT_MS, self._show)

    def hide(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._label = None
        popover, self._popover = self._popover, None
        if popover:
            popover.popdown()
            popover.set_child(None)
            GLib.idle_add(lambda: popover.unparent() and False)

    @staticmethod
    def _measure(view, text):
        from ..web import processes

        def measured(_total, pages, _parts, _times):
            _process, megabytes, shared = pages.get(view, (0, 0, False))
            text.set_visible(megabytes > 0)
            text.set_text(f"Uses {memory.amount(megabytes)}"
                          + (" together with another tab" if shared else ""))

        processes.measure([view], measured)

    def _show(self):
        self._timer = 0
        target = self._label
        if not target or not target.get_mapped():
            return GLib.SOURCE_REMOVE
        tab = target.tab
        content = box(True, 4, width_request=WIDTH)
        picture = _Picture()
        content.append(picture)
        content.append(label(tab.title, wrap=True, lines=2, max_width_chars=28,
                             ellipsize=3))  # Pango.EllipsizeMode.END
        content.append(short_label(address.host_of(tab.uri) or tab.uri, 30, "muted"))
        uses = label("Asleep to save memory. Click to wake it." if tab.state == SUSPENDED else "",
                     "muted", "small", visible=tab.state == SUSPENDED)
        content.append(uses)
        self._popover = popover = Gtk.Popover(
            child=content, autohide=False, can_focus=False, can_target=False, has_arrow=False,
            position=self._side)
        popover.add_css_class("tab-preview")
        popover.set_parent(target)
        popover.popup()
        if tab.state == LIVE and tab not in self._view.manager.visible():
            tab.picture(lambda paintable: self._popover is popover
                        and picture.show_page(paintable))
        if tab.state == LIVE:
            self._measure(tab.view, uses)
        return GLib.SOURCE_REMOVE
