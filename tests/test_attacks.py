"""Pages that pretend to be another site, in the real browser. Run with tests/run.sh.

"evil" is the page that attacks. "bank" takes an encrypted connection and never answers, as
the closed port of a real site can, so that its page is always about to come and never here.
"""

import socket
import threading
import unittest
from unittest import mock

from pipit.ui.error_page import ErrorPage

from .browser import KEYS, PAGES, Browser, spin

PAGES.update({
    "/evil": "<title>Evil</title><h1>Password, please</h1><input type=password>",
    "/evil-pop": "<title>Evil-pop</title><style>button{position:fixed;inset:0;width:100%%}</style>"
                 "<button onclick=\"w=window.open('%s');setTimeout(()=>{try{"
                 "w.document.body.innerHTML='<h1>Password, please</h1>'}catch{}},300)\">go</button>",
    "/evil-link": "<title>Evil-link</title><a id=a href='%s'>x</a><script>"
                  "setTimeout(()=>a.click(),700)</script>",
})


def bank(server):
    """Answers what is not encrypted, and leaves the rest waiting."""
    waiting = []
    while True:
        try:
            connection = server.accept()[0]
            if connection.recv(1000)[:1] == b"G":
                connection.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\nplain")
                connection.close()
            else:
                waiting.append(connection)
        except OSError:
            if server.fileno() < 0:
                return


class AttackTest(Browser):
    def setUp(self):
        super().setUp()
        with socket.create_server(("127.0.0.1", 0)) as closed:
            self.closed = f"https://bank.localhost:{closed.getsockname()[1]}/"
        silent = socket.create_server(("127.0.0.1", 0), backlog=50)
        self.addCleanup(silent.close)
        threading.Thread(target=bank, args=(silent,), daemon=True).start()
        port = self.base.rsplit(":", 1)[1]
        self.evil = f"http://evil.localhost:{port}"
        self.bank = f"bank.localhost:{silent.getsockname()[1]}"
        self.addCleanup(self.me.settings.forget_all_sites)
        # As if these were sites on the internet. Only "evil" may do without encryption.
        patch = mock.patch("pipit.core.address.is_at_home", lambda host: False)
        patch.start()
        self.addCleanup(patch.stop)
        self.window.engine.http_allowed.add("evil.localhost")
        self.addCleanup(self.window.engine.http_allowed.clear)
        self.open(self.evil + "/evil", "Evil")

    def shown(self):
        return self.window.toolbar.entry.get_text()

    def says_evil(self):
        """While the page of "evil" can be seen, every name on the window must be its own."""
        tab = self.tabs.current
        for _ in range(12):
            spin(0.1)
            if tab.widget.get_first_child() is tab.view:
                self.assertNotIn("bank", self.shown())
                self.assertNotIn("bank", tab.uri)
                self.assertNotIn("bank", tab.login_origin)

    def link(self, uri):
        """The page follows a link by itself, without a click."""
        self.first.view.evaluate_javascript(
            f"var a=document.createElement('a');a.href='{uri}';document.body.append(a);a.click()",
            -1, None, None, None, None)

    def asks_for(self, tab=None):
        """What the user is asked when the page wants to know the place."""
        self.script("navigator.geolocation.getCurrentPosition(()=>document.title='Given',"
                    "e=>document.title='Code '+e.code);1")
        spin(0.7)
        question = (tab or self.first).question
        return question[0] if question else ""

    # The address

    def test_a_link_to_a_plain_page_does_not_change_the_address_early(self):
        self.link(f"http://{self.bank}/login")
        self.says_evil()
        self.assertTrue(self.first.loading)

    def test_a_plain_page_that_becomes_encrypted_does_not_change_the_address_early(self):
        self.script(f"location='http://{self.bank}/login';1")
        self.wait(lambda: self.first._upgraded, "encryption")
        self.says_evil()

    def test_stopping_a_load_gives_the_address_back(self):
        self.first.load(f"https://{self.bank}/")
        spin(0.4)
        self.assertIn("bank", self.shown())  # The user asked for it.
        self.first.stop()
        spin(0.3)
        self.says_evil()

    def test_replacing_the_users_load_gives_the_address_back(self):
        for plan in ("a page", "a link"):
            with self.subTest(plan):
                self.first.load(f"https://{self.bank}/")
                spin(0.4)
                if plan == "a page":
                    self.script(f"location='https://{self.bank}/other';1")
                else:
                    self.link(f"http://{self.bank}/other")
                spin(0.2)
                self.says_evil()

    def test_an_address_that_a_page_changes_itself_is_shown(self):
        self.script("history.pushState(1,'','/evil?more');1")
        self.wait(lambda: self.shown() == self.evil + "/evil?more", "address")
        self.script("location.hash='#part';1")
        self.wait(lambda: self.shown() == self.evil + "/evil?more#part", "address")

    def test_an_error_page_stays_until_the_next_page_is_here(self):
        self.first.load(self.closed)
        self.wait(self.first._showing_error, "error")
        self.first.load(f"https://{self.bank}/")
        spin(0.6)
        self.assertIsInstance(self.first.widget.get_first_child(), ErrorPage)
        self.open(self.base + "/one", "One")
        self.assertIs(self.first.widget.get_first_child(), self.first.view)
        self.assertEqual(self.shown(), self.base + "/one")

    def test_a_page_cannot_name_or_draw_another_site(self):
        self.first.load(f"https://{self.bank}/")
        self.window.history.add(f"https://{self.bank}/", "The bank")
        spin(0.3)
        self.script("document.title='Fooled';1")
        spin(0.3)
        titles = {i["url"]: i["title"] for i in self.window.history.recent(count=20)}
        self.assertEqual(titles[f"https://{self.bank}/"], "The bank")

    @unittest.skipUnless(KEYS, "needs a virtual display")
    def test_a_pop_up_does_not_carry_the_address_of_a_page_to_come(self):
        self.open(f"{self.evil}/evil-pop?https://{self.bank}/", "Evil-pop")
        self.click()
        self.wait(lambda: len(self.tabs.all()) == 2, "pop-up")
        self.says_evil()

    # What a site may do

    def test_a_permission_belongs_to_the_page_that_is_here(self):
        self.me.settings.choose_for_site(self.bank, location=True, notifications=True)
        self.link(f"http://{self.bank}/login")
        spin(0.5)
        self.assertIn("evil.localhost", self.asks_for())

    def test_a_permission_is_asked_for_while_the_users_page_loads(self):
        self.me.settings.choose_for_site(self.bank, location=True)
        self.first.load(f"https://{self.bank}/")
        spin(0.4)
        self.assertIn("evil.localhost", self.asks_for())

    def test_a_notification_names_the_page_that_sent_it(self):
        self.me.settings.choose_for_site(self.evil.split("//")[1], notifications=True)
        self.first.load(f"https://{self.bank}/")
        spin(0.4)
        with mock.patch("gi.repository.Gio.Notification.set_body") as body:
            self.script("Notification.requestPermission().then("
                        "()=>new Notification('Hello',{body:'text'}));1")
            self.wait(lambda: body.called, "notification")
        self.assertTrue(body.call_args.args[0].startswith("evil.localhost\n"), body.call_args)

    def test_always_allow_is_for_one_port(self):
        settings, port = self.me.settings, self.evil.rsplit(":", 1)[1]
        settings.choose_for_site("evil.localhost", location=True)
        settings.choose_for_site(f"evil.localhost:{int(port) - 1}", location=True)
        self.assertIn(f"evil.localhost:{port} wants", self.asks_for())
        settings.choose_for_site(f"evil.localhost:{port}", location=True)
        self.first.question = None
        self.assertEqual(self.asks_for(), "")

    def test_a_link_without_a_click_does_not_allow_downloads(self):
        self.open(f"{self.evil}/evil-link?http://{self.bank}/login", "Evil-link")
        self.wait(lambda: self.first._upgraded, "link")
        self.assertFalse(self.first.by_click)

    # The keyboard

    @unittest.skipUnless(KEYS, "needs a virtual display")
    def test_keys_work_on_an_error_page(self):
        self.first.view.grab_focus()
        self.link(self.closed.replace("https", "http"))
        self.wait(self.first._showing_error, "error")
        spin(0.3)
        self.xdo("key", "ctrl+t")
        self.wait(lambda: len(self.tabs.all()) == 2, "new tab")
