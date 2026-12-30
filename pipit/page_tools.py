"""What the user can do with the page in front: print, save, share, translate…"""

import base64
import binascii
import json
import os
from urllib.parse import quote

from gi.repository import GLib, Gtk

from .core import address, filenames
from .web.reader import WORLD

IMAGE_SEARCH = "https://lens.google.com/uploadbyurl?url="
_SELECTION = "String(getSelection()).trim()"
# What a video shows now, in its full size. Empty if its site does not allow that.
_VIDEO_PICTURE = """
(wanted => {
    const all = [...document.querySelectorAll('video')].filter(v => v.videoWidth);
    const video = all.find(v => v.currentSrc === wanted)
        || all.sort((a, b) => b.clientWidth - a.clientWidth)[0];
    if (!video) return '';
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    try { return canvas.toDataURL('image/png').split(',')[1]; } catch { return ''; }
})(%s)
"""


def _file_name(title, ending):
    return filenames.sanitise((title or "Page").replace("/", "-")[:80] + ending)


class PageTools:
    def __init__(self, window):
        self._window = window

    @property
    def tab(self):
        return self._window.tabs.current

    def ask_page(self, script, done, view=None):
        """Run a script apart from the page's own; `done(text)`, or nothing if it failed."""
        view = view or self.tab.view

        def finished(_view, result):
            try:
                done(view.evaluate_javascript_finish(result).to_string())
            except GLib.Error:
                pass  # The page has just gone.

        if view:
            view.evaluate_javascript(script, -1, WORLD, None, None, finished)

    # Paper and files

    def print_page(self):
        from gi.repository import WebKit
        if self.tab.view:
            WebKit.PrintOperation.new(self.tab.view).run_dialog(self._window)

    def _place(self, name):
        """A free path in the downloads folder."""
        from .web.downloads import folder
        place = folder(self._window.settings)
        os.makedirs(place, exist_ok=True)
        return filenames.unique(place, name)

    def _saved(self, path):
        self._window.toast(f"Saved in {os.path.basename(os.path.dirname(path))}: "
                           f"{os.path.basename(path)}")

    def save_pdf(self):
        """Straight into the downloads folder, without a dialog."""
        from gi.repository import WebKit
        printers = []

        def look(printer, *_):
            if printer.is_virtual() and printer.accepts_pdf():
                printers.append(printer.get_name())
            return bool(printers)  # One is enough.

        Gtk.enumerate_printers(look, None, True)
        if not self.tab.view or not printers:
            self.print_page()
            return
        try:
            path = self._place(_file_name(self.tab.title, ".pdf"))
        except OSError as error:
            self._window.report(str(error))
            return
        settings = Gtk.PrintSettings()
        settings.set_printer(printers[0])
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
        settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, GLib.filename_to_uri(path, None))
        operation = WebKit.PrintOperation.new(self.tab.view)
        operation.set_print_settings(settings)
        failures = []
        operation.connect("failed", lambda _o, error: failures.append(error.message))
        operation.connect("finished", lambda _o: self._window.report(failures[0]) if failures
                          else self._saved(path))
        operation.print_()

    def save_page(self):
        from gi.repository import WebKit
        tab = self.tab
        if not tab.view:
            return

        def chosen(dialog, result):
            try:
                file = dialog.save_finish(result)
            except GLib.Error:
                return  # Cancelled.
            tab.view.save_to_file(file, WebKit.SaveMode.MHTML, None, saved)

        def saved(view, result):
            try:
                view.save_to_file_finish(result)
            except GLib.Error as error:
                self._window.report(error.message)

        Gtk.FileDialog(title="Save page", initial_name=_file_name(tab.title, ".mhtml")).save(
            self._window, None, chosen)

    def open_file(self):
        def chosen(dialog, result):
            try:
                self._window.open_tab(dialog.open_finish(result).get_uri())
            except GLib.Error:
                pass  # Cancelled.
        Gtk.FileDialog(title="Open file").open(self._window, None, chosen)

    def screenshot(self, whole=True):
        from gi.repository import WebKit
        tab = self.tab
        if not tab.view:
            return

        def taken(view, result):
            try:
                path = self._place(_file_name("Screenshot " + tab.title, ".png"))
                if not view.get_snapshot_finish(result).save_to_png(path):
                    raise OSError("The picture could not be saved.")
                self._saved(path)
            except (GLib.Error, OSError) as error:
                self._window.report(str(error))

        tab.view.get_snapshot(
            WebKit.SnapshotRegion.FULL_DOCUMENT if whole else WebKit.SnapshotRegion.VISIBLE,
            WebKit.SnapshotOptions.NONE, None, taken)

    def video_picture(self, uri=""):
        """What a video shows at this moment; or the page as it is seen, if that fails."""
        title = self.tab.title

        def got(text):
            try:
                data = base64.b64decode(text, validate=True)
                if not data:
                    raise ValueError
                path = self._place(_file_name("Video " + title, ".png"))
                with open(path, "xb") as file:
                    file.write(data)
                self._saved(path)
            except (ValueError, binascii.Error):
                self.screenshot(whole=False)
            except OSError as error:
                self._window.report(str(error))

        self.ask_page(_VIDEO_PICTURE % json.dumps(uri), got)

    # Looking closer

    def inspect(self):
        view = self.tab.view
        if view:
            view.get_settings().set_enable_developer_extras(True)
            view.get_inspector().show()

    def show_source(self):
        if address.host_of(self.tab.uri):
            self._window.open_tab("view-source:" + self.tab.uri, after=self.tab)

    def set_caret(self, on):
        """A text cursor in pages, for selecting with the keyboard."""
        self._window.engine.caret = on
        for window in (self._window, *self._window.sisters()):
            for view in window.views():
                view.get_settings().set_enable_caret_browsing(on)
        self._window.toast("Text cursor on: move with the arrow keys, select with Shift. "
                           "F7 turns it off." if on else "Text cursor off")

    # Sending it elsewhere

    def translate(self):
        """In a new tab, by Google: it has to know the address for this."""
        self._window.ask(
            "Translate this page with Google?", "Google is sent the page's address and reads "
            "the page itself. Pages that need you to be signed in do not work.", "Translate",
            self.translate_now)

    def translate_now(self):
        self._window.open_tab(address.translated(self.tab.uri, self.language()), after=self.tab)

    @staticmethod
    def language():
        return GLib.get_language_names()[0].partition("_")[0].partition(".")[0]

    def translate_text(self, text):
        self._window.open_tab(
            f"https://translate.google.com/?sl=auto&tl={quote(self.language())}"
            f"&text={quote(text[:4000])}&op=translate", after=self.tab)

    def search_image(self, uri):
        self._window.open_tab(IMAGE_SEARCH + quote(uri, safe=""), after=self.tab)

    def with_selection(self, run):
        """`run(text)` with what is selected on the page, if anything."""
        self.ask_page(_SELECTION, lambda text: text and run(text))

    def share(self):
        tab = self.tab
        self.with_selection_or_none(lambda text: self.share_link(tab.uri, tab.title, text))

    def share_link(self, uri, title, selected=""):
        from .ui.share import Share
        Share(self._window, uri, title, selected).present()

    def with_selection_or_none(self, run):
        if self.tab.view:
            self.ask_page(_SELECTION, run)

    def open_elsewhere(self):
        """Let the user pick another installed browser for this page."""
        from .ui.app_chooser import choose_browser
        if address.host_of(self.tab.uri):
            choose_browser(self._window, self.tab.uri, self._window.report)

    def read_aloud(self):
        from .ui.read_aloud import read_aloud
        read_aloud(self._window)

    def mini_player(self):
        from .ui.mini_player import mini_player
        mini_player(self._window, self.tab)

    def install_app(self):
        from .ui.install_app import InstallApp
        InstallApp(self._window, self.tab).present()
