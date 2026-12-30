"""The tabs as a strip above the page, and as a list beside it."""

from gi.repository import Gdk, GLib, GObject, Gtk, Pango

from ..core import address
from ..tabs.tab import SUSPENDED
from .tab_menus import closed_menu, empty_menu, group_menu, tab_menu
from .tab_preview import TabPreview
from .discard import discard
from .widgets import box, follow, icon_button, set_class

WIDEST, NARROWEST, PINNED = 216, 84, 42
GAP = 4
SCROLL_STEP = 60
MOST_FILES = 20  # Opened when more are dropped at once


class Moving(GObject.Object):
    """What is being dragged: tabs, or a whole group."""

    def __init__(self, manager, tabs, group=None):
        super().__init__()
        self.manager, self.tabs, self.group = manager, tabs, group


class TabLabel(Gtk.Box):
    """Icon, title and buttons of one tab."""

    def __init__(self, manager, tab, narrow):
        """`narrow` shows only the icon if the tab is pinned."""
        super().__init__(spacing=8, accessible_role=Gtk.AccessibleRole.TAB)
        self.add_css_class("tab")
        self.tab, self._manager, self._narrow = tab, manager, narrow
        self._icon = Gtk.Image(pixel_size=16)
        self._text = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, xalign=0, hexpand=True,
                               width_chars=2, single_line_mode=True)
        self._sound = icon_button("sound", "", lambda: tab.set_muted(not tab.muted), "tab-button")
        self._close = icon_button("close", "Close tab (Ctrl+W)",
                                  lambda: manager.ask_close([tab]), "tab-button")
        for widget in (self._icon, self._text, self._sound, self._close):
            self.append(widget)
        self.update()

    def update(self):
        tab, manager = self.tab, self._manager
        asleep, current = tab.state == SUSPENDED, tab is manager.current
        if asleep:
            self._icon.set_from_icon_name("pipit-sleep-symbolic")
        elif tab.loading:
            self._icon.set_from_icon_name("pipit-loading-symbolic")
        elif tab.icon:
            self._icon.set_from_paintable(tab.icon)
        else:
            self._icon.set_from_icon_name(
                "pipit-globe-symbolic" if tab.uri else "pipit-add-symbolic")
        self._text.set_text(tab.title)
        small = tab.pinned and self._narrow
        self._text.set_visible(not small)
        self._close.set_visible(not tab.pinned)
        self._sound.set_visible(tab.playing or tab.muted)
        self._sound.set_icon_name(
            "pipit-muted-symbolic" if tab.muted else "pipit-sound-symbolic")
        self._sound.set_tooltip_text("Unmute tab" if tab.muted else "Mute tab")
        partner = manager.partner(tab)
        for name, on in (("asleep", asleep), ("current", current), ("pinned", small),
                         ("chosen", tab in manager.chosen),
                         ("beside", bool(partner) and partner is manager.current),
                         ("grouped", bool(tab.group))):
            set_class(self, name, on)
        self.update_property([Gtk.AccessibleProperty.LABEL], [tab.title])
        self.update_state([Gtk.AccessibleState.SELECTED], [current])


class GroupChip(Gtk.Box):
    """The name of a group, in front of its tabs."""

    def __init__(self, manager, group, _narrow):
        super().__init__(spacing=6, valign=Gtk.Align.CENTER,
                         accessible_role=Gtk.AccessibleRole.BUTTON)
        self.group, self._manager = group, manager
        self._arrow = Gtk.Image(pixel_size=12)
        self._text = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=16)
        self.append(self._arrow)
        self.append(self._text)
        self.update()

    def update(self):
        group = self.group
        count = len(self._manager.order.members(group))
        name = group.name or "Group"
        self.set_css_classes(["chip", f"tint-{group.colour}"])
        self._arrow.set_from_icon_name(
            "pipit-right-symbolic" if group.folded else "pipit-down-symbolic")
        self._text.set_text(f"{name} · {count}" if group.folded else name)
        self.set_tooltip_text("Click to show its tabs" if group.folded else
                              "Click to hide its tabs and let them sleep")
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"Group {name}, {count} tabs"])


class _TabView(Gtk.Box):
    """What the strip and the list have in common."""

    def __init__(self, manager, orientation):
        super().__init__(orientation=orientation, accessible_role=Gtk.AccessibleRole.TAB_LIST)
        self.manager = manager
        self._upright = orientation == Gtk.Orientation.VERTICAL
        self._labels, self._chips = {}, {}  # By tab and by group
        self._marked = None
        self._preview = TabPreview(self, self._upright)

        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self._on_pressed)
        click.connect("released", self._on_released)
        self.add_controller(click)
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag.connect("prepare", self._on_prepare)
        drag.connect("drag-begin", lambda *_: self._preview.hide())
        drag.connect("drag-cancel", self._on_cancel)
        self.add_controller(drag)
        drop = Gtk.DropTarget.new(Moving, Gdk.DragAction.MOVE | Gdk.DragAction.COPY)
        drop.set_gtypes([Moving, Gdk.FileList, str])  # The last two from pages and programs
        drop.connect("motion", self._on_drag_motion)
        drop.connect("leave", lambda _d: self._mark(None))
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _m, x, y: self._preview.over(self._at(x, y)))
        motion.connect("leave", lambda _m: self._preview.over(None))
        self.add_controller(motion)

        follow(self, manager, "arranged", lambda _m: self.sync())
        follow(self, manager, "tab-changed", lambda _m, tab: self._update(tab))
        follow(self, manager, "current-changed", lambda _m, other: other and self._update_all())
        self.sync()

    # Keeping the labels in step

    def entries(self):
        """The chips and labels to show, in order."""
        order, found, last = self.manager.order, [], None
        for tab in order:
            if tab.group and tab.group is not last:
                found.append(self._chips[tab.group])
            last = tab.group
            if not (tab.group and tab.group.folded):
                found.append(self._labels[tab])
        return found

    def sync(self):
        """After tabs or groups came, went or moved."""
        order = self.manager.order
        for known, wanted, make in ((self._labels, order.shown(), TabLabel),
                                    (self._chips, order.groups(), GroupChip)):
            for gone in set(known) - set(wanted):
                widget = known.pop(gone)
                self.remove(widget)
                discard(widget)
            for new in wanted:
                if new not in known:
                    known[new] = make(self.manager, new, not self._upright)
                    self.append(known[new])
        self._update_all()

    def chip(self, group):
        return self._chips.get(group)

    def _update(self, tab):
        if tab in self._labels:
            self._labels[tab].update()

    def _update_all(self):
        for widget in (*self._labels.values(), *self._chips.values()):
            widget.update()

    def _at(self, x, y):
        """What is under the pointer: a label, a chip, this view itself, or None for a button."""
        widget = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        while widget and widget is not self:
            if isinstance(widget, Gtk.Button):
                return None
            if isinstance(widget, (TabLabel, GroupChip)):
                return widget
            widget = widget.get_parent()
        return self

    # Clicks

    def _on_pressed(self, gesture, count, x, y):
        target, button = self._at(x, y), gesture.get_current_button()
        keys = gesture.get_current_event_state()
        self._preview.hide()
        if isinstance(target, TabLabel) and button == 1:
            if keys & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
                self.manager.choose(target.tab, bool(keys & Gdk.ModifierType.SHIFT_MASK))
            elif target.tab not in self.manager.chosen:
                self.manager.show(target.tab)
        elif button == 3 and target:
            if isinstance(target, TabLabel):
                tab_menu(self, target)
            elif isinstance(target, GroupChip):
                group_menu(self, target)
            else:
                empty_menu(self, x, y)
        elif target is self and button == 1 and count == 2:
            self.manager.browser.open_tab()

    def _on_released(self, gesture, _count, x, y):
        target, button = self._at(x, y), gesture.get_current_button()
        keys = gesture.get_current_event_state()
        if isinstance(target, GroupChip) and button == 1:
            self.manager.fold(target.group, not target.group.folded)
        elif isinstance(target, TabLabel) and button == 2:
            self.manager.ask_close([target.tab])
        elif isinstance(target, TabLabel) and button == 1 and self.manager.chosen and not (
                keys & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)):
            self.manager.chosen.clear()
            self.manager.show(target.tab)
            self._update_all()

    # Dragging: to sort, into a group, to another window, or out into a new one

    def _on_prepare(self, source, x, y):
        target = self._at(x, y)
        if isinstance(target, TabLabel):
            moving = Moving(self.manager, self.manager.meant(target.tab))
        elif isinstance(target, GroupChip):
            moving = Moving(self.manager, self.manager.order.members(target.group), target.group)
        else:
            return None
        source.set_icon(Gtk.WidgetPaintable.new(target), 12, 12)
        self._moving = moving
        return Gdk.ContentProvider.new_for_value(moving)

    def _on_cancel(self, _source, _drag, reason):
        moving, self._moving = self._moving, None
        if reason == Gdk.DragCancelReason.NO_TARGET and moving:
            GLib.idle_add(lambda: self.manager.browser.move_out(*moving.tabs) and False)
        return False

    def _place(self, x, y):
        """Where something dropped here goes: (tab it comes before, group it joins, widget)."""
        target = self._at(x, y)
        if isinstance(target, GroupChip):
            return None, target.group, target
        for widget in self.entries():
            _ok, area = widget.compute_bounds(self)
            middle = (area.get_y() + area.get_height() / 2 if self._upright else
                      area.get_x() + area.get_width() / 2)
            if middle > (y if self._upright else x) and widget.get_child_visible():
                first = widget.tab if isinstance(widget, TabLabel) else \
                    self.manager.order.members(widget.group)[0]
                return first, None, widget
        return None, None, None

    def _on_drag_motion(self, _target, x, y):
        self._mark(self._place(x, y)[2])
        return Gdk.DragAction.MOVE

    def _mark(self, widget):
        if self._marked:
            self._marked.remove_css_class("drop-here")
        self._marked = widget
        if widget:
            widget.add_css_class("drop-here")

    def _on_drop(self, _target, moving, x, y):
        self._mark(None)
        before, group, _widget = self._place(x, y)
        if not isinstance(moving, Moving):
            texts = moving.splitlines()[:1] if isinstance(moving, str) else [
                file.get_uri() for file in moving.get_files()][:MOST_FILES]
            tabs = [self.manager.browser.open_tab(text.strip()) for text in texts
                    if address.looks_like_address(text.strip())]
            self.manager.move(tabs, before)
            return bool(tabs)
        source = moving.manager
        if source is not self.manager and not self.manager.browser.shares_with(source.browser):
            return False
        # Once the drag is over, because it may remove what was dragged.
        GLib.idle_add(lambda: self._finish(moving, before, group) and False)
        return True

    def _finish(self, moving, before, group):
        source, target = moving.manager, self.manager
        if source is not target:
            tabs = [tab for tab in moving.tabs if tab in source.order]
            for tab in tabs:
                source.move_to(tab, target, before)
            if moving.group:
                target.group(tabs, moving.group)
        elif moving.group and not group:
            target.move_group(moving.group, before)
        elif not moving.group and not group:
            target.move(moving.tabs, before)
        if group and moving.group is not group:
            target.group(moving.tabs, group)


class _Row(Gtk.LayoutManager):
    """Tabs next to each other: as wide as they fit, and scrolled when they do not."""

    def __init__(self, strip):
        super().__init__()
        self._strip = strip
        self.offset = 0
        self.shown = None  # The label that was last made visible

    @staticmethod
    def _fixed(widget):
        if isinstance(widget, GroupChip):
            return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        return PINNED if widget.tab.pinned else 0

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, widget, orientation, _for_size):
        if orientation == Gtk.Orientation.VERTICAL:
            sizes = [w.measure(orientation, -1)[:2] for w in self._strip.entries()] or [(0, 0)]
            return max(s[0] for s in sizes), max(s[1] for s in sizes), -1, -1
        wanted = sum((self._fixed(w) or WIDEST) + GAP for w in self._strip.entries())
        return NARROWEST, max(wanted, NARROWEST), -1, -1

    def do_allocate(self, widget, width, height, _baseline):
        entries = self._strip.entries()
        fixed = [self._fixed(entry) for entry in entries]
        free = width - sum(fixed) - GAP * len(entries)
        count = fixed.count(0)
        each = min(max(free // count, NARROWEST), WIDEST) if count else 0
        places, left = {}, 0
        for entry, size in zip(entries, fixed):
            places[entry] = left, size or each
            left += (size or each) + GAP
        self.offset = min(self.offset, max(left - GAP - width, 0))
        current = self._strip.current_label()
        if current in places and current is not self.shown:
            start, size = places[current]
            self.offset = max(min(self.offset, start), start + size - width)
        self.shown = current
        for pod in self._strip.pods.values():
            members = [places[entry] for entry in entries
                       if self._strip.group_of(entry) is pod.group]
            start, end = members[0][0], members[-1][0] + members[-1][1]
            self._put(pod, start - self.offset - 3, end - start + 6, width, height)
        for entry in entries:
            self._put(entry, places[entry][0] - self.offset, places[entry][1], width, height)

    @staticmethod
    def _put(child, left, size, width, height):
        seen = left + size > 0 and left < width
        child.set_child_visible(seen)
        if seen:
            area = Gdk.Rectangle()
            area.x, area.y, area.width, area.height = left, 0, size, height
            child.size_allocate(area, -1)


class _Pod(Gtk.Box):
    """The coloured ground behind the tabs of a group."""

    def __init__(self, group):
        super().__init__(can_target=False)
        self.group = group
        self.set_css_classes(["pod", f"pod-{group.colour}"])


class TabStrip(_TabView):
    def __init__(self, manager):
        self.pods = {}
        self._row = None
        super().__init__(manager, Gtk.Orientation.HORIZONTAL)
        self._row = _Row(self)
        self.set_layout_manager(self._row)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.set_hexpand(False)  # Or it would take this from the titles inside.
        self.add_css_class("tab-strip")
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.connect("scroll", self._on_scroll)
        self.add_controller(wheel)

    def current_label(self):
        return self._labels.get(self.manager.current)

    @staticmethod
    def group_of(entry):
        return entry.group if isinstance(entry, GroupChip) else entry.tab.group

    def sync(self):
        groups = self.manager.order.groups()
        for gone in set(self.pods) - set(groups):
            self.remove(self.pods.pop(gone))
        for group in groups:
            pod = self.pods.get(group)
            if not pod:
                pod = self.pods[group] = _Pod(group)
                pod.insert_after(self, None)  # First, to be drawn behind the tabs
            pod.set_css_classes(["pod", f"pod-{group.colour}"])
        super().sync()
        self.queue_resize()

    def _on_scroll(self, _wheel, dx, dy):
        self._row.offset = max(self._row.offset + int((dx + dy) * SCROLL_STEP), 0)
        self._row.layout_changed()
        return True


class TabList(_TabView):
    """The same tabs below each other. `matches(tab)` picks those to show."""

    def __init__(self, manager):
        self._matches = lambda tab: True
        super().__init__(manager, Gtk.Orientation.VERTICAL)
        self.add_css_class("tab-list")

    def show_only(self, matches):
        self._matches = matches
        self.sync()

    def entries(self):
        return [entry for entry in super().entries() if entry.get_visible()]

    def sync(self):
        super().sync()
        previous = None
        for entry in super().entries():
            entry.set_visible(isinstance(entry, GroupChip) or self._matches(entry.tab))
            self.reorder_child_after(entry, previous)
            previous = entry

    def first(self):
        """The first tab that matches, or None."""
        return next((e.tab for e in self.entries() if isinstance(e, TabLabel)), None)


class TabBar(Gtk.Box):
    """The strip with its buttons, over the page."""

    def __init__(self, manager):
        super().__init__(spacing=4)
        self.add_css_class("tab-bar")
        self.strip = TabStrip(manager)
        self.append(self.strip)
        add = icon_button("add", "New tab (Ctrl+T). Right-click for tabs you closed. With the "
                          "middle button: opens the text selected anywhere",
                          lambda: manager.browser.open_tab(), "tab-button")
        other = Gtk.GestureClick(button=0)

        def released(gesture, *_):
            if gesture.get_current_button() == 2:
                manager.browser.open_selected()
            elif gesture.get_current_button() == 3:
                closed_menu(add, manager.browser)

        other.connect("released", released)
        add.add_controller(other)
        self.append(add)
        # The free space moves the window, as a title bar does.
        self.append(Gtk.WindowHandle(hexpand=True, child=box()))
