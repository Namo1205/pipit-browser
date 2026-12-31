"""Small scripts for pages that Ubuntu's web engine, WebKitGTK 2.52, does not get along with."""

from gi.repository import WebKit

# XChat opens only where pages can keep files of their own (navigator.storage). It gets along
# when the browser refuses to keep them, so on X this says that it does. The engine has such a
# storage, but switched off, and for good reasons in WebKitGTK 2.52: pages cannot write into it
# the usual way, the other way leaves copies in /tmp, and clearing website data forgets it.
_REFUSED_STORAGE = """
if (!navigator.storage) {
    const refuse = async () => { throw new DOMException('Not available here', 'SecurityError'); };
    const no = async () => false;
    Object.defineProperty(Navigator.prototype, 'storage', {
        configurable: true, enumerable: true,
        value: Object.freeze({getDirectory: refuse, estimate: refuse, persist: no, persisted: no}),
    });
}
"""

# In a PDF, the last line drawn got lost on saving if it was short, such as the dot on an i.
# The viewer takes a short line back if the mouse is pressed again before it is finished. It
# stops listening for that through a signal of AbortSignal.any, which the engine sometimes
# throws away too early. This one is kept for as long as those it depends on.
_KEPT_SIGNALS = """
AbortSignal.any = signals => {
    const all = new AbortController();
    for (const one of signals) {
        if (one.aborted)
            all.abort(one.reason);
        else
            one.addEventListener('abort', () => all.abort(one.reason), {once: true});
    }
    return all.signal;
};
"""
_TOP, _EVERY = (WebKit.UserContentInjectedFrames.TOP_FRAME,
                WebKit.UserContentInjectedFrames.ALL_FRAMES)
FIXES = [  # Script, in which frames and on which pages
    (_REFUSED_STORAGE, _TOP, ["https://x.com/*", "https://chat.x.com/*"]),
    (_KEPT_SIGNALS, _EVERY, ["webkit-pdfjs-viewer://*/*"]),
]
