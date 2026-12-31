"""Drives the real browser: what it can do beyond showing pages."""

import base64
import gc
import json
import math
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import weakref
from pathlib import Path
from unittest import mock

# First: it gets this process ready for the others.
from .browser import (FILES, KEYS, PAGES, PROFILE, Browser, cookies, requests, spin,
                      web_processes)

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, WebKit

from pipit import background
from pipit.core import dangerous, limits, storage, web_app
from pipit.core.logins import Key
from pipit.keys import NUMBERS, PAGE_FIRST, SHORTCUTS
from pipit.tabs.tab import SUSPENDED
from pipit.ui import launch

PAGES.update({
    "/film": "<title>Film</title><p>Before</p><video autoplay loop muted src=/film.webm "
             "style='width:320px;height:180px'></video>",
    "/tone": "<title>Tone</title><audio autoplay loop src=/tone.wav></audio>",
    "/clicked": "<script>setInterval(()=>document.title="
                "'Clicked: '+navigator.userActivation.hasBeenActive,100)</script>",
    "/note": "<title>Note</title><script>const ask=()=>Notification.requestPermission().then("
             "()=>{window.n=new Notification('Hello',{body:'You there'});"
             "n.onclick=()=>document.title='Clicked'})</script>",
    "/busy": "<title>Busy</title><body onmousedown='setTimeout(()=>{const e=Date.now()+20000;"
             "while(Date.now()<e);},50)' style='height:600px'>text",
    "/calm": "<title>Calm</title><body style='height:600px'>text",
    "/deutsch": "<html lang=de-DE><title>Deutsch</title><p>Guten Tag</p>",
    "/long": "<title>Long</title>" + "".join(
        f"<p id=p{n}>Paragraph number {n} has a few words of its own.</p>" for n in range(60)),
    "/address": "<title>Address</title><form><input name=full_name><input name=street_address>"
                "<input name=city><input name=pin_code><select name=country><option>Brazil"
                "<option>India</select><input name=phone><input name=promo></form>",
    "/card": "<title>Card</title><form><input autocomplete=cc-name>"
             "<input autocomplete=cc-number><select autocomplete=cc-exp-month><option>7<option>8"
             "</select><input name=expiry placeholder='MM/YYYY'><input name=cvv></form>",
    "/store": "<title>Store</title><script>localStorage.known='yes';"
              "document.cookie='badge=1;max-age=99999'</script>",
})
FILES["/paper.pdf"] = "application/pdf", b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj " \
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj " \
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]>>endobj\ntrailer<</Root 1 0 R>>"
_SECOND = 8000
FILES["/film.webm"] = "video/webm", base64.b64decode(
    "GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAHVEU2bdLpNu4tTq4QVSalmU6yB"
    "oU27i1OrhBZUrmtTrIHGTbuMU6uEElTDZ1OsggEMTbuMU6uEHFO7a1OsggG/7AEAAAAAAABZAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAVSalmoCrXsYMPQkBNgIRMYXZmV0GETGF2ZkSJiECPQAAAAAAAFlSua8GuAQAAAAAAADjXgQFz"
    "xYgAAAAAAAAAAZyBACK1nIN1bmSIgQCGhVZfVlA4g4EBI+ODhB3NZQDgibCBILqBEpqBAhJUw2fQc3PNY8CLY8WI"
    "AAAAAAAAAAFnyJhFo4dFTkNPREVSRIeLTGF2YyBsaWJ2cHhnyKFFo4hEVVJBVElPTkSHkzAwOjAwOjAxLjAwMDAw"
    "MDAwMAAfQ7Z12eeBAKO9gQAAgNACAJ0BKiAAEgAARwiFhYiFhIgCAgJ1qgP4AgghCD0A/vsZy/9g7+g7+g7/VM//"
    "Fb/it/xW//icQKOVgQH0ALEBAAcQ7AAYABhYL/QACHAAHFO7a5G7j7OBALeK94EB8YIBYfCBAw==")
# Two seconds of a tone that nobody can hear: almost no volume.
FILES["/tone.wav"] = "audio/wav", struct.pack(
    "<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + 4 * _SECOND, b"WAVE", b"fmt ", 16, 1, 1, _SECOND,
    2 * _SECOND, 2, 16, b"data", 4 * _SECOND) + b"".join(
        struct.pack("<h", int(40 * math.sin(n / 3))) for n in range(2 * _SECOND))


class Chosen:
    """Stands in for Gtk.FileDialog: the user picks this file."""

    path = None

    def __init__(self, **_properties):
        pass

    def save(self, _window, _cancellable, chosen):
        GLib.idle_add(lambda: chosen(self, None) and False)

    open = save

    def save_finish(self, _result):
        return Gio.File.new_for_path(str(self.path))

    open_finish = save_finish


class FeatureTest(Browser):
    def asleep(self, *names):
        """Tabs that load when they are looked at."""
        return [self.tabs.open(asleep=(f"{self.base}/{name}", name.capitalize()), background=True)
                for name in names]

    def loaded(self, tab, title):
        self.wait(lambda: tab.title == title and not tab.loading, title)

    def set(self, key, value):
        """As the window for settings does it."""
        self.me.settings[key] = value
        self.app.setting_changed(key)

    def press_notice(self, text):
        self.window.notice.press(text)
        spin(0.1)

    # Tabs and windows

    def test_groups_fold_and_can_be_put_away(self):
        one = self.open("/one")
        two, click, form = self.asleep("two", "click", "form")
        group = self.tabs.group([one, two])
        group.name = "Trip"
        self.tabs.show(form)
        self.loaded(form, "Form")
        self.tabs.fold(group, True)
        self.assertEqual(one.state, SUSPENDED)
        self.assertEqual(self.tabs.order.shown(), [click, form])
        self.tabs.step(1)  # Hidden tabs are passed over.
        self.assertIs(self.tabs.current, click)
        self.tabs.show(two)  # Looking at one of them shows all.
        self.assertFalse(group.folded)

        self.window.put_away(group)
        self.assertEqual(self.tabs.all(), [click, form])
        away, = self.window.put_away_groups()
        self.assertEqual([tab["title"] for tab in away["tabs"]], ["One", "Two"])
        panel = self.window.side.open("tabs")
        self.addCleanup(self.window.side.close)
        spin(0.2)
        self.assertIn("Trip · 2", self.texts(panel))
        self.button(panel, "Open these tabs again").emit("clicked")
        self.assertEqual(self.window.put_away_groups(), [])
        again, = self.tabs.order.groups()
        self.assertEqual((again.name, len(self.tabs.order.members(again))), ("Trip", 2))
        self.assertEqual(self.tabs.current.title, "One")

    def test_split_view(self):
        one = self.open("/one")
        two = self.window.open_tab(self.base + "/two")
        self.loaded(two, "Two")
        self.act("split")
        self.assertIs(self.tabs.partner(two), one)
        self.assertEqual((one.view.get_mapped(), two.view.get_mapped()), (True, True))
        self.assertEqual(self.tabs.sleep_others(), 0)  # Both are in use.
        before = self.tabs.all()
        self.tabs.swap(two)
        self.assertEqual(self.tabs.all(), before[::-1])
        self.act("split")
        self.assertIsNone(self.tabs.partner(two))
        self.assertIs(self.tabs.current, two)
        self.assertFalse(one.view.get_mapped())
        self.window.open_beside(self.base + "/form", two)
        beside = self.tabs.partner(two)
        self.loaded(beside, "Form")
        self.tabs.close(beside)
        self.assertIsNone(self.tabs.partner(two))
        self.assertTrue(two.view.get_mapped())

    def test_tabs_at_the_side(self):
        side = self.window.side
        side.close()  # An earlier test may have left it open.
        self.window.toggle_side_tabs()
        try:
            self.assertFalse(self.window._tab_bar.get_visible())
            self.assertEqual(side.current, "tabs")
            side.open("history")
            side.close()  # The tabs come back in its place.
            self.assertEqual(side.current, "tabs")
        finally:
            self.window.toggle_side_tabs()
        self.assertEqual(side.current, "")
        self.assertTrue(self.window._tab_bar.get_visible())

    def test_windows_return_after_a_crash(self):
        self.open("/one")
        self.tabs.pin(self.asleep("two")[0], True)
        second = self.app.open_window(self.me)
        self.open("/form", tab=second.tabs.current)
        self.me.save_session()  # As every ten seconds. Then the power fails.
        windows, properly = self.me.last_session()
        self.assertEqual((len(windows), properly), (2, False))
        second.close()
        self.tabs.close_all()

        self.me.lost = windows
        self.window.refresh()
        self.assertIn("not closed properly", self.message())
        self.assertIn("3 tabs were open", self.message())
        self.press_notice("Open again")
        self.assertEqual(self.message(), "")
        self.assertEqual([len(w.tabs.all()) for w in self.me.windows], [1, 2])
        self.assertEqual([(t.title, t.pinned) for t in self.tabs.all()],
                         [("Two", True), ("One", False)])
        other = self.me.windows[0]
        self.loaded(other.tabs.current, "Form")
        other.close()

    def test_closed_window_comes_back(self):
        second = self.app.open_window(self.me)
        self.open("/two", tab=second.tabs.current)
        second.own_name = "Work"
        second.close()
        self.wait(lambda: self.me.windows == [self.window], "window to close")
        self.tabs.closed.clear()
        self.act("reopen-tab")
        again = self.me.windows[0]
        self.assertIsNot(again, self.window)
        self.loaded(again.tabs.current, "Two")
        self.assertEqual(again.get_title(), "Work - Pipit")
        again.close()

    def test_page_kept_as_an_app(self):
        from pipit.ui.install_app import InstallApp
        self.open("/one")
        self.act("install-app")
        window = self.dialog(InstallApp)
        window.name.set_text("My one")
        window.accept()
        file = web_app.find(self.base + "/one")
        self.assertIn("Name=My one\n", file.read_text())
        self.app.open_web_app(self.me, self.base + "/one")
        plain = next(w for w in self.me.windows if w.web_app)
        self.loaded(plain.tabs.current, "One")
        self.assertFalse(plain._tab_bar.get_visible())
        self.app.open_web_app(self.me, self.base + "/one")  # Not twice
        self.assertEqual(len(self.me.windows), 2)
        self.me.save_session()
        self.assertEqual(len(self.me.last_session()[0]), 1)  # It is not one of the windows.
        plain.open_tab(self.base + "/two")
        self.wait(lambda: self.tabs.current.title == "Two", "tab in the normal window")
        plain.close()
        self.window.present()
        self.tabs.show(self.first)
        self.act("install-app")
        self.button(self.dialog(InstallApp), "Remove the app").emit("clicked")
        self.assertIsNone(web_app.find(self.base + "/one"))

    def test_guest_leaves_nothing_behind(self):
        guest = self.app.open_guest()
        self.assertIn("Guest window", self.texts(guest))
        self.open("/login-cookie", tab=guest.tabs.current)
        self.assertFalse(guest.lookup_action("show-passwords").get_enabled())
        self.assertEqual(guest.bookmarks.all(), [])
        guest.close()
        spin(0.5)
        self.assertEqual([f for f in PROFILE.rglob("*") if "guest" in f.name.lower()], [])
        self.window.present()
        self.open("/one")
        self.assertNotIn("session=me", dict(cookies)["/one"])

    def test_kiosk_stays_full(self):
        kiosk = self.app.open_window(self.me, empty=True)
        self.addCleanup(kiosk.close)
        self.loaded(kiosk.open_tab(self.base + "/one"), "One")
        kiosk.start_kiosk()
        spin(0.3)
        self.assertFalse(kiosk.toolbar.get_visible() or kiosk._tab_bar.get_visible())
        kiosk.activate_action("win.fullscreen")
        self.assertFalse(kiosk.toolbar.get_visible())

    def test_pages_to_start_with(self):
        self.addCleanup(self.me.settings.__setitem__, "startup_pages", [])
        self.me.settings["startup_pages"] = [self.base + "/one", self.base + "/two"]
        self.reopen()
        first, second = self.app.front.tabs.all()
        self.loaded(first, "One")
        self.assertEqual(second.state, SUSPENDED)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_closed_things_are_listed(self):
        from pipit.ui.side_history import Panel
        self.me.closed_windows.clear()  # Those of other tests
        for path, title in (("/one", "One"), ("/two", "Two")):
            tab = self.window.open_tab()
            self.open(path, title, tab)
            self.tabs.close(tab)
        self.act("show-history")
        panel = self.window.side.panel
        self.assertIsInstance(panel, Panel)
        self.assertEqual(self.texts(panel._closed)[:3], ["Closed lately", "Two", "One"])
        rows = [part for part in self.parts(panel._closed) if isinstance(part, Gtk.Button)]
        rows[1].emit("clicked")
        self.wait(lambda: self.tabs.current.title == "One", "the older one")
        self.assertEqual(self.texts(panel._closed)[:2], ["Closed lately", "Two"])
        self.window.side.close()
        spin(0.5)  # The strip makes room for the tab.
        self.press(self.button(self.window._tab_bar, next(
            part.get_tooltip_text() for part in self.parts(self.window._tab_bar)
            if (part.get_tooltip_text() or "").startswith("New tab"))), "3")
        self.choose("Two")
        self.wait(lambda: self.tabs.current.title == "Two", "the other one, from the menu")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_tab_to_another_window(self):
        self.open("/one")
        moving = self.open("/two", tab=self.window.open_tab())
        group = self.tabs.group([moving])
        group.name = "My_group"
        other = self.app.open_window(self.me)
        other.own_name = "Papers"
        self.open("/long", tab=other.tabs.current)
        self.window.present()
        self.refocus()
        from pipit.ui.tab_menus import tab_menu
        strip = self.window._tab_bar.strip
        tab_menu(strip, strip._labels[moving])
        spin(0.4)
        self.choose("Move to")
        self.assertIn("A new window", self.texts(self.window))
        self.choose("Papers")
        self.wait(lambda: moving in other.tabs.all(), "the tab in the other window")
        self.assertEqual(moving.group.name, "My_group")
        self.assertEqual([tab.title for tab in self.tabs.all()], ["One"])
        # The last tab may go, too, and its window with it.
        self.window.move_out(self.first, into=other)
        self.wait(lambda: self.window not in self.me.windows, "the empty window to close")
        self.assertEqual({tab.title for tab in other.tabs.all()}, {"Long", "Two", "One"})

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_link_in_another_profile(self):
        work = self.app.profiles.add("My_work", 2)
        self.addCleanup(self.app.remove_profile, work["id"], lambda error: None)
        self.open("/click?/two", "Click")
        self.click(3)
        spin(0.4)
        self.choose("Open Link as My_work")
        profile = self.app.profile(work["id"])
        self.wait(lambda: profile.windows and profile.front.tabs.current.title == "Two",
                  "the page in the other profile")
        self.assertIsNot(profile.front.engine, self.window.engine)
        profile.front.close()
        self.wait(lambda: not profile.windows, "its window to close")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_keys_for_focus_and_profiles(self):
        tab = self.open("/one")
        self.window.focus_page()
        self.xdo("key", "F6")
        self.assertTrue(self.window.get_focus().is_ancestor(self.window.toolbar.entry))
        self.xdo("key", "F6")
        self.assertIs(self.window.get_focus(), tab.view)
        self.xdo("key", "ctrl+shift+m")
        self.assertTrue(self.window.toolbar.profile.get_popover().get_mapped())
        self.xdo("key", "Escape")

    def test_hint_after_an_update(self):
        from pipit import __version__, updates
        from pipit.ui.help import Help
        self.assertFalse(updates.is_other(__version__.rpartition(".")[0] + ".99"))
        self.assertTrue(updates.is_other("1.6.2"))
        self.assertTrue(updates.is_other(""))
        path = self.app.updates._path
        self.addCleanup(path.write_text, path.read_text())
        for memory, fresh in (({}, False), ({"day": "2026-12-01"}, True),
                              ({"day": "2026-12-01", "used": "1.6.2"}, True),
                              ({"day": "2026-12-01", "used": __version__}, False)):
            storage.save(path, memory)
            self.assertIs(updates.Updates(self.app.settings, lambda: None).fresh, fresh, memory)
            self.assertEqual(storage.load(path, {}), {**memory, "used": __version__})
        self.assertFalse(self.window._update_bar.get_visible())  # Nothing was here before.
        self.app.updates.fresh = True
        self.addCleanup(self.app.updates.welcomed)
        window = self.app.open_window(self.me)
        self.assertIn(f"Pipit is now version {__version__}.", self.texts(window._update_bar))
        self.button(window._update_bar, "See what it can do").emit("clicked")
        self.wait(lambda: self.dialog(Help), "the list")
        self.assertFalse(window._update_bar.get_visible())
        self.assertFalse(self.app.updates.fresh)
        window.close()

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_email_links(self):
        opened, programs, asked, copied = [], [], [], []
        window, link = self.window, "mailto:asha%0A@example.org?subject=Hi"
        for name, stand_in in (("open_tab", lambda uri, *_a, **_k: opened.append(uri)),
                               ("ask", lambda *a: asked.append(a)),
                               ("copy", lambda text, _said: copied.append(text))):
            setattr(window, name, stand_in)
            self.addCleanup(delattr, window, name)
        self.addCleanup(setattr, launch, "open_uri", launch.open_uri)
        launch.open_uri = lambda uri: programs.append(uri) or ""
        self.open(self.base + "/click?" + link, "Click")
        self.click()
        self.wait(lambda: asked, "the question")
        self.assertEqual((asked[0][0], opened, programs), ("Open another application?", [], []))
        asked[0][3]()
        self.assertEqual((opened, programs), ([], [link]))
        self.set("mail_site", "Gmail")
        self.addCleanup(self.set, "mail_site", "")
        self.click()
        self.wait(lambda: opened, "the page")
        self.assertEqual(opened, [self.me.settings.mail_page(link)])
        self.click(3)
        spin(0.4)
        self.choose("Copy Email Address")
        self.wait(lambda: copied, "the address")
        self.assertEqual(copied, ["asha@example.org"])  # Without the line break hidden in it
        self.assertEqual((len(asked), len(programs)), (1, 1))

    def test_what_no_site_may_ask(self):
        self.set("never_ask", ["location"])
        self.addCleanup(self.set, "never_ask", [])
        self.addCleanup(self.window._refused.clear)
        self.addCleanup(self.me.settings.choose_for_site, self.base[7:], location=None)
        tab = self.open("/where", "Denied")
        self.assertEqual(self.message(), "")
        for allowed, state in ((None, "denied"), (True, "granted")):  # An exception
            self.me.settings.choose_for_site(self.base[7:], location=allowed)
            self.script("navigator.permissions.query({name: 'geolocation'})"
                        ".then(found => document.title = found.state); ''")
            self.wait(lambda: tab.title == state, state)

    def test_files_that_open_by_themselves(self):
        opened = []
        self.addCleanup(setattr, launch, "open_folder", launch.open_folder)
        launch.open_folder = lambda path: opened.append(os.path.basename(path)) or ""
        self.window.download(self.base + "/file")
        self.wait(lambda: (self.downloads / "note.txt").exists()
                  and not self.window.active_downloads(), "the first file")
        self.assertEqual(opened, [])
        self.act("show-downloads")
        panel = self.window.side.panel
        entry = self.window.finished_downloads()[0]
        panel._menu(entry, panel._rows.get_first_child(), True)
        spin(0.4)
        self.choose("Always open .txt files")
        self.wait(lambda: self.me.settings["open_kinds"] == ["txt"], "the choice")
        self.addCleanup(self.set, "open_kinds", [])
        self.window.download(self.base + "/file")
        self.wait(lambda: opened == ["note (1).txt"], "the second file to open")
        self.window.side.close()

    def test_sites_where_nothing_is_saved(self):
        from pipit.ui.site_list import SiteList
        self.me.settings.never_save_password("bank.example")
        window = Gtk.Window(child=SiteList(self.window))
        window.present()
        self.wait(lambda: "Passwords are never saved" in self.texts(window), "the site")
        self.assertFalse(self.me.settings.offers_password("bank.example"))
        self.button(window, "Back to the usual").emit("clicked")
        self.assertTrue(self.me.settings.offers_password("bank.example"))
        self.assertNotIn("bank.example", self.texts(window))
        window.close()

    def test_rail_at_the_right(self):
        self.addCleanup(self.set, "side_right", False)
        self.set("side_right", True)
        self.window.side.open("tabs")
        spin(0.3)

        def left(widget):
            return widget.compute_bounds(self.window)[1].get_x()

        side = self.window.side
        self.assertLess(left(self.window.page_bars), left(side._area))
        self.assertLess(left(side._area), left(side.rail))
        self.set("side_right", False)
        spin(0.3)
        self.assertLess(left(side.rail), left(side._area))
        self.assertLess(left(side._area), left(self.window.page_bars))

    def test_files_and_links_dropped_on_the_tabs(self):
        self.open("/one")
        page = self.downloads / "page.html"
        page.write_text("<title>From a file</title>")
        strip = self.window._tab_bar.strip
        files = Gdk.FileList.new_from_list([Gio.File.new_for_path(str(page)),
                                            Gio.File.new_for_uri(self.base + "/two")])
        self.assertTrue(strip._on_drop(None, files, 0, 0))
        self.wait(lambda: [tab.title for tab in self.tabs.all()] == ["From a file", "Two", "One"],
                  "both tabs, before the first")
        self.assertFalse(strip._on_drop(None, "just some words", 0, 0))

    def test_preview_tells_the_memory(self):
        from pipit.ui.tab_preview import HEIGHT, WIDTH
        self.open("/long")
        self.open("/one", tab=self.window.open_tab())
        strip = self.window._tab_bar.strip
        strip._preview.over(strip._labels[self.first])
        self.wait(lambda: strip._preview._popover, "preview")
        popover = strip._preview._popover
        self.wait(lambda: any(text.startswith("Uses ") for text in self.texts(popover)), "memory")
        self.assertLess(popover.get_width(), WIDTH + 60)  # The page's picture is much larger.
        self.assertLess(popover.get_height(), HEIGHT + 130)
        strip._preview.over(None)

    # Finding things

    def test_address_bar_looks_in_one_place(self):
        one = self.open("/one")
        self.window.open_tab()
        entry = self.window.toolbar.entry
        entry.set_text("@tabs one")
        spin(0.2)
        entry.go()
        self.assertIs(self.tabs.current, one)
        entry.set_text("@bookmarks nothing like this")
        spin(0.2)
        entry.go()
        self.assertEqual(self.first.uri, self.base + "/one")  # Not searched for on the internet
        entry.show_address(self.first.uri, force=True)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_arrow_keys_in_the_address_bar(self):
        self.open("/one")
        self.open("/two")
        entry = self.window.toolbar.entry
        self.xdo("key", "ctrl+l")
        self.xdo("type", "one")
        offered = entry.suggestions
        self.wait(offered.get_visible, "suggestions")
        # The first row says what the Enter key does, before any arrow key.
        self.assertEqual(offered._list.get_selected_row().item.kind, "search")
        self.assertIsNone(offered.picked)
        self.xdo("key", "Down")
        self.assertEqual(offered.picked.title, "One")
        self.xdo("key", "Up")
        self.assertIsNone(offered.picked)
        self.assertEqual(entry.get_text(), "one")
        self.xdo("key", "Escape")
        self.assertFalse(offered.get_visible())
        self.xdo("key", "Escape")
        self.assertEqual(entry.get_text(), self.base + "/two")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_suggestions_of_the_search_engine(self):
        from pipit.web.online_suggestions import SOURCES
        self.addCleanup(SOURCES.update, {"DuckDuckGo": SOURCES["DuckDuckGo"]})
        SOURCES["DuckDuckGo"] = self.base + "/suggest?q="
        FILES["/suggest"] = "text/plain", b'["weat", ["weather today", 5, "weather map"]]'

        def asked():
            return [path for path in requests if path.startswith("/suggest")]

        def type_in(text):
            self.xdo("key", "ctrl+l")
            self.xdo("type", text)
            spin(0.5)

        offered = self.window.toolbar.entry.suggestions
        type_in("weat")
        self.assertFalse(asked(), "Nothing may be sent before the user turns it on")
        self.addCleanup(self.set, "online_suggestions", False)
        self.set("online_suggestions", True)
        type_in("weat")
        self.wait(lambda: "weather map" in self.texts(offered), "suggestions")
        self.assertIn("/suggest?q=weat", asked())
        self.assertEqual({cookie for path, cookie in cookies if path == "/suggest"}, {""})
        type_in("127.0.0.1/secret")
        self.assertFalse([path for path in asked() if "secret" in path])  # An address
        requests.clear()
        private = self.app.open_window(self.me, private=True)
        spin(0.3)
        private.toolbar.entry.grab_focus()
        private.toolbar.entry.set_text("weather")
        spin(0.6)
        self.assertTrue(private.toolbar.entry.suggestions.get_visible())
        self.assertEqual(asked(), [])
        private.close()

    def test_every_action_exists(self):
        from pipit.core.suggest import ACTIONS
        from pipit.ui import help as features, menu
        named = {*SHORTCUTS, *PAGE_FIRST, *NUMBERS, *menu.KNOWN, *(a for _t, a, _w in ACTIONS)}
        named |= {action for _part, rows in features.FEATURES for _n, _d, action in rows}
        self.assertEqual({n for n in named - {""} if not self.window.lookup_action(n)}, set())

    def test_menu_and_site_panel_open_and_are_dropped(self):
        self.open("/one")
        for button in (self.window.toolbar._menu, self.window.toolbar._site):
            button.popup()
            spin(0.3)
            self.assertTrue(button.get_popover().get_mapped())
            button.popdown()
            self.wait(lambda b=button: not b.get_popover().get_child(), "panel to be dropped")

    def test_settings_can_be_searched(self):
        self.window.show_settings("Memory")
        from pipit.ui.preferences import Preferences
        window = self.dialog(Preferences)
        spin(0.2)
        window.search.set_text("memory goal")
        spin(0.4)
        shown = [name for name, (section, _rows) in window._sections.items()
                 if section.get_visible()]
        self.assertEqual(shown, ["Memory"])
        window.search.set_text("zzz")
        self.wait(window._nothing.get_visible, "nothing found")
        window.close()

    def test_window_name(self):
        self.open("/one")
        self.window.own_name = "Trip"
        self.addCleanup(setattr, self.window, "own_name", "")
        self.window.refresh()
        self.assertEqual(self.window.get_title(), "Trip - Pipit")

    # Pages

    def test_reading_bar(self):
        settings = self.me.settings
        for key in ("reading_size", "reading_ground"):
            self.addCleanup(settings.__setitem__, key, settings[key])
        tab = self.open("/article", "Story")
        self.act("reading")
        self.wait(lambda: tab.reading and self.window._reading_bar, "reading view")
        size = settings["reading_size"]
        self.button(self.window._reading_bar, "Larger text").emit("clicked")
        self.button(self.window._reading_bar, "Paper").set_active(True)
        self.assertEqual((settings["reading_size"], settings["reading_ground"]),
                         (size + 1, "sepia"))
        look = ("getComputedStyle(document.querySelector('p')).fontSize + ' ' + "
                "getComputedStyle(document.body).backgroundColor")
        self.wait(lambda: self.script(look).startswith(f"{size + 1}px"), "larger text")
        self.assertNotIn("rgb(255, 255, 255)", self.script(look))
        self.act("reading")
        self.wait(lambda: not tab.reading, "normal page")
        self.assertIsNone(self.window._reading_bar)

    def test_reading_aloud(self):
        said, calls = [], []

        class Voice:
            def __init__(self, _name):
                pass

            def speak(self, text, callback, event_types):
                said.append(text)
                GLib.timeout_add(20, lambda: callback(event_types[0]) and False)

            def __getattr__(self, name):
                return lambda *_: calls.append(name)

        voices = types.SimpleNamespace(SSIPClient=Voice, CallbackType=types.SimpleNamespace(END=1))
        old = sys.modules.get("speechd")
        sys.modules["speechd"] = voices
        self.addCleanup(lambda: sys.modules.__setitem__("speechd", old) if old
                        else sys.modules.pop("speechd"))
        self.open("/long")
        self.act("read-aloud")
        self.wait(lambda: len(said) > 2, "voice")
        self.assertEqual(said[:2], [f"Paragraph number {n} has a few words of its own."
                                    for n in range(2)])
        bar = self.window.reading_aloud
        bar.toggle()
        count = len(said)
        spin(0.2)
        self.assertEqual(len(said), count)  # A pause
        self.assertEqual(self.script("document.querySelectorAll('[data-pipit-read]').length"), "1")
        bar.go(59)
        self.wait(lambda: not self.window.reading_aloud, "the end")
        self.assertEqual(self.script("document.querySelectorAll('[data-pipit-read]').length"), "0")
        self.assertEqual(calls[-1], "close")

    def test_video_in_a_small_window(self):
        tab = self.open("/film")
        self.act("mini-player")
        self.wait(lambda: tab.mini, "small window")
        spin(0.5)
        self.assertIs(tab.view.get_root(), tab.mini)
        self.assertFalse(tab.can_suspend())
        self.assertEqual(self.script(
            "const r=document.querySelector('video').getBoundingClientRect();"
            "[r.x, r.y, r.width === innerWidth, r.height === innerHeight].join()"),
            "0,0,true,true")
        tab.mini.close()
        self.wait(lambda: not tab.mini, "return")
        self.assertIs(tab.view.get_root(), self.window)
        self.wait(lambda: self.script("document.querySelectorAll('[data-pipit-mini]').length")
                  == "0", "page as before")
        self.act("mini-player")
        self.wait(lambda: tab.mini, "small window")
        tab.load(self.base + "/one")  # Another page ends it.
        self.loaded(tab, "One")
        self.assertIsNone(tab.mini)
        self.act("mini-player")
        spin(0.3)
        self.assertIsNone(tab.mini)  # There is no video here.

    def test_sound_from_another_tab(self):
        tab = self.open("/tone")
        self.wait(lambda: tab.playing, "sound", 8)
        button = self.window.toolbar.sound
        self.assertFalse(button.get_visible())
        self.assertFalse(tab.can_suspend())
        self.window.open_tab()
        self.assertTrue(button.get_visible())
        button.popup()
        spin(0.2)
        self.button(button._rows, "Pause or go on").emit("clicked")
        self.wait(lambda: not tab.playing, "silence")
        button.popdown()
        self.wait(lambda: not button.get_visible(), "button to go")
        self.assertTrue(tab.can_suspend())

    def test_share(self):
        from pipit.ui.share import Share
        self.open("/long")
        self.script("getSelection().selectAllChildren(document.getElementById('p7')); ''")
        self.act("share")
        self.wait(lambda: self.dialog(Share), "window")
        window = self.dialog(Share)
        self.assertTrue(window._code.get_visible())
        check = next(p for p in self.parts(window) if isinstance(p, Gtk.CheckButton))
        check.set_active(True)
        self.button(window, "Copy the address").emit("clicked")
        copied = []
        self.window.get_clipboard().read_text_async(
            None, lambda c, r: copied.append(c.read_text_finish(r)))
        self.wait(lambda: copied, "clipboard")
        self.assertEqual(copied, [self.base + "/long#:~:text=Paragraph%20number%207%20has%20a"
                                  "%20few%20words%20of%20its%20own."])

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_wheel_changes_the_size(self):
        self.open("/long")
        other = self.window.open_tab(self.base + "/calm")
        self.wait(lambda: other.title == "Calm" and not other.loading, "second page")
        self.addCleanup(self.me.settings.choose_for_site, "127.0.0.1", zoom=None)
        self.tabs.split(self.first, other)
        spin(0.4)
        self.click(4, control=True)  # Over the page at the left
        self.wait(lambda: self.me.settings.site("127.0.0.1").get("zoom") == 110, "size kept")
        self.assertAlmostEqual(self.first.view.get_zoom_level(), 1.1)
        self.assertEqual(other.view.get_zoom_level(), 1)
        self.click(5)
        self.assertAlmostEqual(self.first.zoom, 1.1)  # Without Ctrl it scrolls.

    def test_translation_is_offered(self):
        from pipit.ui.translate_button import TranslateButton
        self.addCleanup(self.set, "languages_read", [])
        self.addCleanup(self.set, "languages", [])
        self.set("languages", ["en"])
        button = next(p for p in self.parts(self.window) if isinstance(p, TranslateButton))
        self.open("/one")
        self.assertFalse(button.get_visible())
        self.open("/deutsch")
        self.wait(button.get_visible, "offer")
        button.popup()
        self.wait(lambda: "This page is in German" in self.texts(button), "its panel")
        self.button(button, "I read German").emit("clicked")
        self.assertFalse(button.get_visible())
        self.assertEqual(self.me.settings["languages_read"], ["de"])
        self.set("languages_read", [])
        self.window.refresh()
        opened = []
        self.window.open_tab = lambda uri, after=None: opened.append(uri)
        self.addCleanup(delattr, self.window, "open_tab")
        button.popup()
        spin(0.3)
        self.button(button, "Translate").emit("clicked")
        self.assertIn("translate.google.com", opened[0])
        self.assertIn("deutsch", opened[0])

    def test_pdf_files_can_be_saved_instead(self):
        file = self.downloads / "paper.pdf"
        self.first.load(self.base + "/paper.pdf")
        self.wait(lambda: not self.first.loading and "/paper.pdf" in self.first.uri, "viewer")
        self.assertFalse(file.exists())
        self.addCleanup(self.set, "open_pdf", True)
        self.set("open_pdf", False)
        self.open("/one")
        self.first.load(self.base + "/paper.pdf")
        self.wait(file.exists, "file")
        self.assertEqual(self.first.title, "One")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_drawing_in_a_pdf(self):
        self.addCleanup((self.downloads / "paper.pdf").unlink, missing_ok=True)
        tab = self.first
        tab.load(self.base + "/paper.pdf")
        self.wait(lambda: not tab.loading and tab.is_pdf, "viewer")
        spin(2.5)
        self.assertFalse(self.window.toolbar._reader.get_visible())
        self.click()
        spin(0.5)
        self.assertFalse(tab.edited)
        found, area = tab.view.compute_bounds(self.window)
        right, top = area.get_x() + area.get_width(), area.get_y()

        def press(from_right):  # The buttons of the viewer are at its right end.
            self.xdo("mousemove", str(int(right - from_right)), str(int(top + 16)), "click", "1")
        press(144)
        self.xdo("mousemove", "500", "400", "mousedown", "1")
        for x, y in ((540, 430), (580, 390), (620, 420)):
            self.xdo("mousemove", str(x), str(y))
        self.xdo("mouseup", "1")
        self.wait(lambda: tab.edited, "the drawing to be noticed")
        self.assertFalse(tab.can_suspend())
        press(50)
        self.wait(lambda: (self.downloads / "paper.pdf").exists(), "the file, with its own name")
        self.wait(lambda: b"/Ink" in (self.downloads / "paper.pdf").read_bytes(), "the drawing")

    def test_picture_from_a_video(self):
        self.open("/film")
        self.wait(lambda: self.script("document.querySelector('video').videoWidth") == "32",
                  "film")
        self.window.tools.video_picture()
        self.wait(lambda: list(self.downloads.glob("Video Film*.png")), "picture")
        picture = GdkPixbuf.Pixbuf.new_from_file(
            str(next(self.downloads.glob("Video Film*.png"))))
        self.assertEqual(picture.get_width(), 32)  # The film's own size

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_outline_and_swiping_can_be_turned_on(self):
        self.open("/one")
        outline = "getComputedStyle(document.activeElement).outlineWidth"
        self.window.focus_page()
        self.xdo("key", "Tab")
        for name in ("focus_outline", "swipe_back"):
            self.addCleanup(self.set, name, False)
            self.set(name, True)
        self.wait(lambda: self.script(outline) == "3px", "outline")
        settings = self.first.view.get_settings()
        self.assertTrue(settings.get_enable_back_forward_navigation_gestures())
        self.set("swipe_back", False)
        self.assertFalse(settings.get_enable_back_forward_navigation_gestures())

    def test_without_a_connection(self):
        from pipit.ui import offline_page
        from pipit.ui.game import Hop
        online = [False]
        real, offline_page.is_online = offline_page.is_online, lambda: online[0]
        self.addCleanup(setattr, offline_page, "is_online", real)
        self.first.load("http://not-there.invalid/page")
        self.wait(lambda: isinstance(self.first.widget.get_first_child(),
                                     offline_page.OfflinePage), "message")
        page = self.first.widget.get_first_child()
        self.assertEqual(self.first.uri, "http://not-there.invalid/page")
        self.button(page, "Play while you wait").emit("clicked")
        game = page.get_last_child()
        self.assertIsInstance(game, Hop)
        self.first.uri = self.base + "/two"  # As if that site could be reached now
        online[0] = True
        Gio.NetworkMonitor.get_default().emit("network-changed", True)
        self.wait(lambda: self.first.title == "Two" and not self.first.loading, "the page")

    def test_the_bird_hops(self):
        from pipit.ui.game import GROUND, WIDTH, Hop
        game = Hop()
        game.add_tick_callback = lambda run: 1  # Time passes only when the test says so.
        game.remove_tick_callback = lambda _timer: None
        game.hop()
        hopped = 0
        for _ in range(60 * 60):
            near = [s for s in game.stones if 60 < s[0] < 130]
            if near and game.height == 0:
                game.hop()
                hopped += 1
            game.move(1 / 60)
            self.assertLess(game.height, GROUND - 30)  # It stays in the picture.
            self.assertTrue(game._timer, "One minute can be played without a mistake")
        self.assertGreater(game.score, 20)
        self.assertGreaterEqual(hopped, game.score)
        game.stones = [[WIDTH / 8, 30, 40]]
        game.height = game._rise = 0
        game.move(1 / 60)
        self.assertFalse(game._timer)
        self.assertEqual(Hop.best, game.score)

    def test_save_as_pdf(self):
        self.open("/long")
        file = self.downloads / "Long.pdf"
        self.act("save-pdf")
        self.wait(lambda: file.exists() and file.stat().st_size > 1000, "file")
        spin(0.3)
        self.assertEqual(file.read_bytes()[:5], b"%PDF-")

    def test_read_later_keeps_a_copy(self):
        tab = self.open("/article", "Story")
        self.act("read-later")
        self.wait(lambda: self.window.reading_list.all()[0]["copy"], "copy")
        item = self.window.reading_list.all()[0]
        file = self.me.later_file(item["copy"])
        self.addCleanup(lambda: [self.window.drop_later(i)
                                 for i in self.window.reading_list.all()])
        self.assertIn(b"This sentence is about as long", file.read_bytes())
        tab.load(file.as_uri())
        self.wait(lambda: "This is the copy from" in self.message(), "note about the copy")
        self.assertIn("This sentence", self.script("document.body.innerText"))
        requests.clear()
        self.press_notice("Open the page itself")
        self.loaded(tab, "Story")
        self.assertIn("/article", requests)
        self.window.drop_later(item)
        self.assertFalse(file.exists())

    def test_backup_there_and_back(self):
        if not shutil.which("gpg"):
            self.skipTest("needs GnuPG")
        from pipit.ui import backup
        marks, settings = self.me.bookmarks, self.me.settings
        self.addCleanup(lambda: [marks.remove(i["url"]) for i in marks.all()])
        self.addCleanup(settings.__setitem__, "font_size", settings["font_size"])
        self.addCleanup(setattr, backup.Gtk, "FileDialog", Gtk.FileDialog)
        Chosen.path = PROFILE / "Pipit backup.gpg"
        backup.Gtk.FileDialog = Chosen
        marks.add("https://kept.example/", "Kept")
        settings["font_size"] = 21

        def window(kind, *passwords):
            self.window.show_backup(kind == "back")
            opened = self.dialog(backup.Backup)
            for entry, text in zip((opened.password, opened.again), passwords):
                entry.set_text(text)
            opened._go.emit("clicked")
            return opened

        first = window("save", "short", "short")
        self.assertIn("at least 8", first.note.get_text())
        first.close()
        good, Chosen.path = Chosen.path, PROFILE / "no such folder" / "Pipit backup.gpg"
        lost = window("save", "a good password", "a good password")
        self.wait(lambda: "No such file" in lost.note.get_text(), "the reason", 15)
        self.assertTrue(lost._go.get_sensitive())  # To try another place
        lost.close()
        Chosen.path = good
        window("save", "a good password", "a good password")
        self.wait(lambda: Chosen.path.exists() and not self.dialog(backup.Backup), "file", 15)
        self.assertNotIn(b"kept.example", Chosen.path.read_bytes())
        self.assertEqual(Chosen.path.stat().st_mode & 0o777, 0o600)
        marks.remove("https://kept.example/")
        settings["font_size"] = 16
        wrong = window("back", "another password")
        self.wait(lambda: wrong._go.get_sensitive(), "refusal", 15)
        self.assertEqual(marks.all(), [])
        wrong.close()
        window("back", "a good password")
        self.wait(lambda: not self.dialog(backup.Backup), "everything to return", 15)
        self.assertEqual([m["title"] for m in marks.all()], ["Kept"])
        self.assertEqual(settings["font_size"], 21)

    def test_own_picture_on_the_start_page(self):
        picture = PROFILE / "big.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 3000, 1500).savev(
            str(picture), "png", [], [])
        page = self.first.widget.get_first_child()
        self.addCleanup(self.me.picture_file.unlink, True)
        self.addCleanup(self.me.settings.__setitem__, "start_picture", False)
        page.use_picture(str(picture))
        self.wait(self.me.picture_file.exists, "picture")
        kept = GdkPixbuf.Pixbuf.new_from_file(str(self.me.picture_file))
        self.assertLessEqual((kept.get_width(), kept.get_height()), (1920, 1200))
        self.assertTrue(page.has_css_class("own-picture"))

    # Pages that try to get more than they should

    def test_a_password_goes_only_where_it_was_chosen(self):
        logins, first = self.window.logins, self.open("/signin")
        page = first, first.login_origin
        self.tabs.open()
        second = self.open("/signin", tab=self.tabs.current)
        for run in (lambda: logins.create(page), lambda: logins.fill(None, page),
                    lambda: logins.fill_details(None, page), lambda: logins.create((second, ""))):
            run()
        spin(0.4)
        self.assertEqual(self.script("[...document.querySelectorAll('input')]"
                                     ".map(i => i.value).join('')"), "")

    def test_helpers_ignore_files_in_the_current_folder(self):
        from pipit.web import helper
        folder = PROFILE / "planted"
        folder.mkdir()
        (folder / "platform.py").write_text(f"open({str(folder / 'ran')!r}, 'w')")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)
        helper.run("platform").wait()
        self.assertFalse((folder / "ran").exists())

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_password_messages_reach_the_tab_in_front(self):
        for how in ("<a href=/signin target=_blank>go</a>",
                    "<a href=/signin target=_blank rel=opener>go</a>",
                    "<a onclick=\"window.open('/signin')\">go</a>"):
            PAGES["/lead"] = ("<title>Lead</title><style>a{position:fixed;inset:0;display:block}"
                              "</style>" + how)
            opener = self.open("/lead")
            self.click()
            self.wait(lambda: self.tabs.current.title == "Signin", "the new tab")
            tab = self.tabs.current
            spin(0.3)
            self.window.focus_page()
            self.script("document.querySelector('[type=password]').focus(); ''")
            self.wait(lambda: tab.password_notice and tab.login_field, how)
            self.assertFalse(opener.password_notice or opener.login_field)
            self.tabs.close(tab)
            self.tabs.show(opener)

    def test_backup_must_be_locked_and_brings_nothing_unsafe(self):
        if not shutil.which("gpg"):
            self.skipTest("needs GnuPG")
        from pipit.core import backup as core
        from pipit.ui import backup
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        plain = subprocess.run(["gpg", "--homedir", home, "--batch", "--store"], input=b"{}",
                               capture_output=True, check=True).stdout
        with self.assertRaises(core.WrongPassword):
            core.unlock(plain, "anything")
        settings, scripts = self.me.settings, self.me.scripts
        self.addCleanup(lambda: [scripts.remove(0) for _ in scripts.all()])
        self.addCleanup(settings.__setitem__, "font_size", settings["font_size"])
        self.window.show_backup(True)
        self.dialog(backup.Backup).restore({
            "settings": {"warn_dangerous": False, "blocklist_url": "https://evil.example/",
                         "font_size": 19},
            "scripts": [{"kind": "script", "name": "Bad", "code": "alert(1)", "on": True,
                         "sites": ["*"]}]})
        self.assertEqual((settings["warn_dangerous"], settings["blocklist_url"],
                          settings["font_size"]), (True, "", 19))
        self.assertEqual([item["on"] for item in scripts.all()], [False])

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_fast_clicks_do_not_answer_a_question(self):
        from pipit.ui import notice
        self.addCleanup(self.window._refused.clear)
        tab = self.open("/where", "Asking")
        self.wait(self.message, "question")
        bar = self.window.notice
        yes = bar.buttons.get_last_child()
        found, area = yes.compute_bounds(self.window)
        x, y = area.get_x() + area.get_width() / 2, area.get_y() + area.get_height() / 2
        for _ in range(12):  # Longer than the wait
            self.xdo("mousemove", str(int(x)), str(int(y)), "click", "1")
            spin(0.12)
        self.assertEqual((tab.title, tab.allowed), ("Asking", {}))
        spin(notice.WAIT / 1000 + 0.2)
        self.assertFalse(bar.buttons.has_css_class("not-yet"))
        self.xdo("click", "1")
        self.wait(lambda: tab.allowed, "the real answer")
        tab._site_changed("elsewhere.example")
        self.assertEqual(tab.allowed, {})

    def test_links_and_forms_go_out_encrypted(self):
        tab = self.first
        kinds = WebKit.NavigationType

        def goes(uri, kind=kinds.LINK_CLICKED, method="GET", redirect=False):
            action = types.SimpleNamespace(
                get_navigation_type=lambda: kind, is_redirect=lambda: redirect,
                get_request=lambda: types.SimpleNamespace(get_http_method=lambda: method))
            return tab._goes_out_plainly(action, uri)
        self.assertTrue(goes("http://shop.example/?q=secret", kinds.FORM_SUBMITTED))
        self.assertTrue(goes("http://shop.example/"))
        self.assertFalse(goes("https://shop.example/"))
        self.assertFalse(goes("http://shop.example/", redirect=True))
        self.assertFalse(goes("http://192.168.1.1/"))

    def test_only_one_file_without_a_click(self):
        PAGES["/flood"] = ("<title>Flood</title><script>for (let i = 0; i < 3; i++) setTimeout("
                           "() => {const f = document.createElement('iframe'); f.src = "
                           "'/file?' + i; document.body.append(f)}, 200 + i * 300)</script>")

        before = len(list(self.downloads.glob("note*")))

        def saved():
            return len(list(self.downloads.glob("note*"))) - before
        self.open("/flood")
        self.wait(lambda: "several files" in self.message(), "question")
        spin(0.6)
        self.assertEqual(saved(), 1)
        self.press_notice("Allow")
        self.wait(lambda: saved() == 3, "the others")

    def test_codes_are_not_passwords(self):
        PAGES["/codes"] = (
            "<title>Codes</title><input type=password name=cvv><input type=password "
            "autocomplete=one-time-code><input type=password name=loginOtp>")
        PAGES["/hotpink"] = "<title>Hotpink</title><input type=password name=hotpink>"
        tab = self.open("/codes")
        self.window.focus_page()
        for number in range(3):
            self.script(f"document.querySelectorAll('input')[{number}].focus(); ''")
            spin(0.3)
            self.assertFalse(tab.login_field, number)
        self.open("/hotpink")
        self.script("document.querySelector('input').focus(); ''")
        self.wait(lambda: tab.login_field, "a real password field")

    # What pages ask for, and what is wrong with them

    def test_blocked_windows_can_be_allowed(self):
        PAGES["/later"] = ("<title>Later</title><script>setTimeout(()=>window.open('/two'),300)"
                           "</script>")
        self.addCleanup(self.me.settings.choose_for_site, "127.0.0.1", popups=None)
        self.open("/later")
        self.wait(lambda: "tried to open another window" in self.message(), "notice")
        self.press_notice("Always allow on this site")
        self.wait(lambda: len(self.tabs.all()) == 2, "window as a tab")
        self.wait(lambda: self.tabs.current.title == "Two", "its page")

    def test_what_cannot_work_is_said(self):
        limits._SITES["127.0.0.1"] = limits.CALLS
        self.addCleanup(limits._SITES.pop, "127.0.0.1")
        self.addCleanup(self.app.limits_known.clear)
        self.open("/one")
        self.assertIn("Video calls do not work", self.message())
        self.press_notice("I know")
        self.assertEqual(self.message(), "")
        self.open("/two")
        self.assertEqual(self.message(), "")

    def test_notifications(self):
        self.me.settings.choose_for_site(self.base[7:], notifications=True)
        self.addCleanup(self.me.settings.choose_for_site, self.base[7:], notifications=None)
        tab = self.open("/note")
        self.script("ask(); ''")  # As after a click: WebKit refuses otherwise.
        self.wait(lambda: self.app._notes, "notification")
        self.window.open_tab()
        self.assertFalse(tab.can_suspend())  # Asleep it could show no others.
        self.app._show_note(None, GLib.Variant("s", next(iter(self.app._notes))))
        self.assertIs(self.tabs.current, tab)
        self.wait(lambda: tab.title == "Clicked", "page to be told")
        self.assertEqual(self.app._notes, {})

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_page_that_hangs(self):
        self.open("/calm")
        self.click()
        spin(4.5)
        self.assertEqual(self.message(), "")
        tab = self.open("/busy")
        self.click()
        self.wait(lambda: "does not answer" in self.message(), "notice", 9)
        self.press_notice("Wait")
        self.assertEqual(self.message(), "")
        tab.dismissed.clear()
        self.window.refresh()
        self.press_notice("End this page")
        self.wait(tab._showing_error, "end")
        self.assertIn("You ended this page", self.texts(tab.widget))
        tab.reload()
        self.loaded(tab, "Busy")
        self.assertEqual(self.message(), "")

    # Safety

    def list_dangerous(self, *hosts):
        dangerous.path().write_bytes(dangerous.build(["\n".join(hosts)]))
        self.addCleanup(lambda: dangerous.path().unlink(missing_ok=True))

    def test_dangerous_sites(self):
        self.list_dangerous("bad.localhost")
        bad = self.base.replace("127.0.0.1", "bad.localhost")
        tab = self.open("/one")
        accepted = self.window.engine.danger_accepted
        self.addCleanup(accepted.clear)
        tab.load(bad + "/two")
        self.wait(tab._showing_error, "warning")
        self.open("/one")
        self.script(f"const a=document.createElement('a'); a.href='{bad}/two'; a.click(); ''")
        self.wait(tab._showing_error, "warning after a link")
        self.assertNotIn("/two", requests)  # Stopped before the site was asked
        PAGES["/ahead"] = f"<title>Ahead</title><meta http-equiv=refresh content='0;url={bad}/two'>"
        for way in (f"location.href = '{bad}/two'; ''", f"location.replace('{bad}/two'); ''",
                    f"location.href = '{self.base}/ahead'; ''"):
            self.open("/one")
            self.script(way)
            self.wait(tab._showing_error, way)
            spin(0.2)
            self.assertTrue(tab._showing_error())
            self.assertNotEqual(tab.view.get_title(), "Two")  # The page was never there.
        PAGES["/frames"] = f"<title>Frames</title><iframe src='{bad}/two'></iframe>fine"
        self.open("/frames")
        spin(0.3)
        self.assertEqual(self.script("(() => { try { return frames[0].document.title || 'empty'; }"
                                     " catch { return 'other site'; } })()"), "empty")
        tab.load(bad + "/two")
        self.wait(tab._showing_error, "warning")
        self.window.download(bad + "/file")
        self.wait(lambda: self.window._downloads
                  and self.window._downloads[-1].state == "failed", "download to be stopped")
        self.assertIn("dangerous", self.window._downloads[-1].error)
        self.button(tab.widget, "Open it anyway").emit("clicked")
        self.loaded(tab, "Two")

    def test_programs_are_opened_only_after_a_question(self):
        from pipit.ui import side_downloads
        asked, opened = [], []
        self.window.ask = lambda message, *_: asked.append(message)
        self.addCleanup(lambda: self.window.__dict__.pop("ask"))
        self.addCleanup(setattr, side_downloads.launch, "open_folder",
                        side_downloads.launch.open_folder)
        side_downloads.launch.open_folder = opened.append
        for name in ("setup.exe", "tool.deb", "run.sh", "note.txt"):
            side_downloads.open_file(self.window, {"path": f"/x/{name}", "url": "https://a.org"})
        self.assertEqual(asked, ["Open setup.exe?", "Open tool.deb?", "Open run.sh?"])
        self.assertEqual(opened, ["/x/note.txt"])

    def test_scripts_and_styles(self):
        from pipit.ui.add_ons import AddOns
        FILES["/change.user.js"] = "text/javascript", (
            b"// ==UserScript==\n// @name Changer\n// @match *://127.0.0.1/*\n"
            b"// ==/UserScript==\ndocument.title = 'Changed';")

        def forget():
            while self.me.scripts.all():
                self.me.scripts.remove(0)
            self.app.scripts_changed(self.me)
        self.addCleanup(forget)
        self.first.load(self.base + "/change.user.js")
        self.wait(lambda: "This is an add-on" in self.message(), "offer")
        self.press_notice("Look at it and add…")
        self.wait(lambda: self.dialog(AddOns), "window")
        self.assertEqual(self.me.scripts.all(), [])  # Not before the user has agreed
        self.dialog(AddOns).accept()
        self.dialog(AddOns).close()
        self.open("/two", "Changed")
        self.me.scripts.put({"kind": "style", "name": "Colour", "sites": ["*://127.0.0.1/*"],
                             "code": "body { color: rgb(1, 2, 3) }"})
        self.app.scripts_changed(self.me)
        self.open("/one", "Changed")
        self.assertEqual(self.script("getComputedStyle(document.body).color"), "rgb(1, 2, 3)")
        self.me.scripts.put({**self.me.scripts.all()[0], "on": False}, 0)
        self.app.scripts_changed(self.me)
        self.open("/one")

    def test_fixes_reach_only_their_sites(self):
        from pipit.web import site_fixes
        code, frames, sites = site_fixes.FIXES[0]
        self.assertEqual(sites, ["https://x.com/*", "https://chat.x.com/*"])
        asked = "String(navigator.storage && typeof navigator.storage.getDirectory)"
        with mock.patch.object(site_fixes, "FIXES", [(code, frames, ["http://localhost/*"])]):
            self.app.scripts_changed(self.me)
            self.addCleanup(self.app.scripts_changed, self.me)
            self.open("/one", "One")
            self.assertEqual(self.script(asked), "undefined")
            self.open(self.base.replace("127.0.0.1", "localhost") + "/two", "Two")
            self.assertEqual(self.script(asked), "function")
            self.script("navigator.storage.getDirectory().catch(e => document.title = e.name); 1")
            self.wait(lambda: self.tabs.current.title == "SecurityError", "refusal")

    def test_video_ads_are_removed(self):
        from pipit.web import video_ads
        PAGES["/video"] = """<title>Video</title><script>
            const full = () => ({adPlacements: [1], adSlots: [2], playerAds: [3], video: 'v'});
            const left = part => Object.keys(part).join();
            var ytInitialPlayerResponse = full();
            const found = {first: left(ytInitialPlayerResponse)};
            const text = JSON.stringify({playerResponse: full(), entries: [
                {command: {reelWatchEndpoint: {adClientParams: {isAd: true}}}}, {id: 7}]});
            const several = JSON.parse(JSON.stringify([{playerResponse: full()}, null, 5]));
            found.text = left(JSON.parse(text).playerResponse);
            found.shorts = JSON.parse(text).entries.length;
            found.several = left(several[0].playerResponse) + several.length;
            found.plain = JSON.stringify([JSON.parse('null'), JSON.parse('"a"'), JSON.parse('3')]);
            try { JSON.parse('{'); } catch (error) { found.error = error.name; }
            const ask = new XMLHttpRequest();
            ask.open('GET', URL.createObjectURL(new Blob([text])));
            ask.responseType = 'json';
            ask.onload = async () => {
                found.asked = left(ask.response.playerResponse);
                found.fetched = left((await new Response(text).json()).playerResponse);
                document.title = 'Ready';
            };
            ask.send();
            </script>"""
        PAGES["/around"] = "<title>Around</title><iframe src='/video'></iframe>"
        clean = {"first": "video", "text": "video", "shorts": 1, "several": "video3",
                 "plain": '[null,"a",3]', "error": "SyntaxError", "asked": "video",
                 "fetched": "video"}
        ads = "adPlacements,adSlots,playerAds,video"
        self.addCleanup(self.me.settings.choose_for_site, "127.0.0.1", blocking=None)
        self.addCleanup(self.app.scripts_changed, self.me)
        with mock.patch.multiple(video_ads, SITES=["http://127.0.0.1/*"], _script=None):
            for tab in self.tabs.all():
                tab.scripts_changed()
            self.open("/video", "Ready")
            self.assertEqual(json.loads(self.script("JSON.stringify(found)")), clean)
            self.app.scripts_changed(self.me)  # It must neither get lost nor come twice.
            self.open("/around", "Around")
            inside = "document.querySelector('iframe').contentWindow.eval('JSON.stringify(found)')"
            self.assertEqual(json.loads(self.script(inside))["first"], "video")
            # Off for this site, with the shield
            self.tabs.current.set_choice("blocking", False)
            self.open("/video", "Ready")
            found = json.loads(self.script("JSON.stringify(found)"))
            self.assertEqual((found["first"], found["shorts"]), (ads, 2))
            self.tabs.current.set_choice("blocking", True)
            self.open("/video", "Ready")
            self.assertEqual(json.loads(self.script("JSON.stringify(found)")), clean)

    def test_video_ads_script_is_only_for_youtube(self):
        from pipit.web import video_ads
        for site in video_ads.SITES:
            self.assertRegex(site, r"^https://[a-z]+\.youtube(kids|-nocookie)?\.com/\*$")
        self.open("/one", "One")
        self.assertEqual(self.script("'ytInitialPlayerResponse' in window"), "false")

    def test_addresses_and_cards_are_filled_in(self):
        from pipit.core import details
        home, problem = details.clean(details.ADDRESS, {
            "name": "Asha Rao", "street": "12 Lake Road", "street2": "Flat 4", "city": "Pune",
            "postcode": "411001", "country": "India", "phone": "+91 98765"})
        self.assertEqual(problem, "")
        tab = self.open("/address")
        self.script("document.querySelector('[name=city]').focus(); ''")
        self.wait(lambda: tab.detail_field == "address", "the kind of field")
        counts = []
        values = "[...document.querySelectorAll('input, select')].map(i => i.value).join('|')"
        tab.fill_details(details.for_form(details.ADDRESS, home), counts.append)
        self.wait(lambda: counts, "filling")
        self.assertEqual(self.script(values),
                         "Asha Rao|12 Lake Road, Flat 4|Pune|411001|India|+91 98765|")
        self.assertFalse(tab.can_suspend())
        card, _problem = details.clean(details.CARD, {
            "holder": "ASHA RAO", "number": "4111 1111 1111 1111", "month": "8", "year": "29"})
        self.open("/card")
        tab.fill_details(details.for_form(details.CARD, card), counts.append)
        self.wait(lambda: len(counts) == 2, "filling")
        self.assertEqual(self.script(values), "ASHA RAO|4111111111111111|8|08/2029|")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_changing_a_saved_password(self):
        from pipit.ui.passwords import Passwords
        self.make_vault()
        old, new = Key("https://shop.example", "me"), Key("https://shop.example", "myself")
        self.save({old: "first one", ("https://b.example", ""): "x"})
        window = Passwords(self.window, self.me.vault)
        window.present()
        self.wait(lambda: "shop.example" in self.texts(window), "the list")

        def change():
            [part for part in self.parts(window._list) if isinstance(part, Gtk.Button)
             and part.get_tooltip_text() == "Change"][-1].emit("clicked")
            self.wait(window._form.get_visible, "the form")
        change()
        site, name, password = window._entries
        self.assertEqual([entry.get_text() for entry in window._entries],
                         ["https://shop.example", "me", "first one"])
        password.set_text("second one")
        self.button(window, "Save").emit("clicked")
        self.wait(lambda: not window._form.get_visible(), "saving")
        self.assertEqual(self.saved(old), "second one")
        change()
        name.set_text("myself")
        self.button(window, "Save").emit("clicked")
        self.wait(lambda: self.me.vault.keys() == [Key("https://b.example", ""), new], "the change")
        self.assertEqual(self.saved(new), "second one")
        change()
        self.me.vault.lock()  # Then nothing of it may stay in the window.
        self.wait(lambda: not window._form.get_visible(), "locking")
        self.assertEqual([entry.get_text() for entry in window._entries], ["", "", ""])
        window.close()

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_passwords_into_a_file(self):
        from pipit.core import logins
        from pipit.ui.passwords import Passwords
        self.make_vault()
        self.save({("https://shop.example", "me"): "a,\"b", ("https://b.example", ""): "x"})
        found = []
        self.me.vault.passwords(found.append)
        self.wait(lambda: found, "all passwords")
        file = self.downloads / "passwords.csv"
        file.write_text("old")
        file.chmod(0o644)
        window = Passwords(self.window, self.me.vault)
        window.present()
        window.write(str(file), found[0])
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        read, skipped = logins.read_export(file.read_text())
        self.assertEqual((read, skipped), (found[0], 0))
        self.assertEqual(read[logins.Key("https://shop.example", "me")], "a,\"b")
        self.assertIn("Delete the file", window.note.get_text())
        window.write(None, found[0])
        self.assertIn("on this computer", window.note.get_text())
        window.close()

    def end_keyring_service(self):
        """As after signing out of Ubuntu. Only the one of this test."""
        bus, names = Gio.bus_get_sync(Gio.BusType.SESSION), "org.freedesktop.DBus"
        process = bus.call_sync(
            names, "/org/freedesktop/DBus", names, "GetConnectionUnixProcessID",
            GLib.Variant("(s)", ("org.freedesktop.secrets",)), None, Gio.DBusCallFlags.NONE,
            -1, None).unpack()[0]
        folder = Path(f"/proc/{process}")
        self.assertIn(f"HOME={PROFILE}", (folder / "environ").read_text().split("\0"))
        os.kill(process, signal.SIGTERM)
        self.wait(lambda: not folder.exists(), "the end of the keyring service")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_passwords_after_signing_in_to_ubuntu(self):
        self.make_vault()
        logins = {("https://shop.example", "me"): "pw 1", ("https://b.example", "you"): "pw 2"}
        self.save(logins)
        known = len(self.me.vault.keys())
        self.me.vault.lock()
        self.end_keyring_service()
        # Another Pipit, because the service and the program both start anew.
        code = """
import sys
from gi.repository import GLib
from pipit.vault import Vault
vault, loop = Vault(), GLib.MainLoop()
vault.unlock(lambda *answer: vault.passwords(lambda found: (
    print(answer, len(found), found, flush=True), loop.quit())))
loop.run()
"""
        other = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.answer_prompt("main-pw", "Return")
        self.wait(lambda: other.poll() is not None, "the other Pipit")
        found = other.stdout.read()
        other.stdout.close()
        self.assertIn(f"(True, '') {known} ", found)
        for (site, name), password in logins.items():
            self.assertIn(f"origin='{site}', username='{name}'): '{password}'", found)
        # This one was open all the time and works again, too.
        self.refocus()
        self.assertEqual(self.unlock(), (True, ""))
        self.assertEqual(len(self.me.vault.keys()), known)
        self.assertEqual(self.saved(Key("https://shop.example", "me")), "pw 1")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_keyring_locked_by_another_program(self):
        self.make_vault()
        self.save({("https://shop.example", "me"): "pw"})
        told = []
        self.addCleanup(setattr, self.me.vault, "on_change", self.me.vault.on_change)
        self.me.vault.on_change = lambda: told.append(self.me.vault.keys())
        Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            "org.freedesktop.secrets", "/org/freedesktop/secrets",
            "org.freedesktop.Secret.Service", "Lock",
            GLib.Variant("(ao)", ([self.me.vault._keyring],)), None, Gio.DBusCallFlags.NONE,
            -1, None)
        self.wait(lambda: told == [[]], "Pipit to notice")
        self.assertFalse(self.me.vault.unlocked)
        self.assertIsNone(self.saved(Key("https://shop.example", "me")))

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_leaked_passwords(self):
        from pipit.core import password_check
        from pipit.ui.passwords import Passwords
        self.make_vault()
        self.save({("https://shop.example", "me"): "password",
                   ("https://b.example", "you"): "Tr4velling-far-away"})
        bad, rest = password_check.fingerprint("password")
        good = password_check.fingerprint("Tr4velling-far-away")[0]
        FILES[f"/range/{bad}"] = "text/plain", f"{'0' * 35}:4\r\n{rest}:12345\r\n".encode()
        FILES[f"/range/{good}"] = "text/plain", f"{rest}:7".encode()  # Of another password
        self.addCleanup(setattr, password_check, "LEAK_SERVICE", password_check.LEAK_SERVICE)
        password_check.LEAK_SERVICE = self.base + "/range/"
        self.window.ask = lambda message, detail, confirm, action, parent=None: action()
        self.addCleanup(delattr, self.window, "ask")
        window = Passwords(self.window, self.me.vault, check=True)
        window.present()
        self.wait(lambda: any(t.startswith("Easy to guess") for t in self.texts(window)), "check")
        self.assertFalse([path for path in requests if path.startswith("/range")])
        self.button(window, "Look for leaked ones too…").emit("clicked")
        self.wait(lambda: "Known from leaks (1)" in self.texts(window), "answer")
        self.assertIn("Found 12,345 times in leaks. Change it.", self.texts(window))
        self.assertLessEqual({f"/range/{bad}", f"/range/{good}"}, set(requests))
        self.assertFalse([path for path in requests if rest in path])  # Never the whole of it
        window.close()

    def test_clearing_the_last_hour(self):
        self.addCleanup(lambda: self.window.clear_data(lambda _ok: None))
        other = self.base.replace("127.0.0.1", "localhost")
        self.open("/store")
        for item in self.me.history._items:
            item["time"] -= 3 * 86400  # The first site was used three days ago.
        self.open(other + "/store", "Store")
        done = []
        self.open(other + "/one", "One")
        self.window.clear_data(done.append, kinds=("history", "logins"), seconds=3600)
        self.wait(lambda: done, "clearing")
        self.assertEqual(done, [True])
        self.assertTrue(all("localhost" not in i["url"] for i in self.me.history._items))
        self.open(other + "/two", "Two")
        self.assertEqual(self.script("String(localStorage.known) + document.cookie"), "undefined")
        self.open("/two")
        self.assertEqual(self.script("document.cookie"), "badge=1")

    def test_forgetting_one_site(self):
        other = self.base.replace("127.0.0.1", "localhost")
        self.addCleanup(lambda: self.window.clear_data(lambda _ok: None))
        self.open("/store")
        self.open(other + "/store", "Store")
        found, done = [], []
        self.window.engine.stored_sites(found.append)
        self.wait(lambda: found, "list of sites")
        self.assertLessEqual({"127.0.0.1", "localhost"}, {site[0] for site in found[0]})
        self.window.engine.forget_site("localhost", done.append)
        self.wait(lambda: done, "forgetting")
        self.open(other + "/one", "One")
        self.assertEqual(self.script("String(localStorage.known)"), "undefined")
        self.open("/one")
        self.assertEqual(self.script("String(localStorage.known)"), "yes")

    def test_safety_check_asks_nobody(self):
        from pipit.ui.safety_check import SafetyCheck
        self.me.settings.choose_for_site("cam.example", camera=True)
        self.act("safety-check")
        window = self.dialog(SafetyCheck)
        self.assertTrue(any("cam.example" in text for text in self.texts(window)))
        self.button(window, "Take them away").emit("clicked")
        self.assertNotIn("camera", self.me.settings.site("cam.example"))
        self.assertEqual(requests, [])
        window.close()

    # Memory

    def test_nothing_is_freed_in_other_threads(self):
        """WebKit ends the program when that happens to one of its parts."""
        self.assertFalse(gc.isenabled())  # Python would do it in any thread.
        freed, results = [], []

        class Part:
            def __init__(self):
                self.me = self  # Only the search for garbage finds it.

            def __del__(self):
                freed.append(threading.current_thread())

        def work():
            return len([[number] for number in range(200_000)]), threading.current_thread()

        gc.collect()
        Part()
        held = Part()
        held.me = None
        background.start(lambda part=held: work(), results.append)
        del held  # Now only the job has it.
        self.wait(lambda: results, "the work")
        self.assertEqual(results[0][0], 200_000)
        self.assertIsNot(results[0][1], threading.main_thread())
        kept = [[number] for number in range(2 * background.MANY)]
        background.look_for_garbage()
        self.assertEqual(freed, [threading.main_thread()] * 2)
        self.assertTrue(kept)
        self.assertFalse(background._running)

    def test_sleeping_tabs_keep_their_place(self):
        tab = self.open("/long")
        self.script("scrollTo(0, 900); ''")
        self.wait(lambda: self.script("scrollY") == "900", "scrolling")
        spin(0.5)
        self.open("/one", tab=self.window.open_tab())
        tab.suspend()
        self.assertEqual(tab.state, SUSPENDED)
        self.tabs.show(tab)
        self.loaded(tab, "Long")
        self.wait(lambda: self.script("scrollY") == "900", "the same place")

    def test_forgotten_processes_are_ended(self):
        for name in ("127.0.0.1", "localhost", "a.localhost", "b.localhost", "c.localhost"):
            self.open(self.base.replace("127.0.0.1", name) + "/one", "One")
        spin(0.5)
        ended, tidier = [], self.app._tidier
        tidier._is_spare = lambda process: False  # As if they had only just started
        tidier.tidy(ended.append)
        self.wait(lambda: ended, "tidying")
        self.assertEqual(ended, [0])
        self.assertGreater(len(web_processes()), 2)
        del tidier._is_spare  # Now it looks again by itself.
        self.wait(lambda: len(web_processes()) <= 2, "one page and one spare process", 25)
        self.open("/two")  # And everything still works.

    def test_pages_do_not_take_pipit_for_the_user(self):
        from pipit.web import processes
        tab = self.open("/clicked", "Clicked: false")
        found = []
        processes.locate([tab.view], found.append)
        self.wait(lambda: found, "the process")
        self.assertIn(found[0][tab.view], web_processes())
        self.window.side.open("memory")
        self.wait(lambda: self.window.side.panel._rows_of[tab].megabytes > 1, "the memory")
        spin(0.5)
        self.assertEqual(tab.title, "Clicked: false")

    def test_a_window_takes_its_dialogs_along(self):
        from pipit.ui.preferences import Preferences
        window = self.app.open_window(self.me)
        answers = []
        window.activate_action("win.settings")
        self.wait(lambda: self.dialog(Preferences), "settings")
        window.ask("Really?", "", "Yes", lambda: answers.append(True),
                   lambda: answers.append(False), self.dialog(Preferences))
        spin(0.3)
        window.close()
        self.wait(lambda: Gtk.Window.list_toplevels() == [self.window], "windows to go")
        self.wait(lambda: answers == [False], "the answer")

    def test_closed_things_are_freed(self):
        from pipit.ui.help import Help
        from pipit.ui.preferences import Preferences
        gone = []

        def note(*things):
            gone.extend((type(thing).__name__, weakref.ref(thing)) for thing in things)

        tab = self.window.open_tab(self.base + "/one")
        self.loaded(tab, "One")
        note(tab, tab.widget)
        self.tabs.close(tab)
        for name in ("tabs", "bookmarks", "later", "history", "downloads", "memory"):
            note(self.window.side.open(name))
        self.window.side.close()
        for window in (Preferences(self.window, self.me.settings, self.app), Help(self.window)):
            window.present()
            spin(0.1)
            note(window)
            window.close()
        other = self.app.open_window(self.me)
        self.loaded(other.open_tab(self.base + "/one"), "One")
        note(other, other.toolbar, other.tabs, other.side, other.tabs.current)
        other.close()
        del tab, other, window
        self.window.present()

        def left():
            gc.collect()
            return [name for name, thing in gone if thing() is not None]

        end = time.monotonic() + 6
        while left() and time.monotonic() < end:
            spin(0.3)
        self.assertEqual(left(), [])


if __name__ == "__main__":
    unittest.main()
