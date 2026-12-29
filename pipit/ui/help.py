"""Everything Pipit can do, in one list."""

from gi.repository import Gdk, Gtk

from .widgets import box, label

FEATURES = (
    ("Browsing", (
        ("Address bar", "Type an address or a search. Sites you know are suggested.", "Ctrl+L"),
        ("Find in page", "Search for a word on this page.", "Ctrl+F"),
        ("Reading view", "Shows only the article, without menus or clutter.", "Ctrl+Alt+R"),
        ("Zoom", "Make a page larger or smaller. Ctrl+0 resets it.", "Ctrl++  Ctrl+-"),
        ("Print or save as PDF", "Choose \"Print to File\" for a PDF.", "Ctrl+P"),
        ("Screenshot", "Saves the whole page as a picture in Downloads.", "Ctrl+Shift+S"),
        ("Full screen", "Hides everything but the page.", "F11"))),
    ("Tabs", (
        ("New tab", "Or press + beside your tabs.", "Ctrl+T"),
        ("Reopen closed tab", "Brings back the last one, with its history.", "Ctrl+Shift+T"),
        ("All tabs and memory", "Find a tab, see memory used, put tabs to sleep.",
         "Ctrl+Shift+A"),
        ("Tab menu", "Right-click a tab to pin, mute, copy or close it.", ""),
        ("Tabs at the side", "Easier to read with many tabs. Turn on in Settings.", ""),
        ("Open in the background", "Hold Ctrl and click a link, or use the middle button.", ""))),
    ("Privacy and safety", (
        ("Ad blocking", "Always on. Press the shield to turn it off for one site.", ""),
        ("Private window", "Forgets everything when closed.", "Ctrl+Shift+N"),
        ("Clear everything", "Closes all tabs and deletes history and logins.",
         "Ctrl+Shift+Delete"),
        ("Saved passwords", "Encrypted, and filled in only when you press the key.",
         "Ctrl+Shift+L"),
        ("Strong passwords", "Press the key in a sign-up form to create one.", ""),
        ("Password check", "Asks you to check the address before a first password.", ""),
        ("Secure connections", "Warns before opening a page that is not encrypted.", ""))),
    ("Your things", (
        ("Bookmarks", "Press the star. Folders and bookmarks appear under the address bar.", "Ctrl+D"),
        ("History", "Pages you have visited.", "Ctrl+H"),
        ("Downloads", "Files saved since Pipit was opened.", "Ctrl+J"),
        ("Import from another browser", "Bookmarks with their folders, history and passwords. In the menu.", ""))),
)


class Help(Gtk.Window):
    def __init__(self, parent):
        super().__init__(title="What Pipit can do", transient_for=parent, modal=True,
                         default_width=640, default_height=600, destroy_with_parent=True)
        content = box(True, 10, margin_top=20, margin_bottom=24, margin_start=24, margin_end=24)
        for heading, features in FEATURES:
            content.append(label(heading, "section", margin_top=10))
            for name, detail, keys in features:
                text = box(True, 0, (label(name), label(detail, "muted", wrap=True)), hexpand=True)
                row = box(spacing=16, children=(text,))
                if keys:
                    row.append(label(keys, "key", valign=Gtk.Align.CENTER))
                content.append(row)
        self.set_child(Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER))
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)

    def _on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False
