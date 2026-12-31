"""The real browser and local servers, for test_browser.py and test_features.py.

Run them with tests/run.sh, which gives them a private profile. Tests that press
keys or click need a virtual display and xdotool; they are skipped otherwise.
"""

import gc
import gzip
import os
import shutil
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

graphics.apply(os.environ.get("PIPIT_TEST_GRAPHICS", "least"))

import measure_ram  # noqa: E402
from gi.repository import Gdk, GLib, Graphene, Gtk  # noqa: E402

from pipit.app import App  # noqa: E402
from pipit.core.logins import Key  # noqa: E402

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
    "/login": "<title>Login</title>"
              "<input type=password style='position:fixed;inset:0;width:100%%'>%s",
    "/post": "<title>Post</title><body onload='document.forms[0].submit()'>"
             "<form method=post action='http://plain.test:%s/steal'><input name=p value=x></form>",
    "/article": "<title>Story</title><nav>Menu words</nav><h1>Headline</h1><div>"
                + ("<p onclick=x()>This sentence is about as long as a normal one and has "
                   "<a href=/two>a link</a>. ") * 40
                + "<script>1</script></div>",
    "/signin": "<title>Signin</title><form method=post action=/two><input name=user autofocus>"
               "<input name=pass type=password><button>Go</button></form>",
    "/signup": "<title>Signup</title><form action=/two><input name=email value=new@x.org>"
               "<input type=password autocomplete=new-password><input type=password></form>",
    "/spa": "<title>Spa</title><div id=f><input id=user><input type=password id=p>"
            "<button type=button onclick='setTimeout(()=>f.remove(),300)'>Go</button></div>",
    "/framed": "<title>Framed</title><iframe src=/signin width=600 height=300></iframe>",
    "/login-cookie": "<title>Login-cookie</title>hello",
    "/kept": "<title>New</title><script src=/kept.js></script>",
    "/kept.js": "if(localStorage.me)document.title='Known';localStorage.me=1",
    "/where": "<title>Asking</title><script>navigator.geolocation.getCurrentPosition("
              "()=>document.title='Given',()=>document.title='Denied')</script>",
}
PNG = (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\0\x01\0\0\0\x01\x08\x06\0\0\0\x1f\x15\xc4\x89\0\0\0\rID"
       b"ATx\xdac\xfc\xcf\xc0P\x0f\0\x04\x85\x01\x80\x84\xa9\x8c!\0\0\0\0IEND\xaeB`\x82")
requests = []
RELEASE = {}  # path -> file, for the update tests
FILES = {"/favicon.ico": ("image/png", PNG)}  # path -> (type, content)
cookies = []  # (path, Cookie header)
over_bad_connection = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def do_GET(self):
        requests.append(self.path)
        if isinstance(self.connection, ssl.SSLSocket):
            over_bad_connection.append(self.path)
        path, _, query = self.path.partition("?")
        cookies.append((path, self.headers.get("Cookie", "")))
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
        if path in RELEASE:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(RELEASE[path])
            return
        if path in FILES:
            kind, content = FILES[path]
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        body = PAGES.get(path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html")
        if path.startswith("/kept"):
            self.send_header("Cache-Control", "max-age=600")
            self.send_header("Set-Cookie", "kept=topsecret; Max-Age=9999")
        if path == "/login-cookie":
            self.send_header("Set-Cookie", "session=me; HttpOnly; SameSite=Lax")
            self.send_header("Set-Cookie", "long=lasting; Max-Age=9999")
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


class Browser(unittest.TestCase):
    """What the test classes share. A process can hold only one Pipit."""

    @classmethod
    def setUpClass(cls):
        if not hasattr(Browser, "app"):
            Browser._start()

    @classmethod
    def _start(cls):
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
        cls.me = cls.app.profile("")
        cls.me.settings["stay_signed_in"] = False  # Each test starts without logins.
        cls.app.run_line = lambda *a: subprocess.Popen(
            [sys.executable, "run.py", *a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def setUp(self):
        self.window = self.app.front or self.app.open_window(self.me)
        self.tabs = self.window.tabs
        self.first = self.window.open_tab()
        for tab in self.tabs.all():
            if tab is not self.first:
                self.tabs.close(tab)
        for window in list(Gtk.Window.list_toplevels()):
            if window is not self.window and window.get_visible():
                window.close()  # Dialogs left by an earlier test.
        self.window._stay_bar._domain, self.window._stay_bar._earlier = "", []
        self.window._stay_bar.update()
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

    def press(self, widget, button="1"):
        """A real click in the middle of a widget, also in a menu."""
        native = widget.get_native()
        _found, area = widget.compute_bounds(native)
        x, y = native.get_surface_transform()
        x += area.get_x() + area.get_width() / 2
        y += area.get_y() + area.get_height() / 2
        surface = native.get_surface()
        while isinstance(surface, Gdk.Popup):
            x, y = x + surface.get_position_x(), y + surface.get_position_y()
            surface = surface.get_parent()
        self.xdo("mousemove", str(int(x) - 2), str(int(y) - 2))
        self.xdo("mousemove", str(int(x)), str(int(y)), "click", button)

    def choose(self, text):
        """An entry of the menu that is open."""
        self.press(next(part for part in self.parts(self.window) if isinstance(part, Gtk.Label)
                        and part.get_text() == text and part.get_mapped()))

    # Looking at the window

    def parts(self, widget):
        """A widget and everything in it."""
        yield widget
        child = widget.get_first_child()
        while child:
            yield from self.parts(child)
            child = child.get_next_sibling()

    def popover(self, kind):
        """The open panel of this kind, wherever it is attached."""
        return next((part for part in self.parts(self.app.get_active_window() or self.window)
                     if isinstance(part, kind) and part.get_visible()), None)

    def dialog(self, kind):
        """The open window of this kind."""
        return next((w for w in Gtk.Window.list_toplevels() if isinstance(w, kind)), None)

    def button(self, inside, text):
        """The button with this text or tooltip."""
        return next(part for part in self.parts(inside) if isinstance(part, Gtk.Button)
                    and text in (part.get_label(), part.get_tooltip_text()))

    def texts(self, inside):
        return [part.get_text() for part in self.parts(inside)
                if isinstance(part, Gtk.Label) and part.get_mapped()]

    def act(self, name):
        """What a menu entry or a key does."""
        self.app.front.activate_action(f"win.{name}")
        spin(0.2)

    def message(self):
        """What the bar above the page says."""
        notice = self.window.notice
        return notice.text.get_text() if notice.get_visible() else ""

    # What several tests need

    def fill_bar(self, *items):
        marks = self.window.bookmarks
        marks.add_all([{"url": f"https://{title.lower()}.example", "title": title,
                        "folder": folder} for title, folder in items])
        self.addCleanup(lambda: ([marks.remove(i["url"]) for i in marks.all()],
                                 self.window.show_bookmarks_bar()))
        self.window.show_bookmarks_bar()
        spin(0.5)
        return self.window._bookmarks_bar, marks

    def reopen(self):
        """Close the last window of the profile, which ends its logins, and open one."""
        self.app.front.close()
        self.wait(lambda: not self.me.windows, "end")
        spin(0.3)
        gc.collect()  # WebKit crashed here if objects went in the wrong order.
        spin(0.2)
        self.app.open_window(self.me)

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
        self.me.vault.unlock(lambda *a: done.append(a))
        if password:
            self.answer_prompt(password, "Return")
        else:
            self.answer_prompt("Escape")
        self.wait(lambda: done, "unlocking")
        self.refocus()
        return done[0]

    def make_vault(self, vault=None):
        vault = vault or self.me.vault
        if vault.unlocked:
            return
        states = []
        vault.check(lambda *a: states.append(a))
        self.wait(lambda: states, "keyring")
        if states[0][0] == "new":
            done = []
            vault.unlock(lambda *a: done.append(a))
            self.answer_prompt("main-pw", "Tab", "main-pw", "Return")
            self.wait(lambda: done, "new keyring")
            self.assertEqual(done, [(True, "")])
            self.refocus()
        else:
            self.assertEqual(self.unlock(), (True, ""))

    def save(self, logins):
        done = []
        self.me.vault.save({Key(*k): v for k, v in logins.items()}, lambda *a: done.append(a))
        self.wait(lambda: done, "saving")
        self.assertEqual(done, [(len(logins), "")])

    def saved(self, key):
        done = []
        self.me.vault.password(key, lambda *a: done.append(a[0]))
        self.wait(lambda: done, "reading a password")
        return done[0]
