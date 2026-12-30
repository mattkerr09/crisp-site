#!/usr/bin/env python3
"""Check the model-name learn pages and their links without the network."""

from html import unescape
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import offer
from product_box import BOX
from test_head_terms_1 import jaccard, prose, shingles
from test_measured_answers import DATE_NS, visible

SITE = Path(__file__).resolve().parent.parent
ORIGIN = "https://crispvideo.app"
PAGES = {
    "realesr-general-x4v3": ("realesr-general-x4v3", "what-the-denoise-setting-does"),
    "rife-v4-6": ("RIFE v4.6", "what-is-frame-interpolation"),
}
ERROR = '"only rife-v4 model support custom numframe and timestep"'
MEASURED = re.compile(r'<section id="what-we-measured">(.*?)</section>', re.S)
SOURCE = re.compile(r'<!-- (backend-crisp-engine-[a-z]+-py-line-\d+):begin -->'
                    r'\s*\S.*?<!-- \1:end -->', re.S)
CURRENCY = re.compile(r"[$€£¥]\s*\d|\b(?:USD|CAD|GBP|EUR)\s*\d|\d\s*(?:USD|CAD|GBP|EUR)\b", re.I)
FOUNDING_MOUNT = re.compile(r'(?<=<body>\n)<div data-founding[^>]*></div>\n')


def link_count(raw, route):
    urls = [urlsplit(href) for href, _ in visible(raw).links]
    return sum(url.netloc in ("", "crispvideo.app") and url.path == route for url in urls)


class ModelNamePages(unittest.TestCase):
    def test_articles(self):
        hub = (SITE / "learn/index.html").read_text()
        footer = re.compile(rb"<footer>.*?</footer>", re.S)
        reference_footer, = footer.findall((SITE / "learn/what-is-frame-interpolation/index.html").read_bytes())
        locs = [node.text for node in ET.parse(SITE / "sitemap.xml").findall(f".//{DATE_NS}loc")]
        for slug, (term, parent) in PAGES.items():
            route = f"/learn/{slug}/"
            parent_route = f"/learn/{parent}/"
            path = SITE / route.lstrip("/") / "index.html"
            with self.subTest(page=route):
                self.assertTrue(path.is_file(), f"Missing page {route}")
                page = path.read_bytes()
                self.assertEqual(page.count(b"</footer>"), 1, "Expected one footer")
                self.assertEqual(page.count(b"data-kco"), 1, "Expected one company block")
                self.assertEqual(footer.findall(page), [reference_footer])
                raw = page.decode("utf-8")
                title, = re.findall(r"<title>(.*?)</title>", raw, re.S)
                h1, = re.findall(r"<h1\b[^>]*>(.*?)</h1>", raw, re.S)
                self.assertIn(term, visible(title).text)
                self.assertIn(term, visible(h1).text)
                if slug == "realesr-general-x4v3":
                    self.assertRegex(f"{title} {h1}", r"WDN|wdn-x4v3")
                else:
                    headings = re.findall(r"<h2\b[^>]*>(.*?)</h2>", raw, re.S)
                    self.assertTrue(any(ERROR in visible(h).text for h in headings), headings)

                measured = MEASURED.search(raw)
                self.assertIsNotNone(measured, "Missing measured section")
                self.assertIn("What we measured", visible(measured[1]).text)
                self.assertRegex(measured[1], SOURCE)
                self.assertRegex(measured[1], r'<time datetime="\d{4}-\d{2}-\d{2}">')

                self.assertCountEqual(BOX.findall(raw), ["top", "end"], 'Expected one data-pbox of each kind')
                # The founding mount was retired when the sale ended (2026-12-03); strip one if a page still has it.
                # offer.py writes two generated blocks (a style and scripts) that carry the price table as data.
                article = BOX.sub("", FOUNDING_MOUNT.sub("", offer.BLOCKS.sub("", raw), count=1))
                self.assertNotRegex(offer.BAR_KEY.sub("", unescape(article)), CURRENCY)
                self.assertEqual(link_count(hub, route), 1)
                self.assertEqual(locs.count(ORIGIN + route), 1)
                self.assertEqual(link_count(raw, parent_route), 1)
                parent_raw = (SITE / parent_route.lstrip("/") / "index.html").read_text()
                self.assertEqual(link_count(parent_raw, route), 1)

    def test_distinctness(self):
        pages = {}
        for path in sorted(SITE.rglob("*.html")):
            rel = path.relative_to(SITE)
            if any(part.startswith((".", "_")) or part == "node_modules" for part in rel.parts):
                continue
            pages[rel.as_posix()] = shingles(prose(path.read_text(), whole=True))
        for slug in PAGES:
            name = f"learn/{slug}/index.html"
            with self.subTest(page=name):
                if name not in pages:
                    continue  # test_articles reports a missing page
                score, closest = max((jaccard(pages[name], other), peer)
                                     for peer, other in pages.items() if peer != name)
                print(f"{name}: {len(pages) - 1} peers; max 5-word Jaccard {score:.6f} with {closest}",
                      flush=True)
                self.assertLess(score, 0.5)


if __name__ == "__main__":
    unittest.main()
