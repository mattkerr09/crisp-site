#!/usr/bin/env python3
"""The home footer names who Crisp helps, without competing with the pricing section."""
from pathlib import Path
import re
import unittest

import faq_jsonld

SITE = Path(__file__).resolve().parent.parent
HOME = (SITE / "index.html").read_text(encoding="utf-8")
FOOTER_GUIDES = re.search(r'<section[^>]* id="common-jobs">.*?</section>', HOME, re.S)[0]
AUDIENCE = re.search(r'<p class="small">(.*?)</p>', FOOTER_GUIDES, re.S)[1]


class WhoIsItFor(unittest.TestCase):
    def test_the_audience_copy_is_in_the_footer_guide_section(self):
        self.assertLess(HOME.index("<footer>"), HOME.index(FOOTER_GUIDES))
        self.assertEqual(HOME.count(AUDIENCE), 1)
        self.assertNotIn("Who is Crisp for?", HOME)

    def test_the_copy_names_the_people_and_both_computers_and_keeps_videos_local(self):
        for needed in ("family", "old phone clips", "older cameras", "Mac", "Windows",
                       "videos stay on your computer"):
            self.assertIn(needed, AUDIENCE)

    def test_the_copy_states_no_price_or_discount_words(self):
        self.assertIsNone(re.search(r"\$|\d\s*%|\bsale\b|\boff\b|\bfree\b|\bprice\b", AUDIENCE, flags=re.I))

    def test_the_json_ld_repeats_the_visible_faq(self):
        self.assertEqual(faq_jsonld.rebuild(HOME)[0], HOME)


if __name__ == "__main__":
    unittest.main()
