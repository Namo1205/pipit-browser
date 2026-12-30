"""Menus of tabs and groups."""

from gi.repository import Gdk, Gtk

from ..core.tab_order import COLOURS
from .widgets import area_of, box, context_menu, label, show_popover

COLOUR_NAMES = ("Blue", "Brown", "Purple", "Green", "Red", "Grey")  # The tints in style.css


def _several(text, tabs):
    return text if len(tabs) == 1 else f"{text} ({len(tabs)} tabs)"


def tab_menu(view, target):
    """For the tab clicked, or for all chosen ones if it is one of them."""
    manager, tab = view.manager, target.tab
    browser, order, current = manager.browser, manager.order, manager.current
    tabs = manager.meant(tab)
    one = len(tabs) == 1
    rest = [t for t in order if t not in tabs and not t.pinned]
    behind = [t for t in list(order)[order.index(tab) + 1:] if not t.pinned]
    pages = [t for t in tabs if t.uri]
    can_sleep = [t for t in tabs if t not in manager.visible() and t.can_suspend()]
    others = [g for g in order.groups() if g is not tab.group]
    groups = ((*((group.name or f"{COLOUR_NAMES[group.colour]} group",
                  lambda g=group: manager.group(tabs, g), True) for group in others),
               ("New group…", lambda: new_group(view, tabs), True)),)

    windows = [w for w in browser.sisters() if not w.web_app and w.tabs.current]
    can_leave = len(tabs) < len(order) and not browser.private
    move = ("Move to a new window", lambda: browser.move_out(*tabs), can_leave)
    if windows:
        move = ("Move to", (((move[0].removeprefix("Move to ").capitalize(), *move[1:]),), tuple(
            (w.own_name or w.tabs.current.title[:40],
             lambda other=w: browser.move_out(*tabs, into=other), True) for w in windows)), True)

    def mute(on):
        for each in tabs:
            each.set_muted(on)

    if manager.partner(tab):
        split = (("Swap sides", lambda: manager.swap(tab), True),
                 ("End split view", lambda: manager.unsplit(tab), True))
    else:
        beside = tabs[1] if len(tabs) == 2 and tab is tabs[0] else tabs[0] if len(tabs) == 2 \
            else current if tab is not current else None
        split = (("Show both side by side" if len(tabs) == 2 else "Split view with this tab",
                  lambda: manager.split(current, tab) if one else manager.split(tab, beside),
                  bool(beside) and len(tabs) <= 2),)

    context_menu(view, (
        (("New tab beside this", lambda: browser.open_tab(after=tab), True),
         ("Reload", lambda: [t.reload() for t in pages], bool(pages)),
         ("Duplicate", lambda: [manager.open(asleep=t.snapshot(), after=t) for t in pages],
          bool(pages)),
         ("Read later", lambda: browser.read_later(pages), bool(pages))),
        split,
        (("Add to group", groups, True),
         *((("Leave group", lambda: manager.leave_group(tabs), True),) if tab.group else ()),
         ("Unpin" if tab.pinned else "Pin",
          lambda pinned=tab.pinned: [manager.pin(t, not pinned) for t in tabs], True),
         move),
        (("Unmute" if tab.muted else "Mute", lambda on=not tab.muted: mute(on), bool(pages)),
         (_several("Put to sleep", tabs), lambda: [t.suspend() for t in can_sleep],
          bool(can_sleep)),
         *((("Let it sleep again" if tab.keep_awake else "Keep awake",
             lambda on=not tab.keep_awake: setattr(tab, "keep_awake", on), bool(tab.uri)),)
           if one else ())),
        (("Close other tabs", lambda: manager.ask_close(rest), bool(rest)),
         ("Close tabs after this", lambda: manager.ask_close(behind), bool(behind)),
         ("Close copies of a page", lambda: manager.ask_close(copies(order)), bool(copies(order))),
         (_several("Close", tabs), lambda: manager.ask_close(tabs), True)),
    ), area_of(target, view))


def copies(order):
    """Tabs whose page is open in an earlier tab too."""
    seen, found = set(), []
    for tab in order:
        if tab.uri and tab.uri in seen and not tab.pinned:
            found.append(tab)
        seen.add(tab.uri)
    return found


def empty_menu(view, x, y):
    """Beside the tabs."""
    area = Gdk.Rectangle()
    area.x, area.y, area.width, area.height = int(x), int(y), 1, 1
    manager, browser = view.manager, view.manager.browser
    context_menu(view, (
        (("New tab", browser.open_tab, True),
         ("Reopen closed tab", browser.reopen, browser.can_reopen())),
        (("Put all others to sleep", manager.sleep_others, True),
         ("Tabs at the top" if browser.tabs_at_side else "Tabs at the side",
          browser.toggle_side_tabs, True),
         ("Name this window…", lambda: name_window(view, area), True))), area)


def closed_menu(button, browser):
    """What was closed lately, at the button for a new tab."""
    things = browser.closed_things()[:12]
    context_menu(button, [[(title[:60], run, True) for title, _uri, run in things]
                          or [("Nothing was closed yet", lambda: None, False)]])


def name_window(view, area):
    """A name of the user's own, shown in the title and in the list of windows."""
    browser, popover = view.manager.browser, Gtk.Popover()
    entry = Gtk.Entry(text=browser.own_name, placeholder_text="Name of this window",
                      max_length=40, width_chars=24)

    def accept(_entry):
        browser.own_name = entry.get_text().strip()
        browser.refresh()
        popover.popdown()

    entry.connect("activate", accept)
    popover.set_child(entry)
    show_popover(popover, view, area)


def new_group(view, tabs):
    group = view.manager.group(tabs)
    if group in view.manager.order.groups():
        GroupEditor(view, group).show()


def group_menu(view, target):
    GroupEditor(view, target.group).show()


class GroupEditor(Gtk.Popover):
    """Name, colour and what can be done with a group."""

    def __init__(self, view, group):
        super().__init__()
        self._view, self._manager, self._group = view, view.manager, group
        browser = self._manager.browser
        self.name = Gtk.Entry(text=group.name, placeholder_text="Name of the group",
                              max_length=40, width_chars=24)
        self.name.connect("changed", lambda e: self._set(name=e.get_text().strip()))
        self.name.connect("activate", lambda _e: self.popdown())
        colours, first = box(spacing=4), None
        for number in range(COLOURS):
            button = Gtk.ToggleButton(active=number == group.colour, group=first,
                                      tooltip_text=COLOUR_NAMES[number], has_frame=False)
            button.set_child(label("", "dot", f"tint-{number}", halign=Gtk.Align.CENTER,
                                   valign=Gtk.Align.CENTER))
            button.add_css_class("colour")
            button.connect("toggled", lambda b, n=number: b.get_active() and self._set(colour=n))
            colours.append(button)
            first = first or button
        content = box(True, 8, (self.name, colours, Gtk.Separator()), margin_top=8,
                      margin_bottom=8, margin_start=8, margin_end=8)
        members = self._manager.order.members(group)
        for text, run, possible in (
                ("New tab in this group",
                 lambda: browser.open_tab(after=members[-1]), True),
                ("Show its tabs" if group.folded else "Hide its tabs and let them sleep",
                 lambda: self._manager.fold(group, not group.folded), True),
                ("Put away for later", lambda: browser.put_away(group), not browser.private),
                ("Move to a new window", lambda: browser.move_out(*members),
                 len(members) < len(self._manager.order) and not browser.private),
                ("Ungroup", lambda: self._manager.leave_group(members), True),
                (f"Close its tabs ({len(members)})",
                 lambda: self._manager.ask_close(members), True)):
            button = Gtk.Button(child=label(text), has_frame=False, sensitive=possible)
            button.add_css_class("menu-row")
            button.connect("clicked", lambda _b, run=run: self._run(run))
            content.append(button)
        self.set_child(content)

    def show(self):
        chip = self._view.chip(self._group)
        show_popover(self, self._view, area_of(chip, self._view) if chip else None)
        self.name.grab_focus()

    def _set(self, **values):
        for name, value in values.items():
            setattr(self._group, name, value)
        self._manager.emit("arranged")

    def _run(self, run):
        self.popdown()
        run()
