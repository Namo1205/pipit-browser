"""Copy a password so that it does not stay in the clipboard."""

from gi.repository import Gdk, GLib

SECONDS = 30
_current = None


def copy(text):
    global _current
    data = text.encode()
    # The second format asks clipboard history programs not to record it.
    provider = Gdk.ContentProvider.new_union([
        Gdk.ContentProvider.new_for_bytes("text/plain;charset=utf-8", GLib.Bytes.new(data)),
        Gdk.ContentProvider.new_for_bytes("text/plain", GLib.Bytes.new(data)),
        Gdk.ContentProvider.new_for_bytes("x-kde-passwordManagerHint", GLib.Bytes.new(b"secret"))])
    _current = provider
    Gdk.Display.get_default().get_clipboard().set_content(provider)
    GLib.timeout_add_seconds(SECONDS, lambda: clear(provider) and False)


def clear(provider=None):
    """Empty the clipboard if it still holds what was copied here."""
    global _current
    if not _current or provider not in (None, _current):
        return
    clipboard = Gdk.Display.get_default().get_clipboard()
    if clipboard.get_content() == _current:
        clipboard.set_content(None)
    _current = None
