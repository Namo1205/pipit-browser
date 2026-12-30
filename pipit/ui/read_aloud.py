"""Read a page aloud with the voices of the system, paragraph by paragraph."""

import json
import re

from gi.repository import GLib, Gtk

from ..web.reader import WORLD
from .discard import discard
from .widgets import box, icon_button, label

SPEEDS = (("Slow", -30), ("Usual", 0), ("Faster", 20), ("Fast", 40), ("Very fast", 70))

# The paragraphs of the text, or only what is selected. They are kept to mark them later.
_COLLECT = """
(() => {
const chosen = String(getSelection()).trim();
const language = document.documentElement.lang || '';
if (chosen) {
    globalThis.pipitBlocks = [];
    return JSON.stringify({language, start: 0, texts: chosen.split(/\\n+/)});
}
const kinds = 'h1, h2, h3, h4, h5, h6, p, li, blockquote, dt, dd, figcaption';
const apart = 'nav, aside, footer, header, [role=navigation], [role=banner], [aria-hidden=true],'
    + ' button, form, sup, table';
const places = [...document.querySelectorAll('article, main, [role=main]')]
    .sort((a, b) => b.innerText.length - a.innerText.length);
const place = places[0] && places[0].innerText.length > 300 ? places[0] : document.body;
const blocks = [...place.querySelectorAll(kinds)].filter(e =>
    !e.closest(apart) && e.getClientRects().length && !e.querySelector(kinds)
    && /[\\p{L}\\p{N}]/u.test(e.innerText));
globalThis.pipitBlocks = blocks;
const seen = scrollY > innerHeight ? blocks.findIndex(
    e => e.getBoundingClientRect().bottom > 0) : 0;
const spoken = e => { const c = e.cloneNode(true); c.querySelectorAll('sup, style, script')
    .forEach(s => s.remove()); return c.textContent.replace(/\\s+/g, ' ').trim(); };
return JSON.stringify({language, start: Math.max(seen, 0), texts: blocks.map(spoken)});
})()
"""
_MARK = """
(number => {
let style = document.getElementById('pipit-read-style');
if (!style) {
    style = document.createElement('style');
    style.id = 'pipit-read-style';
    style.textContent = '[data-pipit-read] { background: rgba(240, 180, 90, .38) !important;'
        + ' box-shadow: 0 0 0 4px rgba(240, 180, 90, .38) !important; border-radius: 2px; }';
    document.head.append(style);
}
document.querySelectorAll('[data-pipit-read]').forEach(e => delete e.dataset.pipitRead);
const block = (globalThis.pipitBlocks || [])[number];
if (!block)
    return number < 0 && style.remove();
block.dataset.pipitRead = '1';
const area = block.getBoundingClientRect();
if (area.top < 60 || area.bottom > innerHeight - 90)
    scrollBy({top: area.top - innerHeight / 3, behavior: 'smooth'});
})(%d)
"""


def read_aloud(window):
    """Start, or stop if it is reading."""
    if window.reading_aloud:
        window.reading_aloud.close()
        return
    view = window.tabs.current.view
    if not view:
        return
    try:
        import speechd
    except ImportError:
        window.report("Reading aloud needs the package python3-speechd. Install it with:\n"
                      "sudo apt install python3-speechd")
        return

    def collected(_view, result):
        try:
            found = json.loads(view.evaluate_javascript_finish(result).to_string())
        except (GLib.Error, ValueError):
            return
        texts = [text for text in found["texts"] if isinstance(text, str)]
        if not texts or view is not window.tabs.current.view:
            window.toast("There is no text to read on this page")
            return
        try:
            client = speechd.SSIPClient("pipit")
        except Exception as error:  # Many kinds, all meaning that no voice is available
            window.report(f"The voices of the system did not start: {error}")
            return
        ReadAloud(window, view, client, speechd.CallbackType, found["language"], texts,
                  int(found["start"]))

    view.evaluate_javascript(_COLLECT, -1, WORLD, None, None, collected)


class ReadAloud(Gtk.Box):
    def __init__(self, window, view, client, events, language, texts, start):
        super().__init__(spacing=6)
        self.add_css_class("find-bar")
        self._window, self._view, self._client, self._events = window, view, client, events
        self._texts = texts
        self.place = start
        self.playing = False
        self._turn = 0  # Answers about older paragraphs are ignored.
        spoken = language.split("-")[0].lower()
        if re.fullmatch("[a-z]{2,3}", spoken):  # A page could send commands with it.
            self._client.set_language(spoken)
        self._play = icon_button("pause", "Pause or go on", self.toggle)
        self._where = label("", width_chars=20)
        speed = Gtk.DropDown.new_from_strings([name for name, _rate in SPEEDS])
        speed.set_selected(1)
        speed.connect("notify::selected", lambda d, _p: self._set_speed(
            SPEEDS[d.get_selected()][1]))
        for widget in (Gtk.Image(icon_name="pipit-speak-symbolic", margin_start=4), self._where,
                       box(hexpand=True), icon_button("up", "Paragraph before", lambda:
                                                      self.go(self.place - 1)),
                       self._play,
                       icon_button("down", "Next paragraph", lambda: self.go(self.place + 1)),
                       speed, icon_button("close", "Stop reading", self.close)):
            self.append(widget)
        window.reading_aloud = self
        window.page_bars.append(self)
        self._signals = [(view, view.connect("load-changed", lambda *_: self.close())),
                         (view, view.connect("unrealize", lambda *_: self.close()))]
        self.go(start)

    def _set_speed(self, rate):
        self._client.set_rate(rate)
        if self.playing:
            self.go(self.place)

    def go(self, place):
        """Read from this paragraph on."""
        if not 0 <= place < len(self._texts):
            self.close()
            return
        self.place, self.playing = place, True
        self._turn += 1
        turn = self._turn
        self._play.set_icon_name("pipit-pause-symbolic")
        self._where.set_text(f"Paragraph {place + 1} of {len(self._texts)}")
        self._view.evaluate_javascript(_MARK % place, -1, WORLD, None, None, None)

        def said(kind, **_more):  # In a thread of its own
            if kind == self._events.END:
                GLib.idle_add(finished)

        def finished():
            if turn == self._turn and self.playing:
                self.go(self.place + 1)
            return GLib.SOURCE_REMOVE

        self._client.cancel()
        self._client.speak(self._texts[place], callback=said,
                           event_types=(self._events.END,))

    def toggle(self):
        if self.playing:
            self.playing = False
            self._client.cancel()
            self._play.set_icon_name("pipit-play-symbolic")
        else:
            self.go(self.place)

    def close(self):
        if self._window.reading_aloud is not self:
            return
        self._window.reading_aloud = None
        self.playing = False
        for source, signal in self._signals:
            source.disconnect(signal)
        self._view.evaluate_javascript(_MARK % -1, -1, WORLD, None, None, None)
        self._client.cancel()
        self._client.close()
        self._window.page_bars.remove(self)
        discard(self)
