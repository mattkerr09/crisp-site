#!/usr/bin/env python3
"""Home page FAQ: a 'Who is Crisp for?' answer sits right before the cost question, is repeated in the FAQ JSON-LD, and states no price."""
from pathlib import Path
import json
import re
import unittest

SITE = Path(__file__).resolve().parent.parent
HOME = (SITE / "index.html").read_text(encoding="utf-8")
WHO = "<summary>Who is Crisp for?</summary>"
COST = "<summary>What does it cost?</summary>"


def faq_answers():
    out = {}
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', HOME, flags=re.S):
        data = json.loads(block)
        if data.get("@type") == "FAQPage":
            for q in data["mainEntity"]:
                out[q["name"]] = q["acceptedAnswer"]["text"]
    return out


class WhoIsItFor(unittest.TestCase):
    def test_the_question_is_in_the_visible_faq_right_before_the_cost_question(self):
        self.assertEqual(HOME.count(WHO), 1)
        self.assertEqual(HOME.count(COST), 1)
        self.assertLess(HOME.index(WHO), HOME.index(COST))
        between = HOME[HOME.index(WHO):HOME.index(COST)]
        self.assertEqual(between.count("<details>"), 1, "another question sits between the two")

    def test_the_answer_names_the_people_and_both_computers_and_keeps_videos_local(self):
        answer = re.search(re.escape(WHO) + r"<p>(.*?)</p>", HOME, flags=re.S).group(1)
        for needed in ("family", "old phone clips", "older cameras", "Mac", "Windows", "never leave"):
            self.assertIn(needed, answer)

    def test_the_answer_states_no_price_or_discount_words(self):
        answer = re.search(re.escape(WHO) + r"<p>(.*?)</p>", HOME, flags=re.S).group(1)
        self.assertIsNone(re.search(r"\$|\d\s*%|\bsale\b|\boff\b|\bfree\b|\bprice\b", answer, flags=re.I))

    def test_the_json_ld_repeats_the_visible_answer(self):
        visible = re.search(re.escape(WHO) + r"<p>(.*?)</p>", HOME, flags=re.S).group(1)
        answers = faq_answers()
        self.assertIn("Who is Crisp for?", answers)
        self.assertEqual(re.sub(r"<[^>]+>", "", visible).strip(), answers["Who is Crisp for?"].strip())


if __name__ == "__main__":
    unittest.main()
