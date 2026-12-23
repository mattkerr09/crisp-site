#!/usr/bin/env python3
"""Check the homepage fixes and model guide links without a browser."""

from html import unescape
from pathlib import Path
import re
import unittest


SITE = Path(__file__).resolve().parents[1]


class BlindFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (SITE / "index.html").read_text()
        cls.pricing = cls.home.split('<section id="pricing"', 1)[1].split('</section>', 1)[0]

    def test_launcher_observes_the_hero(self):
        assistant = (SITE / "assistant.js").read_text()
        self.assertRegex(assistant, r'var hero = document\.querySelector\("\.hero"\)')
        self.assertRegex(assistant, r'\.observe\(hero\)')
        # Touching edges count as intersecting. At #pricing, the hero bottom is 0 on 390 px phones.
        self.assertRegex(assistant, r'\}\s*,\s*\{\s*rootMargin:\s*"-[1-9]\d*px[^"\n]*"\s*\}\)\.observe\(hero\)')

    def test_low_res_does_not_wrap(self):
        self.assertRegex(self.home, r'<h1\b[^>]*>[^\n]*<span class="nowrap">low-res</span>')
        self.assertRegex(self.home, r'\.h-xl \.nowrap\s*\{\s*white-space:\s*nowrap\s*;')

    def test_primary_button_ring(self):
        self.assertRegex(self.home, r'\.btn-primary:hover\s*,\s*\.btn-primary:focus-visible\s*\{'
                         r'[^}]*outline:\s*2px solid var\(--cyan\)\s*;')

    def test_pricing_intro_explains_the_licence(self):
        intro = re.search(r'<div class="head">.*?<p class="src">(.*?)</p>', self.pricing, re.S)
        self.assertIsNotNone(intro, "Missing pricing intro")
        prose = unescape(re.sub(r'<[^>]*>', '', intro[1]))
        prose = ' '.join(prose.split())
        self.assertEqual(prose,
                         "One licence covers up to 3 computers at a time, Mac or Windows. "
                         "Deactivate one to move it to another. Personal and commercial work are both "
                         "covered, as the licence terms say. And nothing is metered: no credits, no "
                         "render minutes, no monthly cap, no per-export fee. The only difference the "
                         "licence makes is that Pro removes the export mark and the 15-second limit "
                         "on enhanced exports, adds batch processing and, on Mac, includes Photo Max "
                         "and Video Max.")
        self.assertIn('<a href="/legal/terms/">the licence terms</a>', intro[1])

    def test_refund_stands_under_buy_in_the_price_box(self):
        # Since 2026-12-23 (CEO) the refund stands under the price box's own Buy, which sits right below the price.
        pro = self.pricing.split('<div class="tier pro ', 1)[1]
        self.assertRegex(pro, r'data-crisp-offer-line>[^<]*</p>\s*<a class="btn btn-primary" [^>]*data-track="pricing"[^>]*>'
                         r'Buy Crisp Pro</a>\s*<p class="tier-refund">30-day refund on Pro\.</p>\s*<p class="blurb">')
        self.assertRegex(pro, r'<p class="pricing-fine"><span class="mac-only req-desk">')
        self.assertEqual(self.pricing.count('30-day refund'), 1)

    def test_llms_lists_both_model_guides(self):
        llms = (SITE / "llms.txt").read_text()
        for name in ('realesr-general-x4v3', 'rife-v4-6'):
            with self.subTest(name=name):
                self.assertIn(f'](https://crispvideo.app/learn/{name}/):', llms)


if __name__ == "__main__":
    unittest.main()
