"""Button in the toolbar while another tab plays sound: what plays, and how to stop it."""

from gi.repository import GLib, Gtk

from ..core import address
from ..web.reader import WORLD
from .widgets import box, clear, icon_button, label, short_label

# Stops what plays, or goes on with what was stopped here. Tells which of the two.
_PAUSE = """
(() => {
const all = [...document.querySelectorAll('video, audio')];
const playing = all.filter(m => !m.paused);
if (playing.length) {
    playing.forEach(m => { m.pause(); m.dataset.pipitPaused = '1'; });
    return 'paused';
}
for (const m of all.filter(m => m.dataset.pipitPaused)) {
    delete m.dataset.pipitPaused;
    m.play();
}
return 'playing';
})()
"""


class SoundButton(Gtk.MenuButton):
    def __init__(self, window, app):
        super().__init__(icon_name="pipit-sound-symbolic", has_frame=False, visible=False,
                         tooltip_text="Sound from other tabs")
        self._window, self._app = window, app
        self._rows = box(True, 6, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        popover = Gtk.Popover(child=self._rows)
        # Later, because the button may go when nothing plays any more.
        popover.connect("closed", lambda _p: GLib.idle_add(lambda: self.update() and False))
        self.set_popover(popover)
        self.set_create_popup_func(lambda _b: self._fill())

    def _playing(self):
        """Tabs with sound, except for the one in front here."""
        window = self._window
        windows = [window] if window.private else [
            w for w in self._app.browser_windows() if not w.private]
        return [tab for w in windows for tab in w.tabs.all()
                if tab.playing and tab is not window.tabs.current]

    def update(self):
        if not self.get_active():
            self.set_visible(bool(self._playing()))

    def _fill(self):
        clear(self._rows)
        self._rows.append(label("Playing now", "section", margin_start=8))
        for tab in self._playing():
            self._rows.append(self._row(tab))

    def _row(self, tab):
        def go():
            self.popdown()
            if tab in tab.browser.tabs.order:
                tab.browser.tabs.show(tab)
                tab.browser.present()

        def pause():
            view = tab.view

            def paused(_view, result):
                try:
                    stopped = view.evaluate_javascript_finish(result).to_string() == "paused"
                    button.set_icon_name(f"pipit-{'play' if stopped else 'pause'}-symbolic")
                except GLib.Error:
                    pass  # The page has just gone.

            if view:
                view.evaluate_javascript(_PAUSE, -1, WORLD, None, None, paused)

        def mute():
            tab.set_muted(not tab.muted)
            sound.set_icon_name(f"pipit-{'muted' if tab.muted else 'sound'}-symbolic")

        def small():
            from .mini_player import mini_player
            self.popdown()
            mini_player(tab.browser, tab)

        name = Gtk.Button(has_frame=False, hexpand=True, tooltip_text="Go to this tab",
                          child=box(True, 0, (short_label(tab.title, 28), short_label(
                              address.host_of(tab.uri), 28, "muted", "small"))))
        name.add_css_class("menu-row")
        name.connect("clicked", lambda _b: go())
        button = icon_button("pause", "Pause or go on", pause)
        sound = icon_button("muted" if tab.muted else "sound", "Sound on or off", mute)
        return box(spacing=2, children=(name, button, sound, icon_button(
            "mini", "Show it in the small window", small)))
