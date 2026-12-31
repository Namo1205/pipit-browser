"""What a page keeps for one tab only (its sessionStorage), over a sleep.

Some sites keep the login there. WebKit forgets it with the page, so Pipit keeps it in
memory while the tab sleeps and gives it back to the same site, and to no other.
"""

import json

from gi.repository import GLib, WebKit

MOST = 500_000  # Characters. More would cost what the sleep saves.
SECONDS = 1     # Then the page is too busy to answer.
_WORLD = "pipit"  # Out of reach of the page

_READ = """
(() => {
    try {
        if (!sessionStorage.length) return '';
        const text = JSON.stringify([location.origin, Object.entries(sessionStorage)]);
        return text.length > %d ? '' : text;
    } catch { return ''; }  // Pages without an address of their own have none.
})()
""" % MOST
_WRITE = """
(() => {
    try {
        const [origin, entries] = JSON.parse(%s);
        if (location.origin === origin && !sessionStorage.length)
            for (const [key, value] of entries) sessionStorage.setItem(key, value);
    } catch {}
})()
"""


def read(view, done):
    """`done(text)` once, at the latest after SECONDS. The text is empty if there is nothing."""
    waiting = [done]

    def finish(text):
        if waiting:
            waiting.pop()(text)

    def answered(view, result):
        try:
            finish(view.evaluate_javascript_finish(result).to_string())
        except GLib.Error:
            finish("")

    GLib.timeout_add_seconds(SECONDS, lambda: finish(""))
    view.evaluate_javascript(_READ, -1, _WORLD, None, None, answered)


def give_back(view, text):
    """Call before the page loads. Returns what `stop` needs."""
    script = WebKit.UserScript.new_for_world(
        _WRITE % json.dumps(text), WebKit.UserContentInjectedFrames.TOP_FRAME,
        WebKit.UserScriptInjectionTime.START, _WORLD, None, None)
    view.get_user_content_manager().add_script(script)
    return script


def stop(view, script):
    """After the page has it. Otherwise signing out there would not last."""
    view.get_user_content_manager().remove_script(script)
