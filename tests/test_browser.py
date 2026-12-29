"""Drives the real browser against local servers.

Run with tests/run.sh, which gives it a private profile. Tests that press keys
or click need a virtual display and xdotool; they are skipped otherwise.
"""

import gzip
import os
import shutil
import signal
import ssl
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if "PIPIT_TEST_PROFILE" not in os.environ:
    raise unittest.SkipTest("run through tests/run.sh")

PROFILE = Path(os.environ["PIPIT_TEST_PROFILE"])
KEYS = os.environ.get("PIPIT_TEST_KEYS") == "1" and shutil.which("xdotool")
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import gi  # noqa: E402

for name, version in (("Gdk", "4.0"), ("Graphene", "1.0"), ("Gtk", "4.0"), ("WebKit", "6.0")):
    gi.require_version(name, version)

from pipit.web import graphics  # noqa: E402

graphics.apply()

import measure_ram  # noqa: E402
from gi.repository import Gio, GLib, Graphene, Gtk  # noqa: E402

from pipit.app import App  # noqa: E402
from pipit.core.logins import Key  # noqa: E402
from pipit.tabs.tab import EMPTY, LIVE, SUSPENDED  # noqa: E402

PAGES = {
    "/one": "<title>One</title><a id=a href=/two>two</a>",
    "/two": "<title>Two</title>two",
    "/click": "<title>Click</title><style>a{position:fixed;inset:0;display:block}</style>"
              "<a href='%s'>go</a>",
    "/blank": "<title>Blank</title><style>a{position:fixed;inset:0;display:block}</style>"
              "<a href=/popup target=_blank rel=opener>go</a>",
    "/popup": "<title>Popup</title><script>if(opener)opener.document.title='Told';</script>",
    "/unasked": "<title>Quiet</title><script>window.open('/two');location='mailto:a@b.c'</script>",
    "/script": "<title>Off</title><script>document.title='On'</script><img src=/pixel>",
    "/ads": "<title>Ads</title><script src='http://track.localhost:%d/ad.js'></script>"
            "<img src=/banner-1><img src=/pixel><p id=advert>ad</p>"
            "<script>onload=()=>document.title="
            "getComputedStyle(advert).display=='none'?'Hidden':'Shown'</script>",
    "/keys": "<title>Keys</title><script>addEventListener('keydown',e=>{e.preventDefault();"
             "document.title='Page saw '+e.key},true)</script>",
    "/form": "<title>Form</title><textarea autofocus style='position:fixed;inset:0'></textarea>",
    "/login": "<title>Login</title><input type=password style='position:fixed;inset:0;width:100%%'>%s",
    "/post": "<title>Post</title><body onload='document.forms[0].submit()'>"
             "<form method=post action='http://plain.test:%s/steal'><input name=p value=x></form>",
    "/article": "<title>Story</title><nav>Menu words</nav><h1>Headline</h1><div>"
                + "<p onclick=x()>This sentence is about as long as a normal one and has <a href=/two>a link</a>. " * 40
                + "<script>1</script></div>",
    "/signin": "<title>Signin</title><form action=/two><input name=user autofocus>"
               "<input name=pass type=password><button>Go</button></form>",
    "/signup": "<title>Signup</title><form action=/two><input name=email value=new@x.org>"
               "<input type=password autocomplete=new-password><input type=password></form>",
    "/spa": "<title>Spa</title><div id=f><input id=user><input type=password id=p>"
            "<button type=button onclick='setTimeout(()=>f.remove(),300)'>Go</button></div>",
    "/framed": "<title>Framed</title><iframe src=/signin width=600 height=300></iframe>",
    "/where": "<title>Asking</title><script>navigator.geolocation.getCurrentPosition("
              "()=>document.title='Given',()=>document.title='Denied')</script>",
}
requests = []
over_bad_connection = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        requests.append(self.path)
        if isinstance(self.connection, ssl.SSLSocket):
            over_bad_connection.append(self.path)
        path, _, query = self.path.partition("?")
        if path.startswith("/file"):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Disposition", 'attachment; filename="../../note.txt"')
            slow = path == "/file-slow"
            self.send_header("Content-Length", "1000000" if slow else "5")
            self.end_headers()
            try:
                self.wfile.write(b"hello" * (20000 if slow else 1))
                self.wfile.flush()
                if slow:
                    time.sleep(4)
            except OSError:
                pass
            return
        body = PAGES.get(path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if body and "%" in body:
            body = body % (self.server.server_port if path == "/ads" else query)
        self.wfile.write((body or "").encode())


def serve(certificate=None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    if certificate:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port


def spin(seconds):
    end = time.monotonic() + seconds
    context = GLib.MainContext.default()
    while time.monotonic() < end:
        if not context.iteration(False):
            time.sleep(0.005)


def web_processes():
    return [pid for name, pid, _ in measure_ram.report(os.getpid())[1]
            if name.startswith("WebKitWebProc")]


class BrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (PROFILE / "data" / "pipit").mkdir(parents=True, exist_ok=True)
        filters = PROFILE / "data" / "pipit" / "filters"
        filters.mkdir(exist_ok=True)
        for name, text in (("easylist", "||track.localhost^\n###advert\n/banner-$image\n"),
                           ("easyprivacy", "")):
            (filters / f"{name}.txt.gz").write_bytes(gzip.compress(text.encode()))
        cls.downloads = PROFILE / "Downloads"
        cls.base = f"http://127.0.0.1:{serve()}"
        pem = str(PROFILE / "bad.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                        "-subj", "/CN=wrong.example", "-keyout", pem, "-out", pem + ".crt"],
                       check=True, capture_output=True)
        with open(pem, "a", encoding="ascii") as stream:
            stream.write(Path(pem + ".crt").read_text())
        cls.tls = f"https://127.0.0.1:{serve(pem)}"
        cls.app = App()
        cls.app.register(None)
        cls.app.hold()
        cls.app.run_line = lambda *a: subprocess.Popen(
            [sys.executable, "run.py", *a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def setUp(self):
        from pipit.window import Window
        if self.app.window is None:
            self.app.window = Window(self.app)
        self.window = self.app.window
        self.tabs = self.window.tabs
        self.first = self.window.open_tab()
        for tab in self.tabs.all():
            if tab is not self.first:
                self.tabs.close(tab)
        for window in list(Gtk.Window.list_toplevels()):
            if window is not self.window:
                window.close()  # Dialogs left by an earlier test.
        self.window.present()
        spin(0.3)
        requests.clear()
        if KEYS:
            window = subprocess.check_output(
                ["xdotool", "search", "--onlyvisible", "--name", "Pipit"], text=True).split()[-1]
            subprocess.run(["xdotool", "windowfocus", window, "mousemove", "500", "400"], check=True)
            spin(0.2)

    def wait(self, test, message="condition", seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if test():
                return
            spin(0.05)
        state = [(t.state, t.uri, t.title) for t in self.tabs.all()]
        self.fail(f"timed out waiting for {message}; tabs: {state}")

    def open(self, path, title=None, tab=None):
        tab = tab or self.first
        uri = path if ":" in path else self.base + path
        tab.load(uri)
        title = title or path.strip("/").split("?")[0].capitalize()
        self.wait(lambda: tab.title == title and not tab.loading, title)
        return tab

    def xdo(self, *arguments):
        subprocess.run(["xdotool", *arguments], check=True)
        spin(0.4)

    def click(self, button=1, control=False):
        spin(0.4)
        self.xdo("mousemove", "505", "405")
        self.xdo("mousemove", "500", "400")
        if control:
            self.xdo("keydown", "ctrl", "click", str(button), "keyup", "ctrl")
        else:
            self.xdo("click", str(button))

    # Navigation

    def test_a_start_page_uses_no_web_process(self):
        self.assertEqual(self.first.state, EMPTY)
        self.assertIsNone(self.window._engine)

    def test_navigation_and_history(self):
        tab = self.open("/one")
        self.open("/two")
        self.assertEqual(self.window.toolbar.entry.get_text(), self.base + "/two")
        self.assertTrue(tab.can_go_back)
        tab.back()
        self.wait(lambda: tab.title == "One" and not tab.loading)
        tab.forward()
        self.wait(lambda: tab.title == "Two" and not tab.loading)
        titles = [i["title"] for i in self.app.history.recent("127.0.0.1")]
        self.assertIn("One", titles)

    def test_errors_and_retry(self):
        tab = self.open("/one")
        for uri in ("http://127.0.0.1:49999/", self.tls + "/one"):
            tab.load(uri)
            self.wait(tab._showing_error, uri)
            self.assertEqual(tab.uri, uri)
            spin(0.3)
            self.assertTrue(tab._showing_error())
        self.assertEqual(over_bad_connection, [])
        self.open("/two")
        self.assertFalse(tab._showing_error())

    def test_crash_affects_one_tab(self):
        first = self.open("/one")
        before = set(web_processes())
        second = self.window.open_tab(self.base + "/two")
        self.wait(lambda: second.title == "Two" and not second.loading)
        for pid in before:
            os.kill(pid, signal.SIGKILL)
        self.wait(first._showing_error, "crash page")
        spin(0.5)
        if not second._showing_error():
            self.assertEqual(second.title, "Two")
        first.reload()
        self.wait(lambda: not first._showing_error() and not first.loading)

    def test_permission_is_asked(self):
        questions = []

        def refuse(message, _detail, _confirm, _action, cancel):
            questions.append(message)
            cancel()

        self.window.ask = refuse
        self.addCleanup(lambda: self.window.__dict__.pop("ask"))
        self.open("/where", "Denied")
        self.assertEqual(questions, ["Allow 127.0.0.1 to know your location?"])

    # New tabs

    def test_unasked_popup_and_app_link_are_blocked(self):
        self.open("/unasked", "Quiet")
        spin(1)
        self.assertEqual(len(self.tabs.all()), 1)
        self.assertNotIn("/two", requests)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_blank_target_opens_linked_tab(self):
        opener = self.open("/blank")
        self.click()
        self.wait(lambda: len(self.tabs.all()) == 2, "new tab")
        self.wait(lambda: self.tabs.current.title == "Popup", "pop-up")
        self.wait(lambda: opener.title == "Told", "opener link")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_middle_and_control_click(self):
        tab = self.open("/click?/two", "Click")
        self.click(2)
        self.wait(lambda: len(self.tabs.all()) == 2, "background tab")
        self.click(control=True)
        self.wait(lambda: len(self.tabs.all()) == 3, "second background tab")
        self.assertIs(self.tabs.current, tab)
        self.wait(lambda: self.tabs.all()[1].title == "Two")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_shortcuts_with_page_focused(self):
        self.open("/one")
        self.open("/keys")
        self.click()
        self.xdo("key", "ctrl+t")
        self.assertEqual(len(self.tabs.all()), 2)
        self.xdo("type", "127.0.0.1:1/x")
        self.assertEqual(self.window.toolbar.entry.get_text(), "127.0.0.1:1/x")
        self.xdo("key", "Escape")
        self.assertEqual(self.window.toolbar.entry.get_text(), "")
        self.xdo("key", "ctrl+Tab")
        self.assertIs(self.tabs.current, self.first)
        self.xdo("key", "ctrl+shift+Tab")
        self.assertIsNot(self.tabs.current, self.first)
        self.xdo("key", "ctrl+w")
        self.assertEqual(self.tabs.all(), [self.first])
        self.click()
        requests.clear()
        self.xdo("key", "ctrl+r")
        self.wait(lambda: "/keys" in requests, "reload")
        self.xdo("key", "F5")
        self.wait(lambda: requests.count("/keys") == 2, "F5")
        self.click()
        self.xdo("key", "ctrl+l")
        self.xdo("type", self.base + "/two")
        self.xdo("key", "Return")
        self.wait(lambda: self.first.title == "Two" and not self.first.loading)
        self.xdo("key", "alt+Left")
        self.wait(lambda: self.first.title.startswith(("Keys", "Page")) and not self.first.loading)
        self.xdo("key", "alt+Right")
        self.wait(lambda: self.first.title == "Two")

    def test_twenty_tabs_leave_nothing_behind(self):
        self.open("/one")
        opened = [self.window.open_tab(self.base + "/two", background=True) for _ in range(19)]
        self.wait(lambda: all(t.title == "Two" and not t.loading for t in opened), "tabs", 40)
        most = len(web_processes())
        for tab in opened:
            self.tabs.close(tab)
        # WebKit may keep the page's own process and a warm spare or two.
        self.wait(lambda: len(web_processes()) <= 4, f"processes to end (had {most})", 25)

    # Memory features

    def test_suspend_and_restore(self):
        tab = self.open("/one")
        self.open("/two")
        self.window.open_tab()
        self.assertTrue(tab.can_suspend())
        tab.last_viewed -= 601
        self.window._suspender.check()
        self.assertEqual((tab.state, tab.view, tab.title), (SUSPENDED, None, "Two"))
        self.assertTrue(tab.can_go_back)
        self.tabs.step(1)
        self.assertEqual(tab.state, LIVE)
        self.wait(lambda: tab.title == "Two" and not tab.loading)
        tab.back()
        self.wait(lambda: tab.title == "One")

    def test_suspending_ends_the_process(self):
        self.open("/one")
        self.window.open_tab()
        pid, = [p for p in web_processes() if measure_ram.memory_mb(p) > 25] or [None]
        self.first.suspend()
        self.wait(lambda: not os.path.exists(f"/proc/{pid}"), "process to end")

    def test_suspension_exceptions(self):
        tab = self.open("/one")
        tab.last_viewed -= 6000
        self.window._suspender.check(low_memory=True)
        self.assertEqual(tab.state, LIVE)  # Current tab.
        self.window.open_tab()
        tab.last_viewed -= 6000
        tab.keep_awake = True
        self.window._suspender.check()
        self.assertEqual(tab.state, LIVE)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_typed_text_prevents_suspension(self):
        tab = self.open("/form")
        self.click()
        self.xdo("type", "draft")
        self.wait(lambda: tab.edited, "edit notice")
        self.assertFalse(tab.can_suspend())
        self.open("/one")
        self.assertTrue(tab.can_suspend())

    def test_images_and_javascript_toggles(self):
        tab = self.open("/script", "On")
        self.assertIn("/pixel", requests)
        tab.set_choice("javascript", False)
        self.wait(lambda: tab.title == "Off" and not tab.loading, "JavaScript off")
        requests.clear()
        tab.set_choice("images", False)
        self.wait(lambda: "/script" in requests and not tab.loading)
        spin(0.5)
        self.assertNotIn("/pixel", requests)
        self.assertTrue(self.window.toolbar._mode.get_visible())
        tab.remember_site(True)
        other = self.window.open_tab()
        self.open("/script", "Off", other)
        other.remember_site(False)
        third = self.window.open_tab()
        self.open("/script", "On", third)

    def test_blocking_and_site_exception(self):
        self.wait(lambda: not self.app._blocker._compiling, "filters", 20)
        tab = self.open("/ads", "Hidden")
        self.assertIn("/pixel", requests)
        self.assertNotIn("/ad.js", requests)
        self.assertNotIn("/banner-1", requests)
        tab.set_choice("blocking", False)
        self.wait(lambda: "/ad.js" in requests, "script allowed")
        tab.set_choice("blocking", True)

    # Everyday tools

    def test_find_in_page(self):
        self.open("/one")
        self.window._open_find()
        count = self.window._find_bar._count
        self.window._find_bar.entry.set_text("TWO")
        self.wait(lambda: count.get_text() == "1 match", "match")
        self.window._find_bar.entry.set_text("absent")
        self.wait(lambda: count.get_text() == "Not found", "no match")
        self.window._find_bar.close()
        self.assertIsNone(self.window._find_controller)

    def test_zoom_survives_suspension(self):
        tab = self.open("/one")
        tab.set_zoom(1.5)
        self.window.open_tab()
        tab.suspend()
        self.tabs.select(1)
        self.assertEqual(tab.view.get_zoom_level(), 1.5)

    def test_reopen_closed_tab(self):
        tab = self.window.open_tab()
        self.open("/one", tab=tab)
        self.open("/two", tab=tab)
        self.tabs.close(tab)
        self.tabs.reopen()
        self.wait(lambda: self.tabs.current.title == "Two" and not self.tabs.current.loading)
        self.assertTrue(self.tabs.current.can_go_back)

    def test_private_window_leaves_nothing(self):
        self.app.open_private()
        private = [w for w in self.app.get_windows() if w is not self.window][0]
        tab = private.tabs.current
        before = len(self.app.history._items)
        self.open("/two?private", tab=tab)
        self.assertIsNot(private.engine.session, self.window.engine.session)
        self.assertEqual(len(self.app.history._items), before)
        private.close()
        self.wait(lambda: len(self.app.get_windows()) == 1, "private window to close")
        self.assertIs(self.app.window, self.window)

    def test_tabs_return_asleep(self):
        self.app.settings._values["restore_tabs"] = True
        self.addCleanup(self.app.settings._values.update, restore_tabs=False)
        self.open("/two")
        self.app._save_session()
        self.app._restore_tabs()
        tab = self.tabs.all()[-1]
        self.assertEqual((tab.state, tab.title), (SUSPENDED, "Two"))
        self.tabs.select(9)
        self.wait(lambda: tab.state == LIVE and tab.title == "Two" and not tab.loading)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_suggestions(self):
        self.open("/one")
        self.open("/two")
        self.xdo("key", "ctrl+l")
        self.xdo("type", "one 127")
        self.assertTrue(self.window.toolbar._suggestions.get_visible())
        self.xdo("key", "Down")
        self.xdo("key", "Return")
        self.wait(lambda: self.first.title == "One", "suggested page")

    def test_reading_view(self):
        tab = self.open("/article", "Story")
        tab.set_reading(True, self.fail)
        self.wait(lambda: tab.reading and tab.title == "Headline", "reading view")
        self.assertEqual(tab.uri, self.base + "/article")
        found = []
        tab.view.evaluate_javascript(
            "document.body.innerText.includes('Menu') + ' ' + document.scripts.length + ' ' +"
            "document.querySelectorAll('[onclick]').length + ' ' + document.links.length",
            -1, "pipit", None, None,
            lambda v, r: found.append(v.evaluate_javascript_finish(r).to_string()))
        self.wait(lambda: found)
        self.assertEqual(found, ["false 0 0 40"])
        tab.set_reading(False, self.fail)
        self.wait(lambda: not tab.reading and tab.title == "Story", "normal page")
        failed = []
        self.open("/one")
        tab.set_reading(True, lambda: failed.append(1))
        self.wait(lambda: failed, "no article")

    def test_pin_sleep_and_panel(self):
        one = self.open("/one")
        two = self.window.open_tab(self.base + "/two")
        self.wait(lambda: two.title == "Two" and not two.loading)
        self.tabs.pin(two, True)
        self.assertEqual(self.tabs.all(), [two, one])
        self.assertEqual(self.tabs.sleep_others(), 1)
        self.assertEqual(one.state, SUSPENDED)
        self.tabs.open_panel()
        spin(1)
        panel = self.tabs._panel
        self.assertIn("MB", panel._memory.get_text())
        panel._search.set_text("one")
        spin(0.5)
        panel._open_first()
        self.assertIs(self.tabs.current, one)
        self.tabs.pin(two, False)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_tab_menu(self):
        self.open("/one")
        self.xdo("mousemove", "80", "70")
        self.xdo("mousemove", "82", "72", "click", "3")
        spin(0.5)
        self.xdo("mousemove", "85", "155")
        self.xdo("mousemove", "87", "157", "click", "1")  # Duplicate
        self.wait(lambda: len(self.tabs.all()) == 2 and self.tabs.current.title == "One")

    def test_clear_everything(self):
        self.open("/one")
        self.window.open_tab(self.base + "/two")
        self.window.ask = lambda _m, _d, _c, action, *_: action()
        self.addCleanup(lambda: self.window.__dict__.pop("ask"))
        self.window._clear_everything()
        self.assertEqual([t.state for t in self.tabs.all()], [EMPTY])
        self.assertEqual(self.app.history.recent(), [])
        self.tabs.reopen()
        self.assertEqual(len(self.tabs.all()), 1)

    def test_screenshot(self):
        self.open("/one")
        self.window._screenshot()
        self.wait((self.downloads / "Screenshot One.png").exists, "picture")

    def test_look(self):
        settings = Gtk.Settings.get_default()
        self.assertEqual(settings.get_property("gtk-theme-name"), "Default")
        self.assertFalse(settings.get_property("gtk-application-prefer-dark-theme"))
        self.open("/one")
        self.assertFalse(self.window._bookmarks_bar.get_visible())
        self.window._toggle_bookmark()
        self.assertTrue(self.window._bookmarks_bar.get_visible())
        self.window._toggle_bookmark()
        for name in ("_show_settings", "_show_help", "_show_history", "_show_bookmarks"):
            getattr(self.window, name)()
            spin(0.3)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_bookmark_folders(self):
        from pipit.ui.bookmarks_window import BookmarksWindow
        marks = self.window.bookmarks
        self.addCleanup(lambda: ([marks.remove(i["url"]) for i in marks.all()],
                                 self.window.apply_layout()))
        marks.add_all([{"url": self.base + "/one", "title": "One_x", "folder": ["Work", "Deep"]},
                       {"url": self.base + "/two", "title": "Two", "folder": ["Work"]}]
                      + [{"url": f"https://{n}.com", "title": str(n), "folder": []}
                         for n in range(12)])
        self.window.apply_layout()
        spin(0.5)
        self.xdo("mousemove", "50", "66")
        self.xdo("mousemove", "52", "68", "click", "1")  # The folder on the bar
        spin(0.5)
        self.xdo("key", "Down")
        self.xdo("key", "Return")
        self.wait(lambda: self.first.title == "Two", "bookmark in a folder")
        buttons = [b for b in self.window._bookmarks_bar if isinstance(b, Gtk.MenuButton)]
        self.assertEqual(len(buttons), 2)  # The folder, and the rest that did not fit
        buttons[1].popup()
        spin(0.5)
        self.assertEqual(buttons[1].get_menu_model().get_n_items(), 4)
        buttons[1].popdown()

        window = BookmarksWindow(self.window, marks, self.window.navigate)
        window.present()
        spin(0.3)
        window._list.get_row_at_index(0).activate_entry()
        self.assertEqual(window._folder, ["Work"])
        self.assertIsNone(window._list.get_row_at_index(2))
        marks.move(next(i for i in marks.all() if i["title"] == "One_x"), [])
        window._enter(["Work", "Deep"])
        self.assertEqual(window._folder, ["Work"])  # Deep is gone with its last bookmark.
        window._search.set_text("one_x")
        self.wait(lambda: window._where.get_text() == "Found")
        window._list.get_row_at_index(0).activate_entry()
        self.wait(lambda: self.first.title == "One")

    # Password safety

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_password_notice(self):
        tab = self.open("/login?x", "Login")
        notice = self.window._notice
        self.assertFalse(notice.get_visible())
        self.click()
        self.wait(notice.get_visible, "notice")
        self.window._trust_password_site()
        self.assertFalse(notice.get_visible())
        self.open("/one")
        self.open("/login?x", "Login")
        self.click()
        self.wait(lambda: tab.password_notice)
        self.assertFalse(notice.get_visible())

    def test_plain_http_is_stopped(self):
        # Pretend this test server is on the internet, where HTTPS is required.
        from unittest import mock
        with mock.patch("pipit.core.address.needs_encryption",
                        lambda uri: uri.startswith("http://127.0.0.1")):
            tab = self.first
            tab.load(self.base + "/one")
            self.wait(tab._showing_error, "warning")
            self.assertNotIn("/one", requests)
            self.window.engine.http_allowed.add("127.0.0.1")
            self.open("/one")
            self.window.engine.http_allowed.clear()

    def test_form_to_plain_http_is_not_sent(self):
        tab = self.first
        tab.load(self.base + "/post?8080")
        self.wait(tab._showing_error, "form warning")

    def test_logins_are_not_saved(self):
        self.open("/one")
        self.assertTrue(self.window.engine.session.is_ephemeral())
        self.assertFalse((PROFILE / "data" / "pipit" / "cookies.sqlite").exists())
        self.assertFalse((PROFILE / "data" / "pipit" / "webkit").exists())

    # Saved passwords

    def script(self, code):
        found = []
        view = self.tabs.current.view
        view.evaluate_javascript(
            code, -1, None, None, None,
            lambda v, r: found.append(v.evaluate_javascript_finish(r).to_string()))
        self.wait(lambda: found, "script")
        return found[0]

    def type_at(self, selector, text, *keys):
        spin(0.3)
        x, y = self.script(f"var b=document.querySelector('{selector}').getBoundingClientRect();"
                           "(b.x+b.width/2)+' '+(b.y+b.height/2)").split()
        found, point = self.tabs.current.view.compute_point(
            self.window, Graphene.Point().init(float(x), float(y)))
        self.xdo("mousemove", str(int(point.x)), str(int(point.y)), "click", "1")
        if text:
            self.xdo("type", text)
        for key in keys:
            self.xdo("key", key)

    def answer_prompt(self, *keys):
        """Type into Ubuntu's own password prompt, a separate program."""
        def prompt():
            out = subprocess.run(["xdotool", "search", "--onlyvisible", "--class", "gcr-prompter"],
                                 capture_output=True, text=True, check=False).stdout.split()
            return out and out[-1]
        self.wait(prompt, "Ubuntu's password prompt")
        spin(0.7)
        self.xdo("windowfocus", prompt())
        for key in keys:
            self.xdo(*(("key", key) if key in ("Tab", "Return", "Escape") else ("type", key)))
        self.wait(lambda: not prompt(), "prompt to close")

    def refocus(self):
        window = subprocess.check_output(
            ["xdotool", "search", "--onlyvisible", "--name", "Pipit"], text=True).split()[-1]
        self.xdo("windowfocus", window)

    def unlock(self, password="main-pw"):
        done = []
        self.app.vault.unlock(lambda *a: done.append(a))
        if password:
            self.answer_prompt(password, "Return")
        else:
            self.answer_prompt("Escape")
        self.wait(lambda: done, "unlocking")
        self.refocus()
        return done[0]

    def make_vault(self):
        if self.app.vault.unlocked:
            return
        states = []
        self.app.vault.check(lambda *a: states.append(a))
        self.wait(lambda: states, "keyring")
        if states[0][0] == "new":
            done = []
            self.app.vault.unlock(lambda *a: done.append(a))
            self.answer_prompt("main-pw", "Tab", "main-pw", "Return")
            self.wait(lambda: done, "new keyring")
            self.assertEqual(done, [(True, "")])
            self.refocus()
        else:
            self.assertEqual(self.unlock(), (True, ""))

    def save(self, logins):
        done = []
        self.app.vault.save({Key(*k): v for k, v in logins.items()}, lambda *a: done.append(a))
        self.wait(lambda: done, "saving")
        self.assertEqual(done, [(len(logins), "")])

    def saved(self, key):
        done = []
        self.app.vault.password(key, lambda *a: done.append(a[0]))
        self.wait(lambda: done, "reading a password")
        return done[0]

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_passwords_save_lock_and_fill(self):
        self.make_vault()
        bar, vault = self.window.logins.bar, self.app.vault
        key = Key(self.base, "typed-user")
        self.open("/signin")
        self.type_at("[name=user]", "typed-user", "Tab")
        self.xdo("type", "typed-secret")
        self.assertFalse(bar.get_visible())
        self.xdo("key", "Return")
        self.wait(bar.get_visible, "offer to save")
        self.assertEqual(bar.username.get_text(), "typed-user")
        self.window.logins._save()
        self.wait(lambda: key in vault.keys(), "saved")
        self.assertFalse(bar.get_visible())
        self.assertIsNone(self.window.logins._pending)
        self.assertEqual(self.saved(key), "typed-secret")
        self.assertIsInstance(vault._items[key], str)  # Only where it is, not what it is.

        # On disk nothing can be read, and locked means locked.
        files = list((PROFILE / "data").rglob("*.keyring"))
        self.assertTrue(files)
        for file in (f for f in PROFILE.rglob("*") if f.is_file()):
            for word in (b"typed-secret", b"main-pw"):
                self.assertNotIn(word, file.read_bytes(), file)
        for word in (b"typed-user", self.base.encode()):
            self.assertNotIn(word, files[0].read_bytes())
        vault._timed_out()
        self.assertEqual(vault.keys(), [])
        refused = []
        vault.password(key, lambda *a: refused.append(a))
        self.assertIsNone(refused[0][0])
        self.assertEqual(self.unlock(None), (False, ""))
        self.assertFalse(vault.unlocked)
        self.assertEqual(self.unlock(), (True, ""))

        # Filled only when asked, and no second offer for the same password.
        self.open("/signin")
        values = "[...document.querySelectorAll('input')].map(i=>i.value).join('|')"
        spin(0.5)
        self.assertEqual(self.script(values), "|")
        self.window.logins.fill(key)
        self.wait(lambda: self.script(values) == "typed-user|typed-secret", "filled in")
        self.assertFalse(self.first.can_suspend())
        self.type_at("[type=password]", "", "Return")
        self.wait(lambda: self.first.title == "Two")
        spin(0.5)
        self.assertFalse(bar.get_visible())
        # A changed password is offered, and replaces the old one.
        self.window.logins.typed(key, "changed")
        self.wait(bar.get_visible, "offer to update")
        self.window.logins._save()
        self.wait(lambda: self.saved(key) == "changed", "updated")
        self.assertEqual(vault.keys().count(key), 1)

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_passwords_stay_with_their_site(self):
        self.make_vault()
        other = Key("https://bank.com", "victim")
        here = Key(self.base, "me")
        self.save({other: "bank-secret", here: "here-secret"})
        logins = self.window.logins
        self.assertNotIn(other, sum(logins.matching(self.base), []))
        self.assertEqual(logins.matching("https://bank.com.evil.net"), ([], []))
        self.assertEqual(logins.matching("https://www.bank.com")[1], [other])
        self.assertEqual(logins.matching("http://bank.com"), ([], []))
        self.open("/signin")
        outcome = []
        self.first.fill_login(other, "bank-secret", outcome.append)
        self.wait(lambda: outcome)
        self.assertEqual(outcome, ["moved"])
        self.open("/framed")
        spin(0.5)
        self.first.fill_login(here, "here-secret", outcome.append)
        self.wait(lambda: len(outcome) == 2)
        self.assertEqual(outcome[1], "none")
        self.assertEqual(self.script("frames[0].document.querySelector('[type=password]').value"),
                         "")
        # The page cannot reach Pipit's scripts to fake or read anything.
        self.assertEqual(self.script(
            "String(window.webkit?.messageHandlers?.pipitLogin)"), "undefined")

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_password_offers(self):
        logins, bar = self.window.logins, self.window.logins.bar
        self.open("/spa")
        self.type_at("#user", "spa-user", "Tab")
        self.xdo("type", "spa-secret")
        self.type_at("button", "")
        self.wait(bar.get_visible, "offer on a page without a form")
        self.assertEqual(logins._pending, (Key(self.base, "spa-user"), "spa-secret"))
        logins._never()
        self.assertFalse(bar.get_visible())
        logins.typed(Key(self.base, "x"), "y")
        self.assertFalse(bar.get_visible())
        self.app.settings.forget_all_sites()
        logins.typed(Key(self.base, "x"), "y")
        self.assertTrue(bar.get_visible())
        logins._expired()
        self.assertIsNone(logins._pending)
        self.app.settings["offer_passwords"] = False
        logins.typed(Key(self.base, "x"), "y")
        self.assertFalse(bar.get_visible())
        self.app.settings["offer_passwords"] = True
        self.app.open_private()
        private = next(w for w in self.app.get_windows() if getattr(w, "private", False))
        private.logins.typed(Key(self.base, "x"), "y")
        self.assertFalse(private.logins.bar.get_visible())
        private.close()
        self.refocus()
        self.open("/signup")
        logins.create()
        self.wait(bar.get_visible, "offer for a new password")
        first, second = self.script("[...document.querySelectorAll('[type=password]')]"
                                    ".map(i=>i.value).join(' ')").split()
        self.assertEqual((first, first), (second, logins._pending[1]))
        self.assertEqual(bar.username.get_text(), "new@x.org")
        logins.forget()

    @unittest.skipUnless(KEYS, "needs xdotool")
    def test_password_window_and_import(self):
        from pipit.ui import secret_clipboard
        from pipit.ui.import_data import ImportData
        from pipit.ui.passwords import Passwords
        self.make_vault()
        self.save({("https://kept.example", "me"): "old"})
        file = PROFILE / "export.csv"
        file.write_text("name,url,username,password\nA,https://kept.example/,me,new\n"
                        "B,https://added.example/x,you,pw\nC,ftp://no,you,pw\n")
        self.window.ask = lambda _m, _d, _c, action, *_, **__: action()
        self.addCleanup(lambda: self.window.__dict__.pop("ask"))
        window = ImportData(self.window, self.app.vault)
        window.present()
        window.import_file(Gio.File.new_for_path(str(file)))
        self.wait(lambda: "deleted" in window.note.get_text(), "import")
        self.assertTrue(window.note.get_text().startswith("1 passwords added. 1 were already"),
                        window.note.get_text())
        self.assertFalse(file.exists())
        self.assertEqual(self.saved(Key("https://kept.example", "me")), "old")
        self.assertEqual(self.saved(Key("https://added.example", "you")), "pw")
        window.close()

        window = Passwords(self.window, self.app.vault)
        window.present()
        spin(0.5)
        self.assertEqual(window._stack.get_visible_child_name(), "open")
        window._delete(Key("https://added.example", "you"))
        self.wait(lambda: Key("https://added.example", "you") not in self.app.vault.keys())
        clipboard = self.window.get_clipboard()
        secret_clipboard.copy("copied-secret")
        self.assertIsNotNone(clipboard.get_content())
        secret_clipboard.clear()
        self.assertIsNone(clipboard.get_content())
        self.app.vault.lock()
        self.wait(lambda: window._stack.get_visible_child_name() == "locked", "locked window")
        window.close()

    # Downloads

    def test_download_names_and_collisions(self):
        for expected in ("note.txt", "note (1).txt"):
            self.first.load(self.base + "/file")
            self.wait(lambda e=expected: (self.downloads / e).exists(), expected)
            self.wait(lambda: not self.window.active_downloads(), "finish")
            self.assertEqual((self.downloads / expected).read_text(), "hello")
        self.assertFalse(self.first._showing_error())

    def test_download_cancel_and_quit_prompt(self):
        self.first.load(self.base + "/file-slow")
        self.wait(lambda: self.window.active_downloads() and self.window.active_downloads()[0].path)
        self.assertTrue(self.window._on_close_request(None))  # Asks instead of closing.
        if KEYS:
            spin(0.5)
            self.xdo("key", "Escape")
            self.assertEqual(self.window.active_downloads()[0].state, "active")
            self.assertTrue(self.window.get_visible())
        self.window.active_downloads()[0].cancel()
        self.assertEqual(self.window.active_downloads(), [])
        self.assertEqual(self.window._downloads.items[-1].state, "cancelled")

    # Application

    def test_second_launch_uses_this_window(self):
        launched = self.app.run_line(self.base + "/two")
        self.wait(lambda: len(self.tabs.all()) == 2 and self.tabs.current.title == "Two",
                  "tab from second launch", 15)
        self.wait(lambda: launched.poll() == 0, "second launch to exit")

    def test_z_clear_data(self):
        self.open("/one")
        messages = []
        self.window._clear_data(messages.append)
        self.wait(lambda: messages)
        self.assertEqual(messages, ["Cleared"])
        self.assertEqual(self.app.history.recent(), [])

    def test_zz_closing_last_tab_closes_window(self):
        self.tabs.close(self.first)
        self.wait(lambda: self.app.window is None, "window to close")


if __name__ == "__main__":
    unittest.main()
