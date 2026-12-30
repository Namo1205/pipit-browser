"""What lies over the page: short messages, the address of a link, and the places where a
tab can be dropped."""

from gi.repository import Gdk, GLib, Graphene, Gtk

from .tab_views import Moving
from .widgets import label, short_label

SECONDS = 3
WHEEL_STEP = 1.1     # Change of the page's size with each notch of the wheel
SURFACE_STEP = 40    # Pixels on a touchpad that count as a notch
KEEP_MS = 400        # The size is stored once the wheel rests.
SIDE = 0.3  # Part of the width, at the left and right, where a tab is put beside the page


class PageOverlay(Gtk.Overlay):
    def __init__(self, tabs):
        super().__init__(child=tabs.widget)
        self._tabs = tabs
        self._toast = label("", "toast", visible=False, can_target=False,
                            halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        self._link = short_label("", 90, "link-address", visible=False, can_target=False,
                                 halign=Gtk.Align.START, valign=Gtk.Align.END)
        self._half = Gtk.Box(visible=False, can_target=False)
        self._half.add_css_class("drop-side")
        for part in (self._half, self._toast, self._link):
            self.add_overlay(part)
        self._timer = 0
        # Before the web view, which would take the tab for something to open.
        drop = Gtk.DropTarget.new(Moving, Gdk.DragAction.MOVE)
        drop.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drop.connect("motion", self._on_motion)
        drop.connect("leave", lambda _d: self._half.set_visible(False))
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)
        self._turned, self._keeping = 0.0, 0
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._on_wheel)
        self.add_controller(wheel)

    # The wheel with Ctrl changes the size of the page

    def _on_wheel(self, wheel, _dx, dy):
        if not wheel.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            return False
        self._turned += dy / (SURFACE_STEP if wheel.get_unit() == Gdk.ScrollUnit.SURFACE else 1)
        notches = int(self._turned)
        self._turned -= notches
        tab = self._tab_under_pointer()
        if notches and tab and tab.view:
            tab.try_zoom(tab.zoom / WHEEL_STEP ** notches)
            if self._keeping:
                GLib.source_remove(self._keeping)
            self._keeping = GLib.timeout_add(KEEP_MS, self._keep, tab)
        return True

    def _keep(self, tab):
        self._keeping = 0
        if tab.view:
            tab.set_zoom(tab.zoom)
        return GLib.SOURCE_REMOVE

    def _tab_under_pointer(self):
        """One of two pages side by side. Events of the wheel do not say where it is."""
        native = self.get_native()
        pointer = self.get_display().get_default_seat().get_pointer()
        _over, x, y, _keys = native.get_surface().get_device_position(pointer)
        left, top = native.get_surface_transform()
        point = Graphene.Point().init(x - left, y - top)
        for tab in self._tabs.visible():
            known, area = tab.widget.compute_bounds(native)
            if known and area.contains_point(point):
                return tab
        return self._tabs.current

    # Messages

    def toast(self, text):
        self._toast.set_text(text)
        self._toast.set_visible(True)
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(SECONDS, self._hide)

    def _hide(self):
        self._timer = 0
        self._toast.set_visible(False)
        return GLib.SOURCE_REMOVE

    def show_link(self, uri):
        self._link.set_text(uri)
        self._link.set_visible(bool(uri))

    # A tab dropped at a side goes beside the page, and one in the middle into a new window

    def _side(self, x):
        part = x / max(self.get_width(), 1)
        return "left" if part < SIDE else "right" if part > 1 - SIDE else ""

    def _on_motion(self, _drop, x, _y):
        side = self._side(x)
        self._half.set_halign(Gtk.Align.START if side == "left" else Gtk.Align.END)
        self._half.set_size_request(self.get_width() // 2, -1)
        self._half.set_visible(bool(side))
        return Gdk.DragAction.MOVE

    def _on_drop(self, _drop, moving, x, _y):
        self._half.set_visible(False)
        if not self._tabs.browser.shares_with(moving.manager.browser):
            return False
        # Once the drag is over, because this may remove what was dragged.
        GLib.idle_add(lambda: self.put(moving, self._side(x)) and False)
        return True

    def put(self, moving, side):
        source, target = moving.manager, self._tabs
        if not side or moving.group:
            source.browser.move_out(*moving.tabs)
            return
        tab = moving.tabs[0]
        if source is not target:
            source.move_to(tab, target)
        target.put_beside(tab, side == "left")
