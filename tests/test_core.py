import json
import os
import re
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipit.core import (address, blockrules, bookmark_file, filenames, filterlist, logins, memory,
                       old_name, other_browsers, paths, policy, storage)
from pipit.core.bookmarks import Bookmarks, tree
from pipit.core.history import History
from pipit.core.icons import Icons
from pipit.core.profiles import Profiles
from pipit.core.settings import CUSTOM, Settings
from pipit.web import graphics
from tools import count_users

SEARCH = "https://s.example/?q={query}"


class OldNameTest(unittest.TestCase):
    def test_data_moves_once(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": f"{home}/c",
                                              "XDG_DATA_HOME": f"{home}/d"}):
                (home / "c/lite").mkdir(parents=True)
                (home / "d/lite").mkdir(parents=True)
                (home / "c/lite/settings.json").write_text("mine")
                (home / "d/lite/bookmarks.json").write_text("mine")
                (home / "d/lite/other").write_text("not ours")
                old_name.move()
                self.assertEqual((home / "c/pipit/settings.json").read_text(), "mine")
                self.assertEqual((home / "d/pipit/bookmarks.json").read_text(), "mine")
                self.assertFalse((home / "c/lite").exists())
                self.assertEqual([p.name for p in (home / "d/lite").iterdir()], ["other"])
                (home / "c/lite").mkdir()
                (home / "c/lite/settings.json").write_text("newer")
                old_name.move()
                self.assertEqual((home / "c/pipit/settings.json").read_text(), "mine")


class LoginsTest(unittest.TestCase):
    def test_origin(self):
        for uri, expected in {
            "https://Example.com/login?x=1": "https://example.com",
            "https://example.com:443/": "https://example.com",
            "https://example.com:8443/": "https://example.com:8443",
            "https://user:pw@example.com/": "https://example.com",
            "https://example.com.evil.net/": "https://example.com.evil.net",
            "https://bücher.de/": "https://xn--bcher-kva.de",
            "http://localhost:3000/a": "http://localhost:3000",
            "http://example.com/": "", "http://192.168.1.1/": "", "file:///etc/passwd": "",
            "about:blank": "", "": "", "https://": "", "https://a:bad/": "",
        }.items():
            self.assertEqual(logins.origin_of(uri), expected, uri)

    def test_new_password(self):
        made = {logins.new_password() for _ in range(200)}
        self.assertEqual(len(made), 200)
        for password in made:
            self.assertEqual(len(password), 20)
            for kind in ("[a-z]", "[A-Z]", "[0-9]", "[^a-zA-Z0-9]"):
                self.assertRegex(password, kind)

    def test_exports(self):
        chrome = ('name,url,username,password,note\r\nA,https://a.com/login,me,"p,""w\n2",\r\n'
                  "B,http://b.com/,you,x,\r\nC,android://x@app/,z,y,\r\nD,https://d.com,e,,\r\n")
        found, skipped = logins.read_export(chrome)
        self.assertEqual(found, {("https://a.com", "me"): 'p,"w\n2', ("https://b.com", "you"): "x"})
        self.assertEqual(skipped, 2)
        firefox = ('\ufeff"url","username","password","httpRealm","guid"\n'
                   '"https://a.com","","pässword",,"{1}"\n')
        self.assertEqual(logins.read_export(firefox), ({("https://a.com", ""): "pässword"}, 0))
        for text in ("", "hello", "a,b\n1,2", "url,username\nx,y"):
            with self.assertRaises(ValueError):
                logins.read_export(text)


class OtherBrowsersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        old = os.environ.get("XDG_CACHE_HOME")
        os.environ["XDG_CACHE_HOME"] = str(self.home / "cache")
        self.addCleanup(lambda: os.environ.pop("XDG_CACHE_HOME") if old is None
                        else os.environ.__setitem__("XDG_CACHE_HOME", old))

    def database(self, path, *statements):
        path.parent.mkdir(parents=True, exist_ok=True)
        database = sqlite3.connect(path)
        for statement in statements:
            database.execute(statement)
        database.commit()
        self.addCleanup(database.close)
        return database

    def test_chrome(self):
        profile = self.home / ".config/google-chrome/Default"
        database = self.database(
            profile / "History",
            "CREATE TABLE urls (url, title, last_visit_time, hidden)",
            "INSERT INTO urls VALUES ('https://a.com/', 'A', 13344473600000000, 0)",
            "INSERT INTO urls VALUES ('https://hidden.com/', '', 13344473600000000, 1)")
        database.execute("PRAGMA locking_mode = EXCLUSIVE")  # As a running Chrome does.
        database.execute("BEGIN EXCLUSIVE")
        (profile / "Bookmarks").write_text(json.dumps({"roots": {"bookmark_bar": {
            "type": "folder", "children": [
                {"type": "url", "name": "B", "url": "https://b.com/"},
                {"type": "folder", "name": "Work", "children": [
                    {"type": "url", "name": "", "url": "https://c.com/"},
                    {"type": "url", "name": "X", "url": "javascript:alert(1)"}]}]},
            "other": {"type": "folder", "children": [
                {"type": "url", "name": "D", "url": "https://d.com/"}]}}}))
        found = other_browsers.find(self.home)
        self.assertEqual([p.name for p in found], ["Chrome"])
        bookmarks, history = other_browsers.read(found[0])
        self.assertEqual(bookmarks, [
            {"url": "https://b.com/", "title": "B", "folder": []},
            {"url": "https://c.com/", "title": "https://c.com/", "folder": ["Work"]},
            {"url": "https://d.com/", "title": "D", "folder": ["Other bookmarks"]}])
        self.assertEqual(history, [{"url": "https://a.com/", "title": "A", "time": 1700000000}])
        self.database(
            profile / "Favicons", "CREATE TABLE icon_mapping (page_url, icon_id)",
            "CREATE TABLE favicon_bitmaps (icon_id, image_data, width)",
            "INSERT INTO icon_mapping VALUES ('https://b.com/x', 1), ('https://secret.com/', 2)",
            "INSERT INTO favicon_bitmaps VALUES (1, x'01', 16), (1, x'02', 32), (2, x'03', 32)")
        self.assertEqual(other_browsers.icons(found[0], ["https://b.com/", "https://c.com/"]),
                         {"https://b.com/x": b"\x02"})
        self.assertEqual(list((self.home / "cache/pipit").iterdir()), [])  # No copy left.

    def test_firefox(self):
        profile = self.home / "snap/firefox/common/.mozilla/firefox/abc.default"
        self.database(
            profile / "places.sqlite", "PRAGMA journal_mode = WAL",
            "CREATE TABLE moz_places (id, url, title, last_visit_date, hidden)",
            "CREATE TABLE moz_bookmarks (id, type, fk, parent, position, title, guid)",
            "INSERT INTO moz_places VALUES (1, 'https://a.com/', NULL, 1700000000000000, 0)",
            "INSERT INTO moz_places VALUES (2, 'place:sort=8', 'x', NULL, 0)",
            "INSERT INTO moz_bookmarks VALUES (1, 2, NULL, 0, 0, '', 'root________'),"
            "(2, 2, NULL, 1, 0, 'menu', 'menu________'), (3, 2, NULL, 1, 1, '', 'toolbar_____'),"
            "(4, 2, NULL, 1, 2, 'tags', 'tags________'), (5, 2, NULL, 3, 0, 'Work', 'x'),"
            "(6, 1, 1, 5, 0, 'A', 'y'), (7, 1, 1, 4, 0, NULL, 'z'), (8, 1, 2, 2, 0, 'Recent', 'q')")
        found = other_browsers.find(self.home)
        self.assertEqual([p.name for p in found], ["Firefox"])
        self.assertEqual(other_browsers.read(found[0]), (
            [{"url": "https://a.com/", "title": "A", "folder": ["Work"]}],
            [{"url": "https://a.com/", "title": "https://a.com/", "time": 1700000000}]))
        self.assertEqual(other_browsers.icons(found[0], ["https://a.com/"]), {})  # No file
        self.database(
            profile / "favicons.sqlite", "CREATE TABLE moz_icons (id, data, width)",
            "CREATE TABLE moz_pages_w_icons (id, page_url)",
            "CREATE TABLE moz_icons_to_pages (page_id, icon_id)",
            "INSERT INTO moz_icons VALUES (7, x'09', 32)",
            "INSERT INTO moz_pages_w_icons VALUES (3, 'https://a.com/')",
            "INSERT INTO moz_icons_to_pages VALUES (3, 7)")
        self.assertEqual(other_browsers.icons(found[0], ["https://a.com/"]),
                         {"https://a.com/": b"\x09"})

    def test_merged_history_keeps_order(self):
        history = History(self.home / "h.json")
        history.add("https://now.com/", "Now")
        added = history.add_all([
            {"url": "https://old.com/", "title": "Old", "time": 5},
            {"url": "https://now.com/", "title": "Older", "time": 6},
            {"url": "https://me:secret@x.com/", "title": "X", "time": 7}])
        self.assertEqual(added, 1)
        self.assertEqual([i["title"] for i in History(self.home / "h.json").recent()],
                         ["Now", "Old"])


class AddressTest(unittest.TestCase):
    def check(self, text, expected):
        self.assertEqual(address.resolve(text, SEARCH), expected, text)

    def test_urls(self):
        for text, expected in {
            "https://example.com": "https://example.com",
            "HTTP://example.com/a b": "HTTP://example.com/a%20b",
            "example.com/path": "https://example.com/path",
            " example.com ": "https://example.com",
            "example.com?a=1": "https://example.com?a=1",
            "bücher.de": "https://bücher.de",
            "localhost:3000": "http://localhost:3000",
            "localhost": "http://localhost",
            "127.0.0.1:8000": "http://127.0.0.1:8000",
            "[::1]:8000/x": "http://[::1]:8000/x",
            "printer.local": "http://printer.local",
            "myserver:8080": "http://myserver:8080",
            "file:///home/x": "file:///home/x",
            "about:blank": "about:blank",
            "/etc/hostname": "file:///etc/hostname",
        }.items():
            self.check(text, expected)

    def test_searches(self):
        for text, query in {
            "python": "python",
            "python gtk tutorial": "python+gtk+tutorial",
            "what is example.com": "what+is+example.com",
            "3.14": "3.14",
            "a & b": "a+%26+b",
            "me@example.com": "me%40example.com",
            "javascript:alert(1)": "javascript%3Aalert%281%29",
            "data:text/html,hi": "data%3Atext%2Fhtml%2Chi",
            "local": "local",
        }.items():
            self.check(text, "https://s.example/?q=" + query)

    def test_empty(self):
        self.check("   ", "")

    def test_insecure(self):
        self.assertTrue(address.is_insecure("http://example.com"))
        self.assertFalse(address.is_insecure("https://example.com"))
        self.assertFalse(address.is_insecure("http://localhost:3000"))

    def test_encryption(self):
        for uri in ("http://example.com/", "http://8.8.8.8/"):
            self.assertTrue(address.needs_encryption(uri), uri)
        for uri in ("https://example.com/", "http://192.168.1.1/", "http://nas/",
                    "http://a.local/", "http://127.0.0.1:1/"):
            self.assertFalse(address.needs_encryption(uri), uri)
        self.assertEqual(address.encrypted("http://a.com:80/x?y=1#z"), "https://a.com/x?y=1#z")


class PlaceTest(unittest.TestCase):
    def test_places(self):
        for uri, place, host in (
                ("https://a.org/x", "a.org", "a.org"), ("https://a.org:443/", "a.org", "a.org"),
                ("https://a.org:8443/", "a.org:8443", "a.org"), ("http://a.org/", "a.org:80", "a.org"),
                ("https://[::1]/", "::1", "::1"), ("http://[::1]:81/", "[::1]:81", "::1"),
                ("blob:https://a.org/1", "a.org", "a.org"), ("https://a.org:99999/", "", ""),
                ("file:///a", "", ""), ("about:blank", "", ""), ("", "", "")):
            self.assertEqual(address.place_of(uri), place, uri)
            self.assertEqual(address.host_in(place), host, uri)

    def test_same_site(self):
        for one, other, same in (
                ("https://a.org/1", "https://a.org/2#x", True), ("about:blank", "about:blank", True),
                ("https://a.org/", "http://a.org/", False), ("https://a.org/", "", False),
                ("https://a.org/", "https://a.org:1/", False), ("data:1", "data:2", False),
                ("https://a.org/", "https://b.org/", False), ("https://[a", "https://b", False)):
            self.assertIs(address.same_site(one, other), same, (one, other))


class FileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)


class StorageTest(FileTest):
    def test_round_trip_is_private_and_versioned(self):
        path = self.dir / "new" / "a.json"
        self.assertTrue(storage.save(path, ["é"]))
        self.assertEqual(storage.load(path, []), ["é"])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(json.loads(path.read_text())["version"], 1)
        self.assertEqual(os.listdir(path.parent), ["a.json"])

    def test_damaged_file_is_kept(self):
        for content in ("{oops", "[]", '{"version": 1, "data": {}}'):
            path = self.dir / "a.json"
            path.write_text(content)
            self.assertEqual(storage.load(path, []), [])
            self.assertEqual((self.dir / "a.json.bak").read_text(), content)

    def test_failed_save_reports_false(self):
        (self.dir / "file").write_text("")
        self.assertFalse(storage.save(self.dir / "file" / "a.json", []))


class GraphicsTest(FileTest):
    AMD, NVIDIA = {"a": "amdgpu"}, {"n": "nvidia"}

    def applied(self, wanted, chips, main, session="wayland", **values):
        values |= {"XDG_SESSION_TYPE": session}
        with mock.patch.multiple(graphics, _chips=lambda: chips, _main_chip=lambda: main,
                                 _added=[], _MESA=__file__, saves_memory=False), \
                mock.patch.dict(os.environ, values, clear=True):
            graphics.apply(wanted)
            return graphics.saves_memory, dict(os.environ), graphics.added_variables()

    def test_the_chip_paints_where_that_is_safe(self):
        both = self.AMD | self.NVIDIA
        for wanted, chips, main, session, saves in (
                ("auto", self.AMD, "amdgpu", "x11", False),
                ("auto", both, "amdgpu", "wayland", False),
                ("auto", both, "amdgpu", "x11", True),
                ("auto", both, "nvidia", "wayland", True),
                ("auto", self.NVIDIA, "nvidia", "wayland", True),
                ("auto", {}, None, "wayland", True),
                ("smooth", self.NVIDIA, "nvidia", "wayland", False),
                ("least", self.AMD, "amdgpu", "wayland", True)):
            with self.subTest(wanted=wanted, chips=chips, main=main, session=session):
                found, values, _ = self.applied(wanted, chips, main, session)
                self.assertEqual(found, saves)
                self.assertEqual("GSK_RENDERER" in values, saves)
                # Without OpenGL, WebKit crashes on YouTube.
                self.assertNotIn("gl", values["GDK_DISABLE"].split(","))
                self.assertNotIn("WEBKIT_DISABLE_DMABUF_RENDERER", values)
        self.assertNotIn(graphics._DRIVERS, self.applied("smooth", both, "nvidia")[1])

    def test_values_of_the_user_win_and_are_passed_on(self):
        _, values, added = self.applied("least", self.AMD, "amdgpu", GSK_RENDERER="ngl")
        self.assertEqual(values["GSK_RENDERER"], "ngl")
        self.assertNotIn("GSK_RENDERER", added)
        self.assertIn("GDK_DISABLE", added)

    def test_nothing_stays_from_an_older_version_after_its_restart(self):
        old = graphics._UNTIL_2_0_2 | {"GSK_RENDERER": "cairo", graphics._DRIVERS: graphics._MESA}
        with mock.patch.dict(os.environ, old | {"HOME": "/x", "GDK_SCALE": "2"}, clear=True):
            graphics.forget_last_run()
            self.assertEqual(dict(os.environ), {"HOME": "/x", "GDK_SCALE": "2"})
        with mock.patch.dict(os.environ, {"GSK_RENDERER": "ngl"}, clear=True):
            graphics.forget_last_run()
            self.assertEqual(os.environ["GSK_RENDERER"], "ngl")

    def test_old_setting(self):
        for old, new in ((True, "auto"), (False, "smooth"), (None, "auto")):
            path = self.dir / "old.json"
            storage.save(path, {} if old is None else {"low_memory_graphics": old})
            self.assertEqual(Settings(path)["graphics"], new)


class SettingsTest(FileTest):
    def test_saved_and_validated(self):
        path = self.dir / "s.json"
        settings = Settings(path)
        settings["search_engine"] = "Google"
        settings["keywords"] = {"x": "https://x.example/%s"}
        settings.choose_for_site("a.com", javascript=False, zoom=125, camera=True)
        settings.choose_for_site("a.com", camera=None)
        settings.choose_for_site("b.com", popups=True)
        settings.forget_site("b.com")
        again = Settings(path)
        self.assertIn("google", again.search_url)
        self.assertEqual(again["keywords"], {"x": "https://x.example/%s"})
        self.assertEqual(again.sites(), {"a.com": {"javascript": False, "zoom": 125}})
        storage.save(path, {"search_engine": "Nope", "suspend_minutes": -5,
                            "block_ads": "yes", "sites": [1]})
        bad = Settings(path)
        self.assertEqual(bad["search_engine"], "DuckDuckGo")
        self.assertEqual(bad["suspend_minutes"], 1)
        self.assertIs(bad["block_ads"], True)
        storage.save(path, {"dark_theme": True, "accent": "Pink", "startup_pages": [1, "a"],
                            "sites": {"a.com": {"zoom": 9000, "camera": 1}}})
        old = Settings(path)  # From before version 2
        self.assertEqual((old["theme"], old["accent"], old["startup_pages"], old.sites()),
                         ("dark", "Lake", ["a"], {}))
        old["languages"].append("de")
        self.assertEqual(Settings(path)["languages"], [])

    def test_what_a_site_asks_for_is_allowed_for_one_port(self):
        settings = Settings(self.dir / "p.json")
        settings.choose_for_site("a.com", camera=True, location=False, sound=False)
        self.assertEqual(settings.site("a.com"),
                         {"camera": True, "location": False, "sound": False})
        self.assertEqual(settings.site("a.com:8443"), {"location": False, "sound": False})
        settings.choose_for_site("a.com:8443", camera=True, zoom=120)
        again = Settings(self.dir / "p.json")
        self.assertEqual(again.sites()["a.com:8443"], {"camera": True})
        self.assertEqual(again.site("a.com")["zoom"], 120)
        self.assertNotIn("camera", again.site("a.com:9"))
        again.choose_for_site("a.com:8443", camera=None)
        self.assertEqual(list(again.sites()), ["a.com"])
        again.choose_for_site("", camera=True)
        self.assertEqual(list(again.sites()), ["a.com"])

    def test_profiles_share_some_settings(self):
        first = Settings(self.dir / "first.json")
        other = Settings(self.dir / "other.json", first)
        other["theme"] = "dark"
        other["search_engine"] = "Bing"
        self.assertEqual(Settings(first.path)["theme"], "dark")
        self.assertEqual(first["search_engine"], "DuckDuckGo")
        self.assertEqual(other.private_copy()["theme"], "dark")

    def test_own_search_address(self):
        settings = Settings(self.dir / "s.json")
        settings["search_engine"] = CUSTOM
        self.assertIn("duckduckgo", settings.search_url)  # Nothing usable typed yet
        settings["custom_search"] = "http://plain.example/?q=%s"
        self.assertIn("duckduckgo", settings.search_url)
        settings["custom_search"] = "https://my.example/{x}?q=%s"
        self.assertEqual(address.search(" two  words ", settings.search_url),
                         "https://my.example/%7Bx%7D?q=two+words")

    def test_sites_to_stay_signed_in(self):
        settings = Settings(self.dir / "s.json")
        settings.stay_signed_in_on("a.com", True)
        settings.stay_signed_in_on("b.com", True)
        settings.stay_signed_in_on("b.com", False)
        self.assertEqual(Settings(settings.path).signed_in_sites, {"a.com"})
        settings.stay_signed_in_on("google.com", True)
        self.assertIn("youtube.com", settings.signed_in_sites)
        settings.stay_signed_in_on("google.com", False)
        self.assertEqual(settings.signed_in_sites, {"a.com"})

    def test_asking_to_stay_signed_in(self):
        settings = Settings(self.dir / "s.json")
        settings["stay_signed_in"] = False
        settings.stay_signed_in_on("a.com", True)
        settings.sign_out_of("b.com")
        again = Settings(settings.path)
        self.assertEqual([again.asks_to_stay(d) for d in ("a.com", "b.com", "c.com", "")],
                         [False, False, True, False])
        again["stay_signed_in"] = True
        self.assertFalse(again.asks_to_stay("c.com"))
        again.forget_all_sites()
        again["stay_signed_in"] = False
        self.assertTrue(again.asks_to_stay("b.com"))

    def test_staying_signed_in_is_the_default_but_nobody_is_changed(self):
        new = Settings(self.dir / "new.json")
        self.assertTrue(new["stay_signed_in"])
        self.assertFalse(new.asks_about_logins)
        new["home_button"] = True  # Writes the file
        self.assertFalse(Settings(new.path).asks_about_logins)

        old = self.dir / "old.json"
        storage.save(old, {"stay_signed_in": False})  # As version 2.0.0 wrote it
        settings = Settings(old)
        self.assertFalse(settings["stay_signed_in"])
        settings["home_button"] = True
        settings = Settings(old)
        self.assertTrue(settings.asks_about_logins)  # Until there is an answer
        settings["stay_signed_in"] = False
        settings = Settings(old)
        self.assertFalse(settings.asks_about_logins)
        self.assertFalse(settings["stay_signed_in"])

    def test_sites_that_sign_in_for_others(self):
        from pipit.core.logins import asks_another_site
        for uri in ("https://accounts.google.com/v3/signin/identifier?x=1",
                    "https://github.com/login/oauth/authorize?scope=user",
                    "https://www.facebook.com/v18.0/dialog/oauth?display=popup",
                    "https://x.com/i/authorize?response_type=code&client_id=abc",
                    "https://school.example/idp?SAMLRequest=abc"):
            self.assertTrue(asks_another_site(uri), uri)
        for uri in ("https://example.org/", "https://example.org/my_client_id=3", "", "http://[",
                    "https://accounts.google.com/Logout?continue=x",
                    "https://login.live.com/authorize?client_id=a&prompt=none"):
            self.assertFalse(asks_another_site(uri), uri)
        self.assertEqual(Settings.main_site("youtube.com"), "google.com")
        self.assertEqual(Settings.main_site("example.org"), "example.org")

    def test_sign_in_hosts(self):
        for host in ("accounts.google.com", "login.live.com", "login.microsoftonline.com"):
            self.assertTrue(logins.is_sign_in_host(host), host)
        for host in ("www.google.com", "id.me", "login.com", "", "accountsgoogle.com"):
            self.assertFalse(logins.is_sign_in_host(host), host)


class CountTest(unittest.TestCase):
    def test_totals_over_all_releases(self):
        def release(**counts):
            return {"assets": [{"name": name.replace("_", "-") + ending, "download_count": count}
                               for name, count in counts.items()
                               for ending in [".deb" if name == "pipit_browser" else ".json"]]}
        counts = count_users.totals([
            release(pipit_browser=5, check_new=3, check_day=9, other=50),
            release(pipit_browser=2, check_month=1)])
        self.assertEqual(counts, {"installer": 7, "new": 3, "month": 1, "day": 9})
        rows = count_users.add([{"date": "2027-01-01"}, {"date": "2027-01-02"}], "2027-01-02",
                               counts)
        self.assertEqual([r["date"] for r in rows], ["2027-01-01", "2027-01-02"])
        self.assertEqual(rows[-1]["new"], 3)
        midnight = 1798761600  # 2027-01-01
        self.assertEqual(count_users.day_of(midnight + 600), "2026-12-31")
        self.assertEqual(count_users.day_of(midnight + 80000), "2027-01-01")


class ProfilesTest(FileTest):
    def setUp(self):
        super().setUp()
        for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
            patch = mock.patch.dict(os.environ, {name: str(self.dir / name)})
            patch.start()
            self.addCleanup(patch.stop)

    def test_add_change_and_remove(self):
        profiles = Profiles()
        work = profiles.add(" My  work ", 8)
        self.assertEqual((work["name"], work["colour"]), ("My work", 2))
        self.assertTrue(profiles.problem("my WORK"))
        self.assertFalse(profiles.problem("my WORK", work["id"]))
        self.assertTrue(profiles.problem("  "))
        profiles.last = work["id"]
        profiles.change(work["id"], "Office", 1)
        profiles.change("", "Me", 3)
        again = Profiles()
        self.assertEqual([p["name"] for p in again.all()], ["Me", "Office"])
        self.assertEqual(again.last, work["id"])
        self.assertEqual(again.get(work["id"])["keyring"], work["keyring"])  # Not renamed

        folder = paths.ensure(paths.data_dir(work["id"]))
        self.assertEqual(folder.parent.parent, paths.data_dir())
        (folder / "bookmarks.json").write_text("x")
        again.remove("")
        again.remove(work["id"])
        self.assertEqual([p["name"] for p in again.all()], ["Me"])
        self.assertEqual(again.last, "")
        self.assertEqual(list(folder.iterdir()), [])  # The folder goes at the next start.
        (folder / "late.json").write_text("x")  # Written while it closed
        Profiles().sweep()
        self.assertFalse(folder.exists())

    def test_a_damaged_list_cannot_point_elsewhere(self):
        storage.save(paths.config_dir() / "profiles.json", {
            "profiles": [{"id": "../../x", "name": "Bad"}, 5, {"id": "12345678", "name": ""}],
            "removed": ["..", "/"], "last": "nope"})
        profiles = Profiles()
        self.assertEqual([p["id"] for p in profiles.all()], ["", "12345678"])
        self.assertEqual(profiles._removed, [])
        self.assertEqual(profiles.last, "")

    def test_icons(self):
        icons = Icons(self.dir / "icons")
        page = "https://a.com/x"
        self.assertTrue(icons.wants(page))
        self.assertFalse(icons.store(page, b"<svg>"))
        self.assertTrue(icons.store(page, b"\x89PNG\r\n\x1a\nrest"))
        self.assertFalse(icons.wants("https://a.com/other"))
        self.assertTrue(icons.path("https://a.com/other").is_file())
        icons.store("https://b.com/", b"\x89PNG\r\n\x1a\nrest")
        icons.keep_only(["https://b.com/page", "file:///x"])
        self.assertIsNone(icons.path(page))
        self.assertIsNotNone(icons.path("https://b.com/"))
        self.assertIsNone(icons.path("file:///x"))


class ListsTest(FileTest):
    def test_bookmarks(self):
        path = self.dir / "b.json"
        marks = Bookmarks(path)
        marks.add("https://a.com", "A")
        self.assertIn("https://a.com", Bookmarks(path))
        marks.remove("https://a.com")
        self.assertEqual(Bookmarks(path).all(), [])

    def test_bookmark_folders(self):
        path = self.dir / "b.json"
        storage.save(path, [{"url": "https://loose.com", "title": "Loose"},
                            {"url": "https://a.com", "title": "A"},
                            {"url": "https://bar.com", "title": "Bar"}])  # As saved by 1.4.0
        marks = Bookmarks(path)
        other = [{"url": "https://bar.com", "title": "Bar", "folder": []},
                 {"url": "https://bar.com", "title": "Bar", "folder": ["Work"]},
                 {"url": "https://a.com", "title": "A", "folder": ["Work", "Deep"]},
                 {"url": "https://new.com", "title": "New", "folder": ["Work"]}]
        self.assertEqual(marks.add_all(other), (2, 1))
        self.assertEqual(marks.add_all(other), (0, 0))  # A second import changes nothing.
        saved = Bookmarks(path)
        self.assertEqual(saved.all(), marks.all())
        self.assertEqual(saved.folders(), [["Work"], ["Work", "Deep"]])
        self.assertEqual({i["url"]: i["folder"] for i in saved.all() if i["title"] != "Bar"}, {
            "https://loose.com": [], "https://a.com": ["Work", "Deep"],
            "https://new.com": ["Work"]})
        top = tree(saved.all())
        self.assertEqual([e[0] if isinstance(e, tuple) else e["title"] for e in top],
                         ["Loose", "Work", "Bar"])
        self.assertEqual([e[0] if isinstance(e, tuple) else e["title"]
                          for e in tree(saved.all(), ("Work",))], ["Deep", "Bar", "New"])
        saved.remove("https://bar.com", ["Work"])
        self.assertIn("https://bar.com", saved)
        saved.change(saved.all()[0], folder=["Work", "Deep"])
        self.assertEqual(len(tree(saved.all(), ("Work", "Deep"))), 2)

    def test_sorting_bookmarks(self):
        marks = Bookmarks(self.dir / "b.json")
        for name in "abc":
            marks.add(f"https://{name}.com", name)
        marks.add_all([{"url": "https://in.com", "title": "in", "folder": ["Work"]}])
        a, b, c, inside = marks.all()
        marks.place(c, a)
        marks.place(a, None)
        self.assertEqual("".join(i["title"] for i in marks.all()), "cbina")
        marks.place(a, ("Work", [inside]))
        self.assertEqual("".join(i["title"] for i in Bookmarks(marks.path).all()), "cbain")

    def test_history(self):
        path = self.dir / "h.json"
        history = History(path, limit=3)
        for name in "abcda":
            history.add(f"https://{name}.com", name.upper())
        history.add("file:///secret", "no")
        history.add("https://me:secret@e.com/", "no")
        history.flush()
        again = History(path, limit=3)
        self.assertEqual([i["title"] for i in again.recent()], ["A", "D", "C"])
        self.assertEqual([i["title"] for i in again.recent("d.com")], ["D"])

    def test_most_visited(self):
        history = History(self.dir / "h.json")
        for url in ("https://a.com/1", "https://www.b.com/x", "https://a.com/2", "https://b.com/",
                    "https://www.b.com/x", "https://a.com/2", "https://duckduckgo.com/?q=1"):
            history.add(url, "")
        self.assertEqual(history.top(2), [{"name": "a.com", "url": "https://a.com/2"},
                                          {"name": "b.com", "url": "https://www.b.com/x"}])


class FilenameTest(FileTest):
    def test_sanitise(self):
        for name, expected in {
            "../../etc/passwd": "passwd", "..\\x.exe": "x.exe", ".bashrc": "bashrc",
            "": "download", "a\u202egpj.exe": "agpj.exe", "a\nb.txt": "ab.txt", "..": "download",
        }.items():
            self.assertEqual(filenames.sanitise(name), expected, repr(name))
        self.assertLessEqual(len(filenames.sanitise("é" * 400 + ".pdf").encode()), 200)
        self.assertTrue(filenames.sanitise("é" * 400 + ".pdf").endswith(".pdf"))

    def test_unique(self):
        (self.dir / "f.tar.gz").write_text("")
        first = filenames.unique(self.dir, "f.tar.gz")
        self.assertTrue(first.endswith("/f (1).tar.gz"))
        self.assertTrue(filenames.unique(self.dir, "f.tar.gz", {first}).endswith("/f (2).tar.gz"))


class BlockRulesTest(unittest.TestCase):
    def test_parse_and_reduce(self):
        text = "# c\n0.0.0.0 ads.x.com # y\n||track.net^\nsub.track.net\n0.0.0.0 0.0.0.0\n! z\nbad domain/\nlocalhost\n"
        self.assertEqual(blockrules.reduce(blockrules.parse(text)), ["ads.x.com", "track.net"])

    def test_pattern(self):
        rule = json.loads(blockrules.to_json(["track.net"]))[0]["trigger"]["url-filter"]
        for url in ("https://track.net/a", "http://a.b.track.net:80/"):
            self.assertRegex(url, rule)
        for url in ("https://nottrack.net/", "https://track.net.evil.com/", "https://a.com/track.net/"):
            self.assertIsNone(re.search(rule, url), url)


class FilterListTest(unittest.TestCase):
    def rules(self, text):
        rules = filterlist.Rules()
        rules.add_list(text)
        return rules.result()

    def test_network(self):
        rule, = self.rules("||ads.com^$third-party")
        self.assertEqual(rule["trigger"]["load-type"], ["third-party"])
        rule, = self.rules("/ad-*.js$script,domain=a.com|b.com")
        self.assertEqual(rule["trigger"]["url-filter"], "/ad-.*\\.js")
        self.assertEqual(rule["trigger"]["if-domain"], ["*a.com", "*b.com"])
        self.assertEqual(self.rules("@@||good.com^$script")[0]["action"]["type"],
                         "ignore-previous-rules")

    def test_unsupported_is_skipped(self):
        for line in ("! note", "||a.com^$csp=x", "/ad[0-9]+/", "a.com#?#div:-abp-has(b)",
                     "##div:contains(Ad)", "*", "a.com##+js(x)"):
            self.assertEqual(self.rules(line), [], line)

    def test_hiding(self):
        rules = self.rules("##.ad\n##.box\na.com#@#.box\nb.com##.promo\n")
        actions = {r["action"]["selector"]: r["trigger"] for r in rules}
        self.assertEqual(actions[".ad"], {"url-filter": ".*"})
        self.assertEqual(actions[".box"]["unless-domain"], ["*a.com"])
        self.assertEqual(actions[".promo"]["if-domain"], ["*b.com"])

    def test_pages_themselves_are_never_blocked(self):
        for rule in self.rules("/banner\n||x.com/ad^"):
            types = rule["trigger"]["resource-type"]
            self.assertTrue("document" not in types or
                            rule["trigger"]["load-context"] == ["child-frame"])


class BookmarkFileTest(unittest.TestCase):
    def test_round_trip(self):
        items = [{"url": "https://a.com/?x=1&y=2", "title": "A <b> & \"c\"", "folder": []},
                 {"url": "https://b.com/", "title": "B", "folder": ["R&D <1>", "Deep"]},
                 {"url": "https://c.com/", "title": "C", "folder": ["R&D <1>"]},
                 {"url": "https://d.com/", "title": "D", "folder": []}]
        self.assertEqual(bookmark_file.read(bookmark_file.write(items)), items)
        self.assertEqual(bookmark_file.read("<a href='javascript:x'>no</a>"), [])
        chrome = """<TITLE>Bookmarks</TITLE><H1>Bookmarks</H1><DL><p>
            <DT><H3 ADD_DATE="1" PERSONAL_TOOLBAR_FOLDER="true">Bookmarks bar</H3><DL><p>
                <DT><A HREF="https://a.com/">A</A>
                <DT><H3>Work</H3><DL><p><DT><A HREF="https://b.com/">B</A></DL><p></DL><p>
            <DT><H3>Other</H3><DL><p><DT><A HREF="https://c.com/">C</A></DL><p></DL><p>"""
        self.assertEqual([(i["title"], i["folder"]) for i in bookmark_file.read(chrome)],
                         [("A", []), ("B", ["Work"]), ("C", ["Other"])])


class PolicyTest(unittest.TestCase):
    tabs = [("old", 0, True), ("busy", 0, False), ("newer", 50, True)]

    def test_timer(self):
        self.assertEqual(policy.choose(self.tabs, 100, 100, False), ["old"])
        self.assertEqual(policy.choose(self.tabs, 100, 40, False), ["old", "newer"])
        self.assertEqual(policy.choose(self.tabs, 1000, None, False), [])

    def test_keep(self):
        tabs = [(n, n, n != 1) for n in range(5)]
        self.assertEqual(policy.choose(tabs, 100, None, False, keep=2), [0, 2, 3])
        self.assertEqual(policy.choose(tabs, 62, None, False, keep=2), [0, 2])
        self.assertEqual(policy.choose(tabs, 100, None, False, keep=5), [])

    def test_low_memory(self):
        self.assertEqual(policy.choose(self.tabs, 60, None, True), ["old"])
        self.assertEqual(policy.choose(self.tabs, 10, None, True), [])
        self.assertTrue(policy.memory_is_low("MemTotal: 100 kB\nMemAvailable: 5 kB"))
        self.assertFalse(policy.memory_is_low("MemTotal: 100 kB\nMemAvailable: 50 kB"))
        self.assertFalse(policy.memory_is_low(""))
        waiting = "some avg10=0.00 avg60={} avg300=0.00 total=1\nfull avg10=0 avg60=9 total=1"
        plenty = "MemTotal: 100 kB\nMemAvailable: 50 kB"
        self.assertTrue(policy.memory_is_low(plenty, waiting.format("7.50")))
        self.assertFalse(policy.memory_is_low(plenty, waiting.format("0.20")))

    def test_tight_memory(self):
        def tight(free, moved, cached=0):
            return policy.memory_is_tight(
                f"MemTotal: 100 kB\nMemAvailable: {free} kB\nSwapCached: {cached} kB\n"
                f"SwapTotal: 300 kB\nSwapFree: {300 - moved} kB\nHugePages:\n")

        self.assertTrue(tight(20, 60))
        self.assertFalse(tight(40, 60))  # Enough is free
        self.assertFalse(tight(20, 10))  # Little was moved out
        self.assertFalse(tight(20, 25, 10))
        self.assertFalse(policy.memory_is_tight(""))
        self.assertEqual(policy.choose(self.tabs, 100, None, True, None, policy.TIGHT_IDLE), [])
        self.assertEqual(policy.choose(self.tabs, 200, None, True, None, policy.TIGHT_IDLE),
                         ["old"])


class GraphicsMemoryTest(unittest.TestCase):
    AMD = """drm-driver:\tamdgpu\ndrm-client-id:\t{}\ndrm-pdev:\t0000:05:00.0
drm-total-gtt:\t99999 KiB\ndrm-shared-gtt:\t0\ndrm-resident-gtt:\t{} KiB
drm-shared-vram:\t{} KiB\ndrm-resident-vram:\t5120 KiB\ndrm-memory-gtt: \t{} KiB"""

    def test_reads_what_the_drivers_report(self):
        read = memory._graphics_file
        client, ram, shared = read(self.AMD.format(7, 20480, 10240, 20480))
        self.assertEqual((ram, shared), (20, 10))
        self.assertNotEqual(client, read(self.AMD.format(8, 1, 1, 1))[0])
        old = "drm-client-id:\t7\ndrm-memory-vram:\t9 KiB\ndrm-memory-gtt: \t2048 KiB"
        self.assertEqual(read(old)[1:], (2, 0))
        intel = ("drm-client-id: 7\ndrm-resident-system0: 3 MiB\ndrm-resident-local0: 9 MiB\n"
                 "drm-resident-stolen-system0: 1048576\ndrm-shared-system0: 1048576")
        self.assertEqual(read(intel)[1:], (3, 1))
        self.assertIsNone(read("pos:\t0\nflags:\t02"))

    def test_counts_every_buffer_once(self):
        files = {1: [(1, 90, 0)], 2: [(2, 100, 30), (2, 100, 30)], 3: [(3, 50, 20), (2, 100, 30)]}
        with tempfile.TemporaryDirectory() as folder:
            for process, entries in files.items():
                for kind in ("fd", "fdinfo"):
                    os.makedirs(f"{folder}/{process}/{kind}")
                os.symlink("/dev/null", f"{folder}/{process}/fd/0")
                for number, (client, ram, shared) in enumerate(entries, 3):
                    os.symlink("/dev/dri/renderD128", f"{folder}/{process}/fd/{number}")
                    Path(f"{folder}/{process}/fdinfo/{number}").write_text(
                        self.AMD.format(client, ram * 1024, shared * 1024, ram * 1024))
            with mock.patch.object(memory, "PROC", folder):
                self.assertEqual(memory.graphics_mb([1, 2, 3, 4]), {1: 40, 2: 100, 3: 50})
                self.assertEqual(memory.graphics_mb([]), {})


class LayeringTest(unittest.TestCase):
    def test_core_has_no_gtk(self):
        for path in (Path(__file__).parent.parent / "pipit" / "core").glob("*.py"):
            self.assertNotRegex(path.read_text(), r"(?m)^\s*(from|import) gi\b", path.name)


if __name__ == "__main__":
    unittest.main()
