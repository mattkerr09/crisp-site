#!/usr/bin/env python3
"""Check the homepage fixes and model guide links without a browser."""

from pathlib import Path
import re
import unittest

from gate_lang import Document


SITE = Path(__file__).resolve().parents[1]


class BlindFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (SITE / "index.html").read_text()
        cls.css = (SITE / "home/home.css").read_text()
        cls.pricing = cls.home.split('<section id="pricing"', 1)[1].split('</section>', 1)[0]

    def test_launcher_observes_the_hero(self):
        assistant = (SITE / "assistant.js").read_text()
        self.assertRegex(assistant, r'var hero = document\.querySelector\("\.hero"\)')
        self.assertRegex(assistant, r'\.observe\(hero\)')
        # Touching edges count as intersecting. At #pricing, the hero bottom is 0 on 390 px phones.
        self.assertRegex(assistant, r'\}\s*,\s*\{\s*rootMargin:\s*"-[1-9]\d*px[^"\n]*"\s*\}\)\.observe\(hero\)')

    def test_home_headline_fits_the_opening(self):
        heading, = Document(self.home).elements("h1")
        self.assertEqual(heading.text(), "Old, low-res video, made sharp. On your computer.")
        self.assertRegex(self.css, r'\.opening h1\s*\{[^}]*font-size: clamp\(')

    def test_primary_button_ring(self):
        self.assertRegex(self.css, r'\.btn-primary:hover\s*,[^{}]*\.btn-primary:focus-visible\s*\{'
                         r'[^}]*outline:\s*3px solid var\(--touch\)\s*;')

    def test_pricing_explains_the_licence(self):
        pricing = Document(self.pricing)
        terms, = (link for link in pricing.elements("a") if link.attrs.get("href") == "/legal/terms/")
        item, = (node for node in pricing.elements("li") if terms in list(node.walk()))
        self.assertIn("personal and commercial work on up to three computers at once, Mac or Windows", item.text())
        prose = pricing.root.text()
        for right in ("Enhanced videos at full length.", "No mark.", "Batch processing", "Photo Max and Video Max"):
            self.assertIn(right, prose)

    def test_refund_stands_under_buy_in_the_price_box(self):
        self.assertRegex(self.pricing, r'data-crisp-offer-line>[^<]*</p>\s*<a class="btn btn-primary" [^>]*data-track="pricing"[^>]*>'
                         r'Buy Crisp Pro</a>\s*<p class="tier-refund">30-day refund on Pro\.</p>')
        self.assertEqual(self.pricing.count('30-day refund'), 1)

    def test_llms_lists_both_model_guides(self):
        llms = (SITE / "llms.txt").read_text()
        for name in ('realesr-general-x4v3', 'rife-v4-6'):
            with self.subTest(name=name):
                self.assertIn(f'](https://crispvideo.app/learn/{name}/):', llms)


if __name__ == "__main__":
    unittest.main()
