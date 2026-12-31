"""Staying signed in, in the real browser. Run with tests/run.sh."""

import gc
import json
import os
import signal
import subprocess

from pipit.web import engine, tab_storage

from .browser import PAGES, PROFILE, Browser, cookies, spin

PAGES.update({
    "/own-in": "<title>Own-in</title><script>localStorage.login=1;"
               "indexedDB.open('db').onupgradeneeded=e=>e.target.result.createObjectStore('s')"
               "</script>",
    "/own": "<title>Out</title><script>if(localStorage.login)indexedDB.databases().then("
            "found=>document.title=found.length?'In':'Half')</script>",
    "/tab": "<title>Out</title><script>if(sessionStorage.login)document.title='In'</script>",
    "/tab-in": "<title>Tab-in</title><script>sessionStorage.login='\\u2028\"<'+'/script>'</script>",
    "/allow": "<title>Allow</title><script>location='%s'</script>",
    "/oauth/allow": "<title>Allow</title><script>location='%s'</script>",
    "/logout": "<title>Logout</title><script>location='%s'</script>",
    "/pop": "<title>Pop</title><script>open('%s')</script>",
    "/done": "<title>Done</title><script>close()</script>",
    "/oauth/done": "<title>Done</title><script>close()</script>",
})
FILE = PROFILE / "data" / "pipit" / "kept-cookies.json"
STORAGE = PROFILE / "data" / "pipit" / "webkit" / "storage"


class LoginTest(Browser):
    def setUp(self):
        super().setUp()
        port = self.base.rsplit(":", 1)[1]
        self.shop, self.other, self.provider = (
            f"http://{name}.localhost:{port}" for name in ("shop", "other", "accounts.big"))
        self.addCleanup(self.reopen)
        self.addCleanup(self.me.settings.__setitem__, "stay_signed_in", False)
        self.addCleanup(self.me.settings.forget_all_sites)

    def reopen(self):
        """As after starting Pipit again, also while logins stay."""
        self.app.front.close()
        self.wait(lambda: not self.me.windows, "end")
        if self.me._engine:
            self.me._engine.end()
            self.me._engine = None
        spin(0.3)
        gc.collect()
        self.wait(lambda: self.me._data not in engine._in_use, "old engine to go")
        self.app.open_window(self.me)

    @property
    def tab(self):
        return self.app.front.tabs.current

    def sees(self, uri, titles):
        """Open a page that says by its title whether one is signed in."""
        self.tab.load(uri)
        self.wait(lambda: self.tab.title in titles and not self.tab.loading, uri)
        spin(0.2)
        return self.tab.title

    def sent(self, site):
        """The cookies that a site gets."""
        self.open(site + "/one", "One", self.tab)
        return dict(cookies)["/one"]

    def stay(self, site):
        self.open(site + "/two", "Two", self.tab)
        self.app.front._actions["stay-signed-in"].activate(None)

    def asked(self):
        bar = self.app.front._stay_bar
        return bar._domain if bar.get_visible() else ""

    def answer(self, text):
        self.button(self.app.front._stay_bar, text).emit("clicked")

    def crash_network(self):
        found = subprocess.run(["pgrep", "-P", str(os.getpid()), "WebKitNetwork"],
                               capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(len(found), 1)
        os.kill(int(found[0]), signal.SIGKILL)
        spin(0.7)

    # Between two starts

    def test_a_chosen_site_keeps_all_of_its_login(self):
        for site in (self.shop, self.other):
            self.open(site + "/own-in", "Own-in")
            self.open(site + "/login-cookie", "Login-cookie")
            self.assertEqual(self.sees(site + "/own", ("In", "Half")), "In")
        self.stay(self.shop)
        spin(1)
        for _ in range(2):
            self.reopen()
            self.assertEqual(len(list(STORAGE.glob("*/*/origin"))), 1)  # Only the shop's
            self.assertIn("session=me", self.sent(self.shop))
            self.assertEqual(self.sees(self.shop + "/own", ("In", "Out", "Half")), "In")
            self.assertEqual(self.sent(self.other), "")
            self.assertEqual(self.sees(self.other + "/own", ("In", "Out", "Half")), "Out")
        self.me.settings.stay_signed_in_on("shop.localhost", False)
        self.reopen()
        self.assertEqual([f for f in STORAGE.rglob("*") if f.is_file()], [])
        self.assertEqual(self.sees(self.shop + "/own", ("In", "Out", "Half")), "Out")

    def test_a_window_opened_soon_after_is_not_a_temporary_one(self):
        for seconds in (0, 0.3):
            self.open("/one", tab=self.tab)
            self.app.front.close()
            self.wait(lambda: not self.me.windows, "end")
            spin(seconds)
            self.app.open_window(self.me)
            self.assertFalse(self.app.front.engine.session.is_ephemeral())

    def test_everywhere(self):
        """As in other browsers: a login that a site ends with the browser does end."""
        self.me.settings["stay_signed_in"] = True
        for site in (self.shop, self.other):
            self.open(site + "/own-in", "Own-in")
            self.open(site + "/login-cookie", "Login-cookie")
        self.me.settings.stay_signed_in_on("shop.localhost", True)  # Chosen: all of it stays.
        for _ in range(3):  # At first the cookies are kept by Pipit, then by WebKit.
            self.reopen()
            self.assertEqual(self.sees(self.other + "/own", ("In", "Out", "Half")), "In")
            self.assertEqual(self.sent(self.other), "long=lasting")
            self.assertEqual(sorted(self.sent(self.shop).split("; ")),
                             ["long=lasting", "session=me"])
        for file in PROFILE.glob("data/pipit/*cookies*"):
            self.assertEqual(file.stat().st_mode & 0o777, 0o600, file)
        self.assertEqual({item["name"] for item in json.loads(FILE.read_text())["data"]},
                         {"session"})
        self.addCleanup(self.me.settings.__setitem__, "restore_tabs", False)
        self.me.settings["restore_tabs"] = True
        self.open(self.other + "/login-cookie", "Login-cookie", self.tab)
        self.reopen()
        self.assertIn("session=me", self.sent(self.other))
        self.me.settings["restore_tabs"] = False

        self.me.settings["stay_signed_in"] = False
        self.reopen()
        self.assertEqual(self.sent(self.other), "")
        self.assertIn("long=lasting", self.sent(self.shop))

    # A crash of the process that knows the cookies

    def test_kept_logins_survive_a_crash(self):
        self.open(self.shop + "/login-cookie", "Login-cookie")
        self.stay(self.shop)
        self.wait(lambda: FILE.exists() and "session" in FILE.read_text(), "the file")
        for _ in range(2):
            self.crash_network()
            self.assertIn("session=me", self.sent(self.shop))
        self.crash_network()  # And this time Pipit closes before anything else.
        self.reopen()
        self.assertIn("session=me", self.sent(self.shop))

        self.crash_network()
        self.tab.view.evaluate_javascript("document.cookie='late=1;max-age=999'", -1, None, None,
                                          None, None)  # WebKit does not report this one.
        spin(0.3)
        self.reopen()
        self.assertIn("late=1", self.sent(self.shop))

    def test_a_crash_while_staying_everywhere(self):
        self.me.settings["stay_signed_in"] = True
        self.reopen()
        self.open(self.shop + "/login-cookie", "Login-cookie", self.tab)
        spin(1)
        self.crash_network()
        self.assertIn("long=lasting", self.sent(self.shop))
        self.reopen()
        self.assertIn("long=lasting", self.sent(self.shop))

    def test_deleted_logins_do_not_come_back(self):
        self.open(self.shop + "/login-cookie", "Login-cookie")
        self.stay(self.shop)
        self.wait(lambda: FILE.exists() and "session" in FILE.read_text(), "the file")
        done = []
        self.app.front.engine.forget_site("shop.localhost", done.append)
        self.wait(lambda: done, "deleting")
        self.reopen()
        self.assertEqual(self.sent(self.shop), "")

    # Asking after signing in through another site

    def test_asks_after_the_way_back(self):
        start = f"{self.shop}/allow?{self.provider}/allow?{self.shop}/done-with-it"
        PAGES["/done-with-it"] = "<title>Welcome</title>"
        self.open(start, "Welcome")
        self.assertEqual(self.asked(), "shop.localhost")
        self.answer("Stay signed in")
        self.assertEqual(self.asked(), "")
        self.assertIn("shop.localhost", self.me.settings.signed_in_sites)

        # Through two others, and the first one is known by its address only
        self.open(f"{self.other}/allow?{self.base}/oauth/allow?{self.provider}/allow?"
                  f"{self.base}/oauth/allow?{self.other}/done-with-it", "Welcome")
        self.assertEqual(self.asked(), "other.localhost")
        self.window.signed_in("www.google.com")
        self.assertEqual(self.asked(), "google.com")
        self.answer("Sign out when I close")
        self.assertEqual(self.asked(), "other.localhost")  # It was not forgotten.
        self.answer("Sign out when I close")
        self.assertEqual(self.asked(), "")
        self.window.signed_in("www.youtube.com")  # The same login as Google's
        self.assertEqual(self.asked(), "")

    def test_does_not_ask_after_signing_out(self):
        PAGES["/done-with-it"] = "<title>Welcome</title>"
        self.open(f"{self.shop}/allow?{self.provider}/logout?{self.shop}/done-with-it", "Welcome")
        self.assertEqual(self.asked(), "")
        self.open(f"{self.shop}/allow?{self.other}/allow?{self.shop}/done-with-it", "Welcome")
        self.assertEqual(self.asked(), "")  # Only another page

    def test_asks_after_a_pop_up(self):
        self.me.settings.choose_for_site("shop.localhost", popups=True)
        self.first.load(f"{self.shop}/pop?{self.other}/done")
        self.wait(lambda: self.first.title == "Pop" and len(self.tabs.all()) == 1
                  and self.first.view.get_title() == "Pop", "a pop-up that has nothing to do with it")
        spin(1.5)
        self.assertEqual(self.asked(), "")
        self.first.load(f"{self.shop}/pop?{self.provider}/allow?{self.provider}/done")
        self.wait(self.asked, "the question")
        self.assertEqual(self.asked(), "shop.localhost")
        self.wait(lambda: self.tabs.all() == [self.first], "the pop-up to close")

    # A tab that sleeps

    def test_a_login_for_one_tab_survives_its_sleep(self):
        tab = self.open(self.shop + "/tab-in", "Tab-in")
        self.assertEqual(self.sees(self.shop + "/tab", ("In", "Out")), "In")
        self.window.open_tab()
        for _ in range(2):
            tab.suspend()
            self.assertEqual(tab.state, "suspended")
            self.wait(lambda: tab._kept_for_tab, "what the page kept")
            tab.wake()
            self.wait(lambda: tab.view.get_title() == "In" and not tab.loading, "In")
            spin(0.3)
        self.assertEqual(tab._kept_for_tab, "")

        self.tabs.show(tab)
        self.assertEqual(self.script("const was=sessionStorage.login;sessionStorage.clear();was"),
                         "\u2028\"</script>")
        self.assertEqual(self.sees(self.shop + "/tab", ("In", "Out")), "Out")  # Signed out there
        tab.suspend()
        tab.wake()  # Before the page could answer
        self.wait(lambda: tab.view.get_title() == "Out" and not tab.loading, "the page")

    def test_another_site_does_not_get_it(self):
        tab = self.open(self.shop + "/tab-in", "Tab-in")
        tab.suspend()
        self.wait(lambda: tab._kept_for_tab, "what the page kept")
        kept = tab._kept_for_tab
        tab.sleep_at(self.other + "/tab", "Elsewhere")
        tab._kept_for_tab = kept
        tab.wake()
        self.wait(lambda: tab.view.get_title() == "Out" and not tab.loading, "the page")

    def test_a_page_with_too_much_or_too_busy_sleeps_anyway(self):
        tab = self.open("/two")
        for code in (f"sessionStorage.x='x'.repeat({tab_storage.MOST})", "for(;;);"):
            tab.view.evaluate_javascript(code, -1, None, None, None, None)
            spin(0.3)
            tab.suspend()
            spin(tab_storage.SECONDS + 0.5)
            self.assertEqual((tab.state, tab._kept_for_tab), ("suspended", ""))
            tab.wake()
            self.wait(lambda: tab.view.get_title() == "Two" and not tab.loading, "Two")

    # The question for those who had Pipit before

    def test_asks_once_whether_to_stay_everywhere(self):
        self.me.settings.asks_about_logins = True
        self.window.refresh()
        self.assertIn("keep you signed in", self.message())
        private = self.app.open_window(self.me, private=True)
        spin(0.2)
        self.assertFalse(private.notice.get_visible())
        private.close()
        spin(0.8)  # The buttons wait until they can have been read.
        self.button(self.window.notice, "Stay signed in").emit("clicked")
        self.assertTrue(self.me.settings["stay_signed_in"])
        self.assertEqual(self.message(), "")
        self.assertFalse(self.me.settings.asks_about_logins)
