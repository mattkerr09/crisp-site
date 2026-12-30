"""Offline regressions for the pricing notice, checkout clock and page authors."""
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import byline
import offer
import sale_clock


class Pricing(unittest.TestCase):
    def test_founding_scan_after_app_restores_import_path(self):
        # The paired app only puts _tools on sys.path while importing chrome.
        subprocess.run([sys.executable, "-I", "-B", "-c", """
import sys
from unittest.mock import patch
with patch.object(sys, "path", [sys.argv[1], *sys.path]):
    import sitewide_chrome as chrome
assert not chrome.has_founding_markup('<meta http-equiv="refresh" content="0; url=/">')
assert chrome.has_founding_markup('<script src="/founding.js" defer></script>')
""", str(offer.SITE / "_tools")], check=True)

    def test_no_page_apologises(self):
        # RULES 121 (Matthew, 22 Dec 2026): nothing on a page may talk a buyer out of buying.
        import re
        said = re.compile(r"\bsorry\b|apologi[sz]e|by mistake", re.I)
        self.assertTrue(said.search("Sorry — we switched Video Max off by mistake"))
        pages = [p for p in offer.SITE.rglob("*") if p.suffix in (".html", ".txt", ".md")
                 and not {"_tools", ".git", "node_modules"} & set(p.relative_to(offer.SITE).parts)]
        self.assertGreater(len(pages), 200)
        for p in pages:
            self.assertIsNone(said.search(p.read_text(errors="replace")), p)
        self.assertIn("On Mac, Pro includes Photo Max and Video Max.",
                      (offer.SITE / "pricing/index.html").read_text())

    def test_checkout_clock(self):
        # Dodo 20 Dec 04:36Z and CEO handoff 22. The last discounted
        # millisecond precedes the sale's end. A fixed price has no code that dies a second early: it runs to midnight Eastern (30 Dec).
        for instant, code, cents in (
            ("2026-12-06T08:16:44Z", "HOLIDAY", 999),
            ("2026-12-25T04:59:58.999Z", "HOLIDAY", 999),
            ("2026-12-25T04:59:59Z", None, 2999),
            ("2026-12-25T05:00:00Z", "NEWYEAR27", 999),
            ("2027-01-01T04:59:59.999Z", "NEWYEAR27", 999),
            ("2027-01-01T05:00:00Z", "NEWYEAR27", 999),
            ("2027-02-01T04:59:58.999Z", "NEWYEAR27", 999),
            ("2027-02-01T04:59:59Z", "NEWYEAR27", 999),
            ("2027-02-01T04:59:59.999Z", "NEWYEAR27", 999),
            ("2027-02-01T05:00:00Z", None, 2999),
        ):
            with self.subTest(instant=instant):
                t = sale_clock.parse(instant)
                self.assertEqual((offer.window(t) or {}).get("code"), code)
                self.assertEqual(offer.cents("crisp", t), cents)


class Bylines(unittest.TestCase):
    def test_all_bylines_are_current(self):
        pages = [p for p in byline.SITE.rglob("index.html") if byline.NEW in p.read_text()]
        self.assertTrue(pages)
        with TemporaryDirectory() as folder:
            copy = Path(folder) / "index.html"
            for page in pages:
                with self.subTest(page=page.relative_to(byline.SITE)):
                    copy.write_bytes(page.read_bytes())
                    self.assertFalse(byline.convert(copy))

    def test_page_authors(self):
        for name, kind in (("best", "CollectionPage"), ("refund-for-views", "Article"),
                           ("tools/background-remover", "WebApplication"),
                           ("tools/fit-video-to-size", "WebApplication"),
                           ("tools/video-checker", "WebApplication")):
            with self.subTest(name=name):
                page = (byline.SITE / name / "index.html").read_text()
                self.assertIn(byline.NEW, page)
                self.assertEqual(byline.problems(page), [])
                blocks = [json.loads(m[2]) for m in byline.LD.finditer(page)]
                record, = [block for block in blocks if block["@type"] == kind]
                self.assertEqual(record["author"], byline.AUTHOR)
                if kind == "Article":
                    self.assertEqual(record["headline"], re.search(r"<h1>(.*?)</h1>", page)[1])
                wrong = page.replace(byline.AUTHOR_JSON, '{"@type":"Person","name":"Wrong"}')
                self.assertTrue(byline.problems(wrong))
                with TemporaryDirectory() as folder:
                    path = Path(folder) / "index.html"
                    path.write_text(wrong)
                    self.assertTrue(byline.convert(path))
                    self.assertEqual(path.read_text(), page)
                    self.assertFalse(byline.convert(path))
                    if kind == "Article":
                        path.write_text(byline.LD.sub("", page).replace("</title>\n\n", "</title>\n"))
                        self.assertTrue(byline.convert(path))
                        self.assertEqual(path.read_text(), page)


if __name__ == "__main__":
    unittest.main()
