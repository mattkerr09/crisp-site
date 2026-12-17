import re
import unittest
from pathlib import Path

import site_score_fixes as fixes

SITE = Path(__file__).resolve().parent.parent
NAMES = ("dmsans-latin.woff2", "bricolage-700.woff2")


def tag(name):
    return '<link rel="preload" href="/fonts/%s" as="font" type="font/woff2" crossorigin>' % name


class PagesPreloadTheirFonts(unittest.TestCase):
    def test_every_page_with_the_stylesheet_preloads_both_fonts_before_it(self):
        checked = 0
        for path in sorted(SITE.rglob("*.html")):
            if {"_tools", ".githooks"} & set(path.relative_to(SITE).parts):
                continue
            page = path.read_text(encoding="utf-8")
            if "/style.css" not in page:
                continue
            checked += 1
            first_sheet = page.find('<link rel="stylesheet"')
            for name in NAMES:
                self.assertEqual(page.count(tag(name)), 1, f"{path.relative_to(SITE)} must preload {name} once")
                if first_sheet != -1:
                    self.assertLess(page.find(tag(name)), first_sheet, f"{path.relative_to(SITE)}: {name} after the stylesheet")
        self.assertGreater(checked, 150)

    def test_the_step_is_a_fixed_point_and_adds_only_what_is_missing(self):
        page = '<html><head><link rel="preload" href="/fonts/dmsans-latin.woff2" as="font" type="font/woff2" crossorigin><link rel="preload" href="/fonts/bricolage-500.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="/style.css"></head></html>'
        once = fixes.add_font_preloads(page)
        self.assertEqual(once.count("dmsans-latin.woff2"), 1)
        for name in NAMES:
            self.assertEqual(once.count(tag(name)), 1)
        self.assertEqual(once.count(tag("bricolage-500.woff2")), 1)
        self.assertEqual(fixes.add_font_preloads(once), once)

    def test_a_page_without_the_stylesheet_gets_nothing(self):
        stub = "<html><head><title>x</title></head><body>redirect</body></html>"
        self.assertEqual(fixes.add_font_preloads(stub), stub)


if __name__ == "__main__":
    unittest.main()
