"""A page's video in a small window that stays above the others.

The page itself moves there and back, so this needs no more memory. It keeps playing
where it was.
"""

from gi.repository import GLib, Gtk

from .. import x11
from ..web.reader import WORLD
from .discard import discard_when_closed
from .widgets import box, icon_button, label, text_button

WIDTH, HEIGHT = 480, 270

# Show only the video, or the frame with it. Everything around it must not hold it back.
_START = """
(() => {
const size = e => { const r = e.getBoundingClientRect(); return r.width * r.height; };
const largest = list => list.filter(e => size(e) > 20000).sort((a, b) => size(b) - size(a))[0];
const videos = [...document.querySelectorAll('video')];
const target = largest(videos.filter(v => !v.paused)) || largest(videos)
    || largest([...document.querySelectorAll('iframe')]);
if (!target)
    return '';
const style = document.createElement('style');
style.id = 'pipit-mini-style';
style.textContent = `
    html, body { overflow: hidden !important; background: #000 !important; }
    [data-pipit-mini="around"] { transform: none !important; filter: none !important;
        perspective: none !important; contain: none !important; will-change: auto !important;
        overflow: visible !important; clip-path: none !important; opacity: 1 !important;
        z-index: 2147483647 !important; backdrop-filter: none !important; mask: none !important;
        container-type: normal !important; content-visibility: visible !important; }
    [data-pipit-mini="self"] { position: fixed !important; inset: 0 !important;
        margin: 0 !important; width: 100vw !important; height: 100vh !important;
        max-width: none !important; max-height: none !important;
        min-width: 0 !important; min-height: 0 !important;
        transform: none !important; object-fit: contain !important; background: #000 !important;
        z-index: 2147483647 !important; border: 0 !important; }`;
document.head.append(style);
target.dataset.pipitMini = 'self';
for (let e = target.parentElement; e && e !== document.documentElement; e = e.parentElement)
    e.dataset.pipitMini = 'around';
const had = target.controls;
if (target instanceof HTMLVideoElement) {
    target.dataset.pipitControls = had ? '1' : '';
    target.controls = true;
}
return target.videoWidth ? target.videoWidth + 'x' + target.videoHeight : '16x9';
})()
"""
_END = """
(() => {
document.getElementById('pipit-mini-style')?.remove();
for (const e of document.querySelectorAll('[data-pipit-mini]')) {
    if ('pipitControls' in e.dataset) {
        e.controls = Boolean(e.dataset.pipitControls);
        delete e.dataset.pipitControls;
    }
    delete e.dataset.pipitMini;
}
})()
"""


def mini_player(window, tab):
    """Open the player for a tab, or bring its video back."""
    if tab.mini:
        tab.mini.close()
        return
    view = tab.view
    if not view:
        return

    def found(_view, result):
        try:
            size = view.evaluate_javascript_finish(result).to_string()
        except GLib.Error:
            size = ""
        if not size:
            window.toast("There is no video on this page")
        elif view is tab.view and not tab.mini:
            width, _, height = size.partition("x")
            MiniPlayer(window, tab, int(width) / max(int(height), 1)).present()

    view.evaluate_javascript(_START, -1, WORLD, None, None, found)


class MiniPlayer(Gtk.Window):
    def __init__(self, window, tab, shape):
        """`shape` is the width of the video divided by its height."""
        height = int(WIDTH / shape) if shape >= 1 else WIDTH
        super().__init__(title=f"{tab.title} - Pipit", decorated=False,
                         default_width=int(height * shape) if shape < 1 else WIDTH,
                         default_height=min(max(height, 160), 640))
        self.add_css_class("mini-player")
        self._window, self._tab, self._view = window, tab, tab.view
        tab.lend_view(box(True, 14, (
            label("This video plays in the small window", "section", xalign=0.5),
            text_button("Bring it back", self.close, halign=Gtk.Align.CENTER)),
            halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True))
        tab.mini = self
        handle = Gtk.WindowHandle(valign=Gtk.Align.START, child=box(children=(
            Gtk.Box(hexpand=True),
            icon_button("back", "Back to the tab", lambda: self._go_back()),
            icon_button("close", "Close", self.close))))
        handle.add_css_class("mini-bar")
        self._bar = Gtk.Revealer(child=handle, valign=Gtk.Align.START,
                                 transition_type=Gtk.RevealerTransitionType.CROSSFADE)
        area = Gtk.Overlay(child=self._view)
        area.add_overlay(self._bar)
        self.set_child(area)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self._bar.set_reveal_child(True))
        motion.connect("leave", lambda *_: self._bar.set_reveal_child(False))
        self.add_controller(motion)
        self._area = area
        self.connect("map", lambda _w: GLib.idle_add(lambda: x11.keep_above(self) and False))
        self.connect("close-request", lambda _w: self.give_back())
        discard_when_closed(self)

    def _go_back(self):
        self.close()
        self._window.tabs.show(self._tab)
        self._window.present()

    def give_back(self):
        """Put the page into its tab again. Also when it leaves for another page."""
        tab, view, self._tab.mini = self._tab, self._view, None
        if self._area.get_child() is view:
            self._area.set_child(None)
        if tab.view is view:
            view.evaluate_javascript(_END, -1, WORLD, None, None, None)
            tab.show_view()
        return False
