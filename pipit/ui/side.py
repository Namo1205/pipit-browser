"""The rail at the edge, and the panel that opens beside the page."""

import importlib

from gi.repository import Gdk, Gtk

from .discard import discard
from .widgets import box, icon_button, label, set_class

WIDTH, NARROWEST, WIDEST = 310, 240, 640
PLACES = (  # Name, icon and tooltip. The panel is the class `Panel…` in side_<name>.py.
    ("tabs", "tabs", "Tabs (Ctrl+Shift+A)"),
    ("bookmarks", "bookmarks", "Bookmarks (Ctrl+Shift+O)"),
    ("later", "later", "Read later"),
    ("history", "history", "History (Ctrl+H)"),
    ("downloads", "downloads", "Downloads (Ctrl+J)"),
)


class SidePanel(Gtk.Box):
    """Made when it opens and dropped when it closes, to save memory."""

    TITLE = ""

    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        self.window = window
        self.tools = box(spacing=2)
        self.append(box(children=(
            label(self.TITLE, "side-title", hexpand=True), self.tools,
            icon_button("close", "Close (Esc)", window.side.close))))

    def focus(self):
        """Put the cursor where the user will want it."""
        self.child_focus(Gtk.DirectionType.TAB_FORWARD)


class Side(Gtk.Box):
    def __init__(self, window):
        super().__init__(hexpand=False)  # Or it would take this from the texts inside.
        self._window = window
        self.current = ""  # Name of the open panel
        self.panel = None
        self._width = WIDTH
        self._updating = False
        self._buttons = {}
        self.rail = box(True, 4)
        self.rail.add_css_class("rail")
        for name, icon, tip in PLACES:
            self.rail.append(self._button(name, tip, icon_name=f"pipit-{icon}-symbolic"))
        self.rail.append(Gtk.Box(vexpand=True))
        self.memory = label("", "small", xalign=0.5, visible=False)
        button = self._button("memory", "Memory, and what each tab uses (Shift+Esc)",
                              child=box(True, 1, (Gtk.Image(icon_name="pipit-memory-symbolic"),
                                                  self.memory)))
        button.add_css_class("memory")
        self.rail.append(button)
        self.rail.append(Gtk.Button(
            icon_name="pipit-settings-symbolic", tooltip_text="Settings (Ctrl+,)",
            has_frame=False, focus_on_click=False, action_name="win.settings"))
        self._area = box(True, visible=False)
        self._area.add_css_class("side")
        self._grip = self._handle()
        self._right = False
        for part in (self.rail, self._area, self._grip):
            self.append(part)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self._area.add_controller(keys)

    def _button(self, name, tip, **content):
        button = Gtk.ToggleButton(has_frame=False, focus_on_click=False, tooltip_text=tip,
                                  **content)
        button.connect("toggled", self._on_toggled, name)
        self._buttons[name] = button
        return button

    def _handle(self):
        """Drag the space beside the panel to change its width."""
        handle = Gtk.Box(visible=False, width_request=8)
        handle.set_cursor(Gdk.Cursor.new_from_name("ew-resize"))
        drag = Gtk.GestureDrag()

        def moved(_drag, x, _y):
            wider = -int(x) if self._right else int(x)
            self._width = min(max(self._start + wider, NARROWEST), WIDEST)
            self._area.set_size_request(self._width, -1)

        drag.connect("drag-begin", lambda *_: setattr(self, "_start", self._area.get_width()))
        drag.connect("drag-update", moved)
        handle.add_controller(drag)
        self._area.bind_property("visible", handle, "visible")
        return handle

    def set_right(self, right):
        """At the right edge of the window, the rail is outside too."""
        if right != self._right:
            self._right, previous = right, None
            for part in (self._grip, self._area, self.rail) if right else (
                    self.rail, self._area, self._grip):
                self.reorder_child_after(part, previous)
                previous = part
            set_class(self, "at-right", right)

    def _on_toggled(self, button, name):
        if not self._updating:
            self.open(name) if button.get_active() else self.close()

    def _on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def toggle(self, name):
        self.close() if self.current == name else self.open(name)

    def open(self, name, focus=True):
        """Show a panel in place of the one that is open."""
        if self.current != name:
            self._drop()
            module = importlib.import_module(f".side_{name}", __package__)
            self.current, self.panel = name, module.Panel(self._window)
            self._area.append(self.panel)
            for side in ("top", "bottom", "start", "end"):
                getattr(self.panel, f"set_margin_{side}")(12)
            self._area.set_size_request(self._width, -1)
            self._area.set_visible(True)
            self._show_state()
        if focus:
            self.panel.focus()
        return self.panel

    def close(self):
        """With the tabs at the side, their list comes back instead."""
        home = "tabs" if self._window.tabs_at_side else ""
        if home and self.current != home:
            self.open(home, False)
            return
        self._drop()
        self._area.set_visible(False)
        self._show_state()
        self._window.focus_page()

    def _drop(self):
        panel, self.panel, self.current = self.panel, None, ""
        if panel:
            self._area.remove(panel)
            discard(panel)

    def _show_state(self):
        self._updating = True
        for name, button in self._buttons.items():
            button.set_active(name == self.current)
        self._updating = False

    def show_downloading(self, active):
        set_class(self._buttons["downloads"], "downloading", active)

    @property
    def shows_memory(self):
        """Is the number or the list of what uses memory on the screen?"""
        return self.get_visible() and (self.rail.get_visible() or self.current == "memory")

    def close_for_good(self):
        """With the window."""
        self._drop()

    def show_memory(self, megabytes):
        self.memory.set_text(f"{megabytes:.0f}" if megabytes < 1000 else f"{megabytes / 1000:.1f}k")
        self.memory.set_visible(True)
        self._buttons["memory"].set_tooltip_text(
            f"Pipit is using {megabytes:.0f} MB. Click to see what each tab uses (Shift+Esc).")
