"""Tests for the rules behind tabs, suggestions and other tools. No GTK needed."""

import hashlib
import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, quote, urlsplit

from pipit.core import (address, backup, calc, dangerous, details, filenames, languages, limits,
                        lists, logins, password_check, policy, qr, scripts, settings, suggest,
                        web_app)
from pipit.core.tab_order import Group, Order


class TabOrderTest(unittest.TestCase):
    def setUp(self):
        self.order = Order()
        self.a, self.b, self.c, self.d, self.e = self.tabs = [
            SimpleNamespace(name=name, pinned=False, group=None) for name in "abcde"]
        for tab in self.tabs:
            self.order.add(tab)

    def names(self):
        """Such as "a [bc] d": groups in brackets, pinned tabs in capitals."""
        text, last = "", None
        for tab in self.order:
            if tab.group is not last:
                text += ("]" if last else "") + ("[" if tab.group else "")
                last = tab.group
            text += tab.name.upper() if tab.pinned else tab.name
        return text + ("]" if last else "")

    def test_new_tab_goes_behind_its_opener_and_into_its_group(self):
        group = Group("Work")
        self.order.join([self.b, self.c], group)
        new = SimpleNamespace(name="n", pinned=False, group=None)
        self.order.add(new, self.b)
        self.assertEqual(self.names(), "a[bnc]de")
        self.order.pin(self.d, True)
        other = SimpleNamespace(name="o", pinned=False, group=None)
        self.order.add(other, self.d)
        self.assertEqual(self.names(), "Doa[bnc]e")

    def test_moving_in_and_out_of_a_group(self):
        group = Group()
        self.order.join([self.b, self.d], group)
        self.assertEqual(self.names(), "a[bd]ce")
        self.order.move(self.e, self.d)      # Between two of the group: joins it
        self.assertEqual(self.names(), "a[bed]c")
        self.order.move(self.a, self.b)      # In front of it: stays out
        self.assertEqual(self.names(), "a[bed]c")
        self.order.move(self.e, None)
        self.assertEqual(self.names(), "a[bd]ce")
        self.order.move(self.d, self.b)      # Inside its own group
        self.assertEqual(self.names(), "a[db]ce")
        self.order.leave(self.d)
        self.assertEqual(self.names(), "a[b]dce")
        self.order.move(self.b, None)        # The only one takes its group along
        self.assertEqual(self.names(), "adce[b]")

    def test_moving_a_whole_group(self):
        one, two = Group(), Group()
        self.order.join([self.a, self.b], one)
        self.order.join([self.d, self.e], two)
        self.order.move_group(one, self.e)   # Not into the middle of the other
        self.assertEqual(self.names(), "c[ab][de]")
        self.order.move_group(two, self.c)
        self.assertEqual(self.names(), "[de]c[ab]")
        self.order.pin(self.c, True)
        self.order.move_group(one, self.c)   # Never before pinned tabs
        self.assertEqual(self.names(), "C[ab][de]")
        self.assertEqual(self.order.groups(), [one, two])

    def test_a_new_group_does_not_split_another(self):
        self.order.join([self.a, self.b, self.c], Group())
        self.order.join([self.b, self.e], Group())
        self.assertEqual(self.names(), "[be][ac]d")

    def test_pinned_tabs_stay_first_and_have_no_group(self):
        self.order.join([self.b, self.c], Group())
        self.order.pin(self.c, True)
        self.order.pin(self.e, True)
        self.assertEqual(self.names(), "CEa[b]d")
        self.order.move(self.a, self.c)
        self.assertEqual(self.names(), "CEa[b]d")
        self.order.move(self.e, self.c)
        self.assertEqual(self.names(), "ECa[b]d")
        self.order.pin(self.e, False)
        self.assertEqual(self.names(), "Cea[b]d")

    def test_folded_groups_are_not_shown(self):
        group = Group("Later", folded=True)
        self.order.join([self.b, self.c], group)
        self.assertEqual([tab.name for tab in self.order.shown()], ["a", "d", "e"])


class CalcTest(unittest.TestCase):
    def test_sums(self):
        for text, answer in (
                ("12*3.5", "42"), ("2 + 2", "4"), ("1/3", "0.333333"), ("2^10", "1,024"),
                ("(1+2)*3", "9"), ("15% of 240", "36"), ("200 + 10%", "220"), ("80-25%", "60"),
                ("1,200*2", "2,400"), ("sqrt(16)+1", "5"), ("= 7", ""), ("=7*6", "42"),
                ("0.1+0.2", "0.3"), ("pi*2", "6.283185"), ("10 ÷ 4", "2.5"), ("5%", "0.05"),
                ("2**0.5", "1.414214")):
            self.assertEqual(calc.evaluate(text), answer, text)

    def test_units(self):
        for text, answer in (
                ("5 km in miles", "3.106856 miles"), ("72 f to c", "22.22 °C"),
                ("0 c in k", "273.15 K"), ("1.5 kg to lb", "3.306934 lb"),
                ("10 inches in cm", "25.4 cm"), ("2 hours in minutes", "120 minutes"),
                ("1 gib in mb", "1,073.741824 mb"), ("100 km/h in mph", "62.137119 mph"),
                ("2*3 m in cm", "600 cm"), ("5 km in kg", ""), ("3 apples in pears", "")):
            self.assertEqual(calc.evaluate(text), answer, text)

    def test_other_texts_are_left_alone(self):
        for text in ("weather", "2026-12-30", "555-1234", "10", "3.14", "1/2/2026", "iphone 15",
                     "c++", "9**9**9", "__import__('os')", "(1).real", "a*b", "1/0", "",
                     "10**400", "7 wonders", "covid-19", "x" * 300 + "1+1"):
            self.assertEqual(calc.evaluate(text), "", text)


class SuggestTest(unittest.TestCase):
    ENGINE = ("DuckDuckGo", "https://duckduckgo.com/?q={query}")

    def kinds(self, text, **sources):
        return [(s.kind, s.title) for s in suggest.suggest(text, *self.ENGINE, **sources)]

    def test_addresses_searches_and_sums(self):
        self.assertEqual(self.kinds("example.org"), [("go", "example.org")])
        self.assertEqual(self.kinds("blue bird"), [("search", "blue bird")])
        self.assertEqual(self.kinds("3*4"), [("search", "3*4"), ("sum", "12")])
        self.assertEqual(self.kinds("=3*4")[0], ("sum", "12"))
        self.assertEqual(self.kinds("  "), [])
        self.assertIn(("action", "Settings"), self.kinds("sett"))
        self.assertIn(("action", "Memory"), self.kinds("task"))

    def test_keywords(self):
        first = suggest.suggest("w blue bird", *self.ENGINE)[0]
        self.assertEqual(first.value, "https://en.wikipedia.org/w/index.php?search=blue+bird")
        own = {"w": "https://my.example/?find=%s"}
        self.assertEqual(suggest.resolve("w x y", self.ENGINE[1], own),
                         "https://my.example/?find=x+y")
        self.assertEqual(suggest.resolve("w", self.ENGINE[1], own), "https://duckduckgo.com/?q=w")

    def test_own_things_come_with_the_nearest_site_first(self):
        page = {"url": "https://news.example/git", "title": "About git"}
        mark = {"url": "https://github.com/", "title": "GitHub"}
        found = self.kinds("git", history=[page, mark], bookmarks=[mark],
                           tabs=[("Git book", "https://git-scm.com/book", 1)])
        self.assertEqual(found, [("search", "git"), ("tab", "Git book"), ("bookmark", "GitHub"),
                                 ("history", "About git")])

    def test_one_place_only(self):
        page = {"url": "https://news.example/", "title": "News"}
        mark = {"url": "https://github.com/", "title": "GitHub"}
        sources = {"history": [page, mark], "bookmarks": [mark],
                   "tabs": [("Git book", "https://git-scm.com/book", 1)]}
        self.assertEqual(self.kinds("@tabs", **sources), [("tab", "Git book")])
        self.assertEqual(self.kinds("@History git", **sources), [("history", "GitHub")])
        self.assertEqual(self.kinds("@bookmarks news", **sources), [])
        self.assertEqual(self.kinds("@b", **sources)[0], ("place", "@bookmarks"))
        self.assertEqual(self.kinds("@someone")[0], ("search", "@someone"))
        self.assertEqual(suggest.place_of("@tabs  a b"), ("tab", "a b"))
        self.assertEqual(suggest.place_of("tabs a"), (None, "tabs a"))

    def test_what_the_enter_key_opens(self):
        def first(text, **more):
            found = suggest.suggest(text, "Test", "https://s.example/?q={query}", **more)
            return found[suggest.usual(found)]

        self.assertEqual(first("weather").kind, "search")
        self.assertEqual(first("example.org").value, "https://example.org")
        self.assertEqual(first("exa", site="example.org").value, "https://example.org")
        self.assertEqual(first("=2*3").kind, "sum")
        self.assertEqual(suggest.usual([]), -1)
        # A hint to look in one place only is never what Enter stands for.
        self.assertNotEqual(first("tabs").kind, "place")

    def test_completion(self):
        hosts = ["www.wikipedia.org", "wikimedia.org", "github.com"]
        self.assertEqual(suggest.complete("wi", hosts), "kipedia.org")
        self.assertEqual(suggest.complete("Git", hosts), "hub.com")
        self.assertEqual(suggest.complete("www.wi", hosts), "kipedia.org")
        for text in ("g", "github.com", "wiki pedia", "x", "github.com/"):
            self.assertEqual(suggest.complete(text, hosts), "", text)


class _Folder(unittest.TestCase):
    """Gives each test a private place for its files."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            old = os.environ.get(name)
            os.environ[name] = str(self.folder / name)
            self.addCleanup(lambda n=name, o=old: os.environ.pop(n) if o is None
                            else os.environ.__setitem__(n, o))


class QrTest(unittest.TestCase):
    def test_same_as_another_encoder(self):
        """These sums come from qrcode-terminal, for the mask that Pipit chose."""
        for text, size, known in (
                ("https://example.org/", 25, "6324d0eb5918ff55"),
                ("https://en.wikipedia.org/wiki/Pipit#:~:text=The%20pipits", 33, "1c39427e7906b2e8")):
            rows = qr.encode(text)
            self.assertEqual((len(rows), len(rows[0])), (size, size))
            drawn = "/".join("".join("1" if dark else "0" for dark in row) for row in rows)
            self.assertEqual(hashlib.sha256(drawn.encode()).hexdigest()[:16], known)

    def test_length(self):
        self.assertEqual(len(qr.encode("x" * 2953)), 177)
        with self.assertRaises(ValueError):
            qr.encode("x" * 2954)


class DetailsTest(unittest.TestCase):
    CARD = {"holder": "A Person", "number": "4111 1111-1111 1111", "month": "7", "year": "29"}

    def test_card(self):
        card, problem = details.clean(details.CARD, self.CARD)
        self.assertEqual((problem, card["number"], card["month"], card["year"]),
                         ("", "4111111111111111", "07", "2029"))
        self.assertEqual(details.title(details.CARD, card), "Visa ending 1111, until 07/29")
        self.assertEqual(details.for_form(details.CARD, card)["cc-exp"], "07/29")
        self.assertNotIn("code", " ".join(card))
        for change in ({"number": "4111111111111112"}, {"month": "13"}, {"year": "129"},
                       {"number": "12"}, {"month": "x"}):
            self.assertIsNone(details.clean(details.CARD, {**self.CARD, **change})[0], change)

    def test_brands(self):
        for number, name in (("5555555555554444", "Mastercard"), ("378282246310005",
                             "American Express"), ("6521111111111117", "RuPay"),
                             ("2223003122003222", "Mastercard"), ("9999", "Card")):
            self.assertEqual(details.brand(number), name)

    def test_address(self):
        address, _ = details.clean(details.ADDRESS, {
            "name": "Asha  Rani Rao", "street": "12 Lake Road", "city": "Pune",
            "postcode": "411001", "phone": "+91 98765 43210"})
        form = details.for_form(details.ADDRESS, address)
        self.assertEqual((form["given-name"], form["family-name"], form["tel-national"]),
                         ("Asha Rani", "Rao", "98765 43210"))
        self.assertEqual(details.title(details.ADDRESS, address),
                         "Asha Rani Rao, 12 Lake Road, Pune, 411001")
        self.assertEqual(details.unpack(details.ADDRESS, details.pack(address)), address)
        self.assertIsNone(details.unpack(details.ADDRESS, "[1"))
        self.assertIsNone(details.clean(details.ADDRESS, {"city": "Pune"})[0])


class WebAppTest(_Folder):
    def test_starter(self):
        name = 'Chat\n"Exec=rm" $HOME'
        identity = web_app.create(name, "https://chat.example/?a=1%202&b=\"$(x)`\\", b"png")
        file = web_app.find("https://chat.example/?a=1%202&b=\"$(x)`\\")
        lines = file.read_text().splitlines()
        self.assertEqual([line for line in lines if line.startswith("Exec=")], [
            'Exec=pipit-browser "--app=https://chat.example/?a=1%%202&b=%%22%%24(x)%%60%%5C"'])
        self.assertIn(f"StartupWMClass={identity}", lines)
        self.assertEqual(web_app.name_of(identity), 'Chat "Exec=rm" $HOME')
        self.assertEqual(len([line for line in lines if line.startswith("Name=")]), 1)
        web_app.remove("https://chat.example/?a=1%202&b=\"$(x)`\\")
        self.assertFalse(file.exists())
        self.assertNotEqual(web_app.app_id("https://a.example/"),
                            web_app.app_id("https://a.example/", "01234567"))
        with self.assertRaises(ValueError):
            web_app.create("x", "file:///etc/passwd", None)


@unittest.skipUnless(shutil.which("gpg"), "needs gnupg")
class BackupTest(unittest.TestCase):
    def test_lock_and_unlock(self):
        contents = {"bookmarks": [{"url": "https://é.example/", "title": "x", "folder": []}],
                    "passwords": [["https://a.example", "me", "s3cret"]]}
        data = backup.lock(contents, "correct horse")
        self.assertNotIn(b"s3cret", data)
        self.assertEqual(backup.unlock(data, "correct horse"), contents)
        with self.assertRaises(backup.WrongPassword):
            backup.unlock(data, "wrong")
        with self.assertRaises(ValueError):
            backup.unlock(b"something else entirely", "correct horse")
        with self.assertRaises(ValueError):
            backup.lock(contents, "")


class ListsTest(_Folder):
    def test_reading_list(self):
        path = self.folder / "reading.json"
        pages = lists.ReadingList(path)
        pages.put("https://a.example/", "A")
        first = pages.put("https://b.example/", "")
        pages.mark(first, read=True, copy="12ab")
        pages.put("https://a.example/", "A again")
        again = lists.ReadingList(path).all()
        self.assertEqual([(i["url"], i["title"], i["read"], i["copy"]) for i in again], [
            ("https://a.example/", "A again", False, ""),
            ("https://b.example/", "https://b.example/", True, "12ab")])
        self.assertIsNone(pages.put("file:///etc/passwd", "x"))
        self.assertEqual(lists.ReadingList.clean({"url": "https://a/", "copy": "../x"})["copy"], "")

    def test_others(self):
        groups = lists.PutAway(self.folder / "groups.json")
        groups.add({"name": "Trip", "colour": 2, "time": 5, "tabs": [{"url": "https://a/",
                                                                     "title": "A"}, {"x": 1}]})
        self.assertEqual(len(lists.PutAway(self.folder / "groups.json").all()[0]["tabs"]), 1)
        self.assertIsNone(groups.add({"name": "Empty", "tabs": []}))
        log = lists.DownloadLog(self.folder / "log.json")
        for when in (10, 20):
            log.add({"url": "https://a/", "path": f"/x/{when}", "time": when, "state": "done"})
        log.remove_since(15)
        self.assertEqual([item["path"] for item in log.all()], ["/x/10"])
        sites = lists.Shortcuts(self.folder / "sites.json")
        for name in "abc":
            sites.put({"url": f"https://{name}/", "title": name})
        sites.move(sites.all()[2], -2)
        sites.put({"url": "https://d/", "title": "d"}, sites.all()[1])
        self.assertEqual([item["title"] for item in sites.all()], ["c", "d", "b"])


class DangerousTest(_Folder):
    def test_list(self):
        self.assertFalse(dangerous.lists("evil.example"))
        self.assertTrue(dangerous.is_old())
        dangerous.path().parent.mkdir(parents=True)
        dangerous.path().write_bytes(dangerous.build(
            ["# comment\nevil.example\nBad.Shop.example\n", "nodot\nevil.example\n"]))
        self.assertEqual(dangerous.path().stat().st_size, 2 * dangerous.SIZE)
        for host, listed in (("evil.example", True), ("login.evil.example", True),
                             ("bad.shop.example", True), ("shop.example", False),
                             ("notevil.example", False), ("example", False), ("", False)):
            self.assertEqual(dangerous.lists(host), listed, host)
        self.assertFalse(dangerous.is_old())


class ScriptsTest(_Folder):
    CODE = """// ==UserScript==
// @name        Big text
// @match       https://*.example.org/*
// @grant       GM_addStyle
// ==/UserScript==
GM_addStyle('body {}');"""

    def test_scripts(self):
        path = self.folder / "scripts.json"
        kept = scripts.Scripts(path)
        item = kept.put({"kind": "script", "code": self.CODE})
        self.assertEqual((item["name"], item["sites"], item["on"]),
                         ("Big text", ["https://*.example.org/*"], True))
        kept.put({"kind": "style", "name": "Wide", "sites": ["example.com", "nonsense"],
                  "code": "p {}", "on": False})
        self.assertEqual(scripts.Scripts(path).all()[1]["sites"], ["*://*.example.com/*"])
        kept.remove(0)
        self.assertEqual([i["name"] for i in scripts.Scripts(path).all()], ["Wide"])
        self.assertEqual(scripts.pattern("<all_urls>"), scripts.EVERYWHERE)
        self.assertEqual(scripts.pattern("javascript:alert(1)"), "")
        for text in ("example.org", "*", "https://a.example/b*"):
            self.assertEqual(scripts.shown(scripts.pattern(text)), text)


class PasswordCheckTest(unittest.TestCase):
    def test_weakness(self):
        for password, name, why in (
                ("password1", "", "most used"), ("Summer!", "", "short"),
                ("aabbaabbaabb", "", "different"), ("anna.smith-2024X", "anna.smith@x.org", "name"),
                ("zumqperty", "", "one kind"), ("Tr4velling-far", "", ""),
                ("correcthorsebatterystaple", "", "")):
            found = password_check.weakness(password, name)
            self.assertTrue(why in found.lower() if why else not found, (password, found))

    def test_reused(self):
        a, b, c = (logins.Key(f"https://{n}.example", "me") for n in "abc")
        same_site = logins.Key("https://a.example", "you")
        self.assertEqual(password_check.reused({a: "x", b: "x", c: "y"}), [[a, b]])
        self.assertEqual(password_check.reused({a: "x", same_site: "x"}), [])

    def test_only_a_part_of_the_fingerprint_is_sent(self):
        start, rest = password_check.fingerprint("password")
        self.assertEqual((start, len(rest)), ("5BAA6", 35))
        answer = f"0018A45C4D1DEF81644B54AB7F969B88D65:3\r\n{rest}:9545824\r\n00FF:0"
        self.assertEqual(password_check.leaks(rest, answer), 9545824)
        self.assertEqual(password_check.leaks("0" * 35, answer), 0)
        self.assertEqual(password_check.leaks("00FF", answer), 0)  # Only padding


class AddressAndLanguageTest(unittest.TestCase):
    def test_without_tracking(self):
        for before, after in (
                ("https://a.example/x?utm_source=n&id=5&fbclid=z#top", "https://a.example/x?id=5#top"),
                ("https://a.example/x?utm_medium=mail", "https://a.example/x"),
                ("https://www.youtube.com/watch?v=abc&si=who&t=10",
                 "https://www.youtube.com/watch?v=abc&t=10"),
                ("https://youtu.be/abc?si=who", "https://youtu.be/abc"),
                ("https://x.com/a/status/1?s=20&t=who", "https://x.com/a/status/1"),
                ("https://a.example/?q=utm_source&s=1&si=2", None),
                ("https://a.example/?a=1&a=2&b=%20+", None),
                ("mailto:me@a.example?utm_source=1", None), ("https://[bad/?gclid=1", None)):
            self.assertEqual(address.without_tracking(before), after or before)

    def test_languages(self):
        for code, known, name in (
                ("de-DE", ["en"], "German"), ("DE", ["en_IN.UTF-8", "en", "C"], "German"),
                ("en-GB", ["en_IN.UTF-8"], ""), ("hi", ["en", "hi"], ""), ("pt_BR", [], "Portuguese"),
                ("", ["en"], ""), ("undefined", ["en"], ""), ("x-klingon", ["en"], "")):
            self.assertEqual(languages.foreign(code, known), name, code)


class SmallRulesTest(_Folder):
    def test_limits(self):
        self.assertEqual(limits.reason("www.netflix.com"), limits.FILMS)
        self.assertEqual(limits.reason("meet.google.com"), limits.CALLS)
        for host in ("google.com", "notnetflix.com", ""):
            self.assertEqual(limits.reason(host), "")

    def test_programs(self):
        for name, program in (("setup.EXE", True), ("a.deb", True), ("photo.jpg", False),
                              ("report.pdf", False), ("page.html", True), ("a.LNK", True),
                              ("no ending", False)):
            self.assertEqual(filenames.is_program(name), program, name)

    def test_files_that_may_open_by_themselves(self):
        for name, kind in (("Party.ICS", "ics"), ("/a.b/c.tar.gz", "gz"), ("run.sh", ""),
                           ("page.svg", ""), ("no ending", ""), (".hidden", ""), ("a.b c", ""),
                           ("a." + "x" * 11, "")):
            self.assertEqual(filenames.kind(name), kind, name)

    def test_page_for_emails(self):
        mine = settings.Settings(self.folder / "settings.json")
        link = "mailto:asha@example.org?subject=Tea & cake&cc=b@example.org"
        self.assertEqual(mine.mail_page(link), "")
        mine["mail_site"] = "Gmail"
        page = urlsplit(mine.mail_page(link))
        self.assertEqual((page.scheme, page.netloc), ("https", "mail.google.com"))
        self.assertEqual(parse_qs(page.query), {"extsrc": ["mailto"], "url": [link]})
        for site in settings.MAIL_SITES:
            mine["mail_site"] = site
            self.assertIn(quote(link, safe=""), mine.mail_page(link), site)
        mine["mail_site"] = settings.CUSTOM
        for own, good in (("", False), ("https://mail.example/", False),
                          ("http://mail.example/?m=%s", False),
                          ("javascript:alert('%s')", False), ("https://mail.example/#%s", True)):
            mine["custom_mail"] = own
            self.assertEqual(bool(mine.mail_page("mailto:a@b.example")), good, own)

    def test_battery(self):
        def supply(name, kind, online=None):
            place = self.folder / "power" / name
            place.mkdir(parents=True, exist_ok=True)
            (place / "type").write_text(kind + "\n")
            if online is not None:
                (place / "online").write_text(f"{online}\n")

        self.assertFalse(policy.on_battery(self.folder / "nothing"))
        supply("BAT0", "Battery")
        self.assertFalse(policy.on_battery(self.folder / "power"))  # A desktop with a mouse
        supply("AC", "Mains", 0)
        self.assertTrue(policy.on_battery(self.folder / "power"))
        supply("USB", "USB", 1)
        self.assertFalse(policy.on_battery(self.folder / "power"))
        self.assertEqual([policy.idle_minutes(m, True) for m in (30, 3, 1)], [10, 2, 1])


class InstallUpdateTest(unittest.TestCase):
    """packaging/install-update, which runs as root."""

    def setUp(self):
        file = str(Path(__file__).parent.parent / "packaging" / "install-update")
        loader = importlib.machinery.SourceFileLoader("install_update", file)
        self.tool = importlib.util.module_from_spec(
            importlib.util.spec_from_loader("install_update", loader))
        with mock.patch.object(sys, "dont_write_bytecode", True):
            loader.exec_module(self.tool)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def package(self, name="pipit-browser", version="99.2"):
        root = self.dir / f"{name}{version}" / "DEBIAN"
        root.mkdir(parents=True)
        (root / "control").write_text(f"Package: {name}\nVersion: {version}\nArchitecture: all\n"
                                      "Maintainer: x <x@example.org>\nDescription: x\n")
        file = self.dir / f"{name}{version}.deb"
        subprocess.run(["dpkg-deb", "--build", str(root.parent), str(file)], check=True,
                       capture_output=True)
        return file, hashlib.sha256(file.read_bytes()).hexdigest()

    def run_tool(self, path, checksum, meanwhile=lambda: None):
        """What apt would have installed, as (contents, rights of its folder)."""
        given, real = [], subprocess.run

        def run(command, **options):
            if command[0] != "/usr/bin/apt-get":
                return real(command, **options)
            meanwhile()
            given.append((Path(command[-1]).read_bytes(),
                          os.stat(os.path.dirname(command[-1])).st_mode & 0o777))
            return SimpleNamespace(returncode=0)

        with mock.patch.object(self.tool.subprocess, "run", run), \
                mock.patch.object(self.tool, "installed", lambda: "2.0.2"):
            self.assertEqual(self.tool.main(str(path), checksum), 0)
        return given[0]

    def test_a_file_swapped_after_the_check_is_not_installed(self):
        file, checksum = self.package()
        good = file.read_bytes()
        self.assertEqual(self.run_tool(file, checksum, lambda: file.write_bytes(b"harmful")),
                         (good, 0o700))

    def test_other_files_are_refused(self):
        file, checksum = self.package()
        link = self.dir / "link.deb"
        link.symlink_to(file)
        for path, given, error in (
                (file, "0" * 64, ValueError), (file, "", ValueError), (link, checksum, OSError),
                (*self.package("other"), ValueError), (*self.package(version="2.0.2"), ValueError),
                (*self.package(version="1.9"), ValueError)):
            with self.assertRaises(error, msg=path):
                self.run_tool(path, given)


if __name__ == "__main__":
    unittest.main()
