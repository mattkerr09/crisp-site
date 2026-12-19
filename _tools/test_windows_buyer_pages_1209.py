#!/usr/bin/env python3
"""Check the Windows buyer pages and show that each check rejects a regression."""
from html import unescape
from pathlib import Path
import re
import sys
import unittest
from xml.etree import ElementTree

sys.dont_write_bytecode = True
from llms_txt import dl_win_url
from schema_matches_page import text_of

SITE = Path(__file__).resolve().parents[1]
BASE = "https://crispvideo.app"
ROUTES = ("/vs/topaz-alternative-windows/",
          "/how-to/restore-vhs-tapes-with-ai-windows/")
PARAGRAPH = re.compile(r"<p\b[^>]*>(.*?)</p>", re.S | re.I)
LINK = r"""<a\b[^>]*\shref=["'](?:https://crispvideo\.app)?{}["']"""
LINK_WITH_TEXT = re.compile(r"""<a\b[^>]*\shref=["']([^"']+)["'][^>]*>(.*?)</a>""", re.S | re.I)
PRICE_SPAN = re.compile(r"<span\b[^>]*\sdata-launch-price(?=[\s=>])[^>]*>[^<]*</span>", re.I)
# What offer.py renders from the master: the offer line under the price and its inline script.
OFFER_LINE = re.compile(r"<p\b[^>]*\sdata-crisp-offer-line(?=[\s=>])[^>]*>[^<]*</p>", re.I)
OFFER_SCRIPT = re.compile(r"<script data-crisp-offer>.*?</script>\n?", re.S)


class WindowsBuyerPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {}
        for route in ROUTES:
            path = SITE / route.strip("/") / "index.html"
            if path.is_file():
                cls.pages[route] = path.read_text(encoding="utf-8")
        cls.llms = (SITE / "llms.txt").read_text(encoding="utf-8")
        cls.summary = next(line for line in cls.llms.splitlines() if line.startswith("> "))
        cls.sitemap = (SITE / "sitemap.xml").read_text(encoding="utf-8")
        cls.windows = (SITE / "windows/index.html").read_text(encoding="utf-8")

    def test_pages_exist(self):
        for route in ROUTES:
            with self.subTest(route=route):
                self.assertIn(route, self.pages)
                broken = self.pages.copy()
                del broken[route]
                with self.assertRaises(AssertionError):
                    self.assertIn(route, broken)

    def check_first_screen(self, page):
        _, heading_end, after = page.partition("</h1>")
        self.assertTrue(heading_end, "Missing h1")
        first = PARAGRAPH.search(after)
        self.assertIsNotNone(first, "Missing paragraph after h1")
        answer = text_of(first[1])
        for term in ("Windows", "offline", "one-time"):
            self.assertRegex(answer, rf"\b{term}\b", f"First paragraph needs {term}")

    def test_first_screen(self):
        for route in ROUTES:
            with self.subTest(route=route):
                page = self.pages[route]
                self.check_first_screen(page)
                before, heading_end, after = page.partition("</h1>")
                for term, change in (("Windows", "a PC"), ("offline", "locally"), ("one-time", "paid")):
                    with self.subTest(term=term):
                        broken = PARAGRAPH.sub(lambda p: p[0].replace(term, change), after, count=1)
                        with self.assertRaisesRegex(AssertionError, f"First paragraph needs {term}"):
                            self.check_first_screen(before + heading_end + broken)

    def check_sitemap(self, sitemap, route):
        urls = ElementTree.fromstring(sitemap).findall("./{*}url/{*}loc")
        self.assertEqual([url.text for url in urls].count(BASE + route), 1)

    def test_sitemap_entries(self):
        for route in ROUTES:
            with self.subTest(route=route):
                self.check_sitemap(self.sitemap, route)
                with self.assertRaises(AssertionError):
                    self.check_sitemap(self.sitemap.replace(f"<loc>{BASE}{route}</loc>", ""), route)

    def check_llms(self, llms, route):
        self.assertRegex(llms, rf"(?m)^- \[[^\n]+\]\({re.escape(BASE + route)}\): ")

    def test_llms_entries(self):
        for route in ROUTES:
            with self.subTest(route=route):
                self.check_llms(self.llms, route)
                with self.assertRaises(AssertionError):
                    self.check_llms(self.llms.replace(f"({BASE}{route})", ""), route)

    def test_windows_links(self):
        for route in ROUTES:
            with self.subTest(route=route):
                link = LINK.format(re.escape(route))
                self.assertRegex(self.windows, link)
                broken = re.sub(link, '<a href="/missing/"', self.windows)
                with self.assertRaises(AssertionError):
                    self.assertRegex(broken, link)

    def test_top_product_box_leads_with_windows(self):
        for route in ROUTES:
            with self.subTest(route=route):
                page = self.pages[route]
                top = re.search(r'<aside\b[^>]*\sdata-pbox="top"[^>]*>(.*?)</aside>', page, re.S)
                self.assertIsNotNone(top, "Missing top product box")
                first = LINK_WITH_TEXT.search(top[1])
                self.assertIsNotNone(first, "Missing link in the top product box")
                self.assertRegex(first[1], r"/Crisp-[\d.]+-x64-setup\.exe$",
                                 "First link in the top product box must be the Windows installer")
                self.assertIn("Windows", text_of(first[2]))
                self.assertTrue(any(href.endswith("/Crisp.dmg") for href, _ in LINK_WITH_TEXT.findall(page)),
                                "Missing Mac download link")

    def test_windows_downloads_match_current_installer(self):
        for route in ROUTES:
            with self.subTest(route=route):
                page = route.strip("/").replace("/", "-")
                expected = [dl_win_url(page + suffix) for suffix in
                            ("-windows", "-pbox-strip-windows", "-pbox-top-windows", "-pbox-end-windows")]
                links = [unescape(href) for href, _ in LINK_WITH_TEXT.findall(self.pages[route])
                         if href.endswith(".exe")]
                self.assertCountEqual(links, expected)

    def test_no_em_or_en_dash(self):
        for route in ROUTES:
            with self.subTest(route=route):
                source = self.pages[route]
                self.assertNotRegex(unescape(source), "[–—]")
                for dash in ("&ndash;", "—"):
                    with self.subTest(dash=dash), self.assertRaises(AssertionError):
                        self.assertNotRegex(unescape(source.replace("</h1>", f"{dash}</h1>", 1)), "[–—]")

    def check_prices(self, page):
        body = re.search(r"<body\b[^>]*>(.*?)</body>", page, re.S | re.I)
        self.assertIsNotNone(body, "Missing body")
        without_price_spans = OFFER_SCRIPT.sub("", OFFER_LINE.sub("", PRICE_SPAN.sub("", body[1])))
        self.assertNotRegex(unescape(without_price_spans), r"\$\s*\d", "Price outside its generated span")

    def test_prices_use_generated_markup(self):
        for route in ROUTES:
            with self.subTest(route=route):
                page = self.pages[route]
                self.check_prices(page)
                broken = page.replace("</h1>", "</h1><p>Costs &#36;7.</p>", 1)
                with self.assertRaisesRegex(AssertionError, "Price outside its generated span"):
                    self.check_prices(broken)

    def check_requirements(self, page):
        requirements = self.summary.split(". Windows: ", 1)[1]
        self.assertIn(requirements, [text_of(p) for p in PARAGRAPH.findall(page)])

    def test_windows_requirements_match_llms(self):
        for route in ROUTES:
            with self.subTest(route=route):
                page = self.pages[route]
                self.check_requirements(page)
                broken = page.replace("needs graphics that support Vulkan", "needs a fast graphics card")
                with self.assertRaises(AssertionError):
                    self.check_requirements(broken)

    def check_free_limit(self, page):
        free_limit = self.summary.split("Free to use: ", 1)[1].split(" mark.", 1)[0] + " mark."
        self.assertTrue(any("Free to use: " + free_limit in text_of(p) for p in PARAGRAPH.findall(page)),
                        "Free export limits differ from llms.txt")

    def test_free_limits_match_llms(self):
        for route in ROUTES:
            with self.subTest(route=route):
                page = self.pages[route]
                self.check_free_limit(page)
                broken = re.sub(r"up to \d+ seconds", "up to 0 seconds", page)
                with self.assertRaisesRegex(AssertionError, "Free export limits differ"):
                    self.check_free_limit(broken)


if __name__ == "__main__":
    unittest.main(verbosity=2)
