"""Everything Pipit can do, in one list with a search."""

from gi.repository import Gtk

from .menu import shortcut
from .widgets import box, as_dialog, label, scrolled

FEATURES = (  # Name, what it does, and its action or keys
    ("Finding things", (
        ("Address bar", "Type an address or a search. Known sites are finished for you. F6 "
         "changes between the page and the bar.", "focus-address"),
        ("Sums", "Type 12*7 or =sqrt(2) in the address bar to see the result.", ""),
        ("Search words", "Type w, yt, map or gh, a space, and what you look for. Add your own in "
         "Settings.", ""),
        ("Actions", "Type what you want to do, such as \"screenshot\" or \"clear\".", ""),
        ("Other tabs", "Start with @tabs, @bookmarks or @history to look only there.", ""),
        ("Find in page", "Search for a word on this page.", "find"),
        ("Search by picture", "Right-click a picture to look for others like it.", ""),
        ("Selected text", "Right-click it to search, translate, read aloud or link to it.", ""))),
    ("Pages", (
        ("Reading view", "Only the article. Change letters, size and ground above it.",
         "reading"),
        ("Read aloud", "With the voices of your system, paragraph by paragraph.", "read-aloud"),
        ("Page size", "Ctrl and the mouse wheel, or the keys. Remembered for each site.",
         "zoom-in"),
        ("Screenshot", "The whole page as a picture in Downloads.", "screenshot"),
        ("Save as PDF", "Straight into Downloads. In the menu.", ""),
        ("Print", "On paper or into a file.", "print"),
        ("Translate", "Opens Google's translated copy of a page. A button beside the address "
         "offers it when a page is in a language you do not read.", ""),
        ("Share", "A code for your phone's camera, a link to selected text, or an email.", ""),
        ("PDF files", "Read, highlight, write, draw and sign in them, then save the result.", ""),
        ("Email links", "Open in Ubuntu's mail program, or in Gmail, Outlook, Yahoo Mail or a site "
         "of yours. In Settings.", ""),
        ("Links without tracking", "Right-click a link. Parts that only tell who shared it are "
         "left out.", ""),
        ("Mini player", "A video in a small window above all others. In the menu.", ""),
        ("Picture from a video", "Right-click a video to save the moment you see.", ""),
        ("Playing now", "A button beside the address while another tab plays sound.", ""),
        ("Keep as an app", "A page with its own window and its own place in your system's "
         "menu.", ""),
        ("Text cursor", "Select on a page with the arrow keys and Shift.", "caret"),
        ("Full screen", "Hides everything but the page.", "fullscreen"),
        ("No connection", "Pipit opens the page by itself when you are back. A small game helps "
         "you wait.", ""))),
    ("Tabs", (
        ("New tab", "The middle button on + opens the text selected anywhere.", "new-tab"),
        ("All tabs", "A list with a search, beside the page.", "tabs-panel"),
        ("Groups", "Right-click a tab. Click a group's name to hide its tabs, or put it away "
         "for later.", ""),
        ("Split view", "Two pages side by side. Or drop a tab at the side of a page.", "split"),
        ("Tabs at the side", "Easier to read with many tabs. In Settings.", ""),
        ("A look at a tab", "Hold the mouse over it for a small picture and its memory.", ""),
        ("Files and links", "Drop them on the tabs to open them.", ""),
        ("Reopen", "The tab or window closed last. Right-click + to choose one.", "reopen-tab"),
        ("Several tabs", "Pick them with Ctrl or Shift, then right-click one. They can also move "
         "to another window.", ""),
        ("In the background", "Click a link with Ctrl or the middle button.", ""))),
    ("Memory", (
        ("Sleeping tabs", "Tabs you do not use give their memory back and wake when you return. "
         "Right-click a tab to keep it awake.", ""),
        ("Memory", "What each tab uses, and what was given back.", "show-memory"),
        ("How much to save", "Three levels and a goal in megabytes, in Settings.", ""),
        ("On battery", "Tabs sleep sooner without the charger.", ""))),
    ("Your things", (
        ("Bookmarks", "Press the star. Drag them on the bar and into folders.", "bookmark"),
        ("All bookmarks", "Search, edit, import and export.", "show-bookmarks"),
        ("Read later", "Keeps a copy that also opens without a connection.", "read-later"),
        ("History", "Everything you visited, by day.", "show-history"),
        ("Downloads", "Also those from before. Right-click one, for example to open all files of "
         "its kind by themselves.", "show-downloads"),
        ("Profiles", "Separate bookmarks, logins and passwords for each person. Press the round "
         "button at the top. Right-click a link to open it in another profile.", "profiles"),
        ("Add-ons", "Your own scripts and styles for pages. In Settings.", ""),
        ("Backup", "Everything in one locked file, for another computer. In Settings.", ""),
        ("From another browser", "Bookmarks, history and passwords. In the menu.", ""))),
    ("Privacy and safety", (
        ("Ad blocking", "Always on. The shield turns it off for one site.", ""),
        ("Safety check", "Looks at passwords, permissions, lists and updates. In the menu.", ""),
        ("Dangerous sites", "Pipit warns you, and compares on your computer only.", ""),
        ("Passwords", "Encrypted, and filled in only when you press the key. Also finds weak and "
         "leaked ones, and reads or writes the files of other browsers.", "fill-password"),
        ("Addresses and cards", "For long forms. Never the three digits on the back.", ""),
        ("What a site may do", "Camera, place, sound and more, behind the shield. What no site "
         "may ask for is in Settings.", ""),
        ("Stay signed in", "As in other browsers. Or turn it off in Settings: then Pipit asks for "
         "each site, and other logins end when it closes.", ""),
        ("Private window", "Forgets everything when closed.", "new-private"),
        ("Guest window", "For somebody else. Behind the round button at the top.", ""),
        ("Clear data", "The last hour, the last week or everything.", "clear-data"))),
    ("What does not work", (
        ("Video calls", "Ubuntu's web engine cannot do Meet, Zoom or Teams calls yet. Open them "
         "with \"Other browser\" in the menu.", ""),
        ("Paid films and music", "Netflix, Hotstar and Spotify need a copy protection that only "
         "a few companies may use.", ""),
        ("Passkeys", "Sites ask for a password or a code instead.", ""),
        ("Chrome's extensions", "Scripts for Tampermonkey work, as add-ons.", ""))),
)


class Help(Gtk.Window):
    def __init__(self, parent):
        super().__init__(title="What Pipit can do", transient_for=parent, modal=True,
                         default_width=660, default_height=620, destroy_with_parent=True)
        self.search = Gtk.SearchEntry(placeholder_text="Search", margin_top=16, margin_start=24,
                                      margin_end=24)
        self.search.connect("search-changed", lambda _e: self._filter())
        self.search.connect("stop-search", lambda _e: self.close())
        content = box(True, 10, margin_top=6, margin_bottom=24, margin_start=24, margin_end=24)
        self.parts = []  # (heading, [(row, its words)])
        for name, features in FEATURES:
            heading, rows = label(name, "section", margin_top=12), []
            content.append(heading)
            for title, detail, action in features:
                keys = shortcut(action)
                row = box(spacing=16, children=(box(True, 0, (
                    label(title), label(detail, "muted", wrap=True)), hexpand=True),))
                if keys:
                    row.append(label(keys, "key", valign=Gtk.Align.CENTER))
                content.append(row)
                rows.append((row, f"{name} {title} {detail} {keys}".lower()))
            self.parts.append((heading, rows))
        self.set_child(box(True, 4, (self.search, scrolled(content, vexpand=True))))
        as_dialog(self)

    def _filter(self):
        words = self.search.get_text().lower().split()
        for heading, rows in self.parts:
            for row, text in rows:
                row.set_visible(all(word in text for word in words))
            heading.set_visible(any(row.get_visible() for row, _text in rows))
