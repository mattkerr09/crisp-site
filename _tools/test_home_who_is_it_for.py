#!/usr/bin/env python3
"""The home footer names who Crisp helps, and one closed question under the prices answers it in full.

The question left the page on 27 December 2026 so that nothing competed with the prices. The CEO brought it back on 29 December among the
facts an assistant quotes: closed, in the questions, below the prices.
"""
from pathlib import Path
import re
import unittest

import faq_jsonld

SITE = Path(__file__).resolve().parent.parent
HOME = (SITE / "index.html").read_text(encoding="utf-8")
GUIDES = re.search(r'<section id="common-jobs">.*?</section>', HOME, re.S)[0]
AUDIENCE = re.search(r'<p class="hero-future">(.*?)</p>', HOME, re.S)[1]


class WhoIsItFor(unittest.TestCase):
    # CEO, 30 December: the hero names the audience; the original Common jobs
    # section follows the FAQ and links to the guides for that audience.
    def test_the_audience_copy_and_guides_are_in_their_restored_sections(self):
        self.assertEqual(HOME.count(AUDIENCE), 1)
        self.assertLess(HOME.index(AUDIENCE), HOME.index('id="pricing"'))
        self.assertLess(HOME.index('id="faq"'), HOME.index(GUIDES))
        self.assertLess(HOME.index(GUIDES), HOME.index("<footer>"))
        self.assertIn('Old home videos', GUIDES)
        self.assertIn('Old film', GUIDES)

    def test_the_closed_family_question_is_below_the_prices(self):
        question = "<details><summary>Will it change my family's faces?</summary>"
        self.assertEqual(HOME.count(question), 1)
        self.assertGreater(HOME.index(question), HOME.index('id="faq"'))
        self.assertGreater(HOME.index('id="faq"'), HOME.index('id="pricing"'))

    def test_the_copy_names_the_people_and_both_computers_and_keeps_videos_local(self):
        self.assertIn("family’s old videos", AUDIENCE)
        self.assertIn("Your videos never leave your computer", AUDIENCE)
        self.assertIn("AI video upscaler and enhancer for Mac and PC, offline", HOME)
        self.assertIn("See a phone clip restored", HOME)

    def test_the_copy_states_no_price_or_discount_words(self):
        self.assertIsNone(re.search(r"\$|\d\s*%|\bsale\b|\boff\b|\bfree\b|\bprice\b", AUDIENCE, flags=re.I))

    def test_the_json_ld_repeats_the_visible_faq(self):
        self.assertEqual(faq_jsonld.rebuild(HOME)[0], HOME)


if __name__ == "__main__":
    unittest.main()
