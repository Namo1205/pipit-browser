"""Panel with the memory Pipit uses, tab by tab."""

import os

from gi.repository import GLib, Gtk

from ..core import memory
from ..core.memory import amount
from ..tabs.tab import LIVE, SUSPENDED
from .side import SidePanel
from .widgets import box, clear, icon_button, label, scrolled, short_label, text_button

REFRESH_SECONDS = 3
STEP, HIGHEST = 100, 4000  # Of the goal, in MB


class Panel(SidePanel):
    TITLE = "Memory"

    def __init__(self, window):
        super().__init__(window)
        self._rows_of = {}   # Tab -> its row
        self._spent = {}     # Process -> processor time at the last look
        self._busy = False
        self._total = label("…", "number")
        self._parts = label("", "muted", "small", wrap=True, max_width_chars=34)
        self._saved = label("", "small", wrap=True, max_width_chars=34)
        card = box(True, 2, (self._total, self._parts, self._saved))
        card.add_css_class("card")
        self.append(card)
        self.append(text_button("Put all other tabs to sleep", self._sleep, "suggested-action"))
        self.append(self._goal())
        self._rows = box(True, 2)
        self.append(scrolled(self._rows, vexpand=True))
        self._fill()
        self._timer = GLib.timeout_add_seconds(REFRESH_SECONDS, self._on_timer)
        self.connect("unrealize", lambda _p: self._stop())
        self.measure()

    def _stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _on_timer(self):
        self.measure()
        return GLib.SOURCE_CONTINUE

    def _goal(self):
        settings = self.window.profile.settings
        text = label("")
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, HIGHEST, STEP)
        scale.set_hexpand(True)

        def show(value):
            text.set_text(f"Keep Pipit under {amount(value)}" if value else "No limit set")

        def changed(_scale):
            value = round(scale.get_value() / STEP) * STEP
            value = 0 if value < 3 * STEP else value  # Pipit alone needs about that.
            settings["memory_goal"] = value
            show(value)

        scale.set_value(settings["memory_goal"])
        scale.connect("value-changed", changed)
        scale.set_tooltip_text("Tabs you have not used for longest go to sleep first.")
        show(settings["memory_goal"])
        return box(True, 0, (text, scale))

    def _sleep(self):
        count = sum(w.tabs.sleep_others() for w in (self.window, *self.window.sisters()))
        self.window.toast(f"{count} tab{'s' if count != 1 else ''} put to sleep" if count else
                          "No tab could be put to sleep")
        GLib.timeout_add(1500, lambda: self.measure() and False)

    def _tabs(self):
        return [tab for w in (self.window, *self.window.sisters()) for tab in w.tabs.all()]

    def _fill(self):
        clear(self._rows)
        self._rows_of = {tab: _Row(self, tab) for tab in self._tabs() if tab.uri}
        for row in self._rows_of.values():
            self._rows.append(row)

    def measure(self):
        """Look at every process. Skipped while the last look is not finished."""
        if self._busy or not self.window.used_engine:
            if not self.window.used_engine:
                self._show(memory.report(os.getpid())[0], {}, {}, {})
            return
        from ..web import processes
        self._busy = True
        processes.measure([tab.view for tab in self._tabs() if tab.state == LIVE], self._measured)

    def _measured(self, total, pages, parts, times):
        self._busy = False
        if self.get_realized():
            self._show(total, pages, parts, times)

    def _show(self, total, pages, parts, times):
        self._total.set_text(amount(total))
        self.window.side.show_memory(total)
        self._parts.set_text(" · ".join(f"{name} {amount(mb)}" for name, mb in parts.items()))
        saved = self.window.given_back
        self._saved.set_text(f"{amount(saved)} given back by sleeping tabs since the start"
                             if saved >= 1 else "Sleeping tabs give their memory back.")
        if {tab for tab in self._tabs() if tab.uri} != set(self._rows_of):
            self._fill()
        for tab, row in self._rows_of.items():
            process, mb, shared = pages.get(tab.view, (0, 0, False)) if tab.view else (0, 0, False)
            spent = times.get(process, 0)
            load = (spent - self._spent.get(process, spent)) / REFRESH_SECONDS
            row.show(mb, load, shared)
        self._spent = times
        ranked = sorted(self._rows_of.values(), key=lambda row: -row.megabytes)
        previous = None
        for row in ranked:  # The biggest first
            self._rows.reorder_child_after(row, previous)
            previous = row


class _Row(Gtk.Box):
    def __init__(self, panel, tab):
        super().__init__(spacing=2)
        self._tab, self.megabytes = tab, 0
        self._detail = label("", "muted", "small")
        button = Gtk.Button(has_frame=False, hexpand=True, tooltip_text=tab.uri,
                            child=box(True, 0, (short_label(tab.title, 28), self._detail)))
        button.add_css_class("menu-row")
        button.connect("clicked", lambda _b: (tab.browser.tabs.show(tab), tab.browser.present()))
        self._sleep = icon_button("sleep", "Put to sleep", lambda: (tab.suspend(), panel.measure()))
        self._end = icon_button("stop", "End this page at once",
                                lambda: (tab.end_process(), panel.measure()))
        for widget in (button, self._sleep, self._end):
            self.append(widget)

    def show(self, megabytes, load, shared):
        tab, self.megabytes = self._tab, megabytes
        if tab.state == SUSPENDED:
            text = "asleep, uses nothing"
        elif not megabytes:
            text = "not measured" if tab.state == LIVE else ""
        else:
            text = amount(megabytes) + (" shared with another tab" if shared else "") + (
                f" · {load:.0%} of a processor" if load >= 0.01 else "")
        if tab.keep_awake:
            text += " · kept awake"
        self._detail.set_text(text)
        self._sleep.set_visible(tab not in tab.browser.tabs.visible() and tab.can_suspend())
        self._end.set_visible(tab.state == LIVE)
