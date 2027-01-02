#!/usr/bin/env python3
"""Check the purchase copy, photo proof and December home page hold."""

from hashlib import sha256
import json
from pathlib import Path
import re
import unittest

import content_hash
from gate_price_words import Document, Node, normal
import sale_clock

SITE = Path(__file__).resolve().parents[1]
HOME_HOLD_END = sale_clock.parse("2027-01-14T16:00:00Z")
# Pin this job's join head; only the script stamp may differ.
HELD_HOME_SHA256 = "478454a070a03b4aeccebedf368901f84ab574f451655f6c8195abb785f0ae02"
PARTNER_LINK = (b'      <a href="https://kerrandcompanyholdings.com/affiliates/" '
                b'rel="nofollow noopener">Earn with us</a>\n')
HELD_CAT_SHA256 = "c637c165cc17e0ddba90cfd27c7251887545e4e7626c9f38ba8fdccd62e909b2"
ARTICLE = SITE / "best/free-video-upscaler-mac/index.html"


def elements(node):
    return [child for child in node.children if isinstance(child, Node)]


def by_class(root, name):
    return [node for node in root.walk() if name in node.attrs.get("class", "").split()]


class PricingBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Checked from the paired engine, with the same cap rendered from facts
        # in BuyerPages.test_generators_repeat_and_dates_agree.
        cls.cap = 15

    def check_export_copy(self, source, track):
        root = Document(source).root
        notes = by_class(root, "pbox-export-limit")
        self.assertEqual(len(notes), 1, "Expected one export note in the purchase box")
        note, = notes
        row, = [node for node in by_class(root, "pbox-actions") if note in elements(node)]
        buy, = [node for node in elements(row) if node.attrs.get("data-track") == track]
        self.assertIs(elements(row)[elements(row).index(buy) - 1], note, "Copy must be immediately above Buy")
        self.assertEqual(normal(note.text()), f"Free saves up to {self.cap} seconds of upscaled video, "
                         "with a small mark. Pro saves the whole video, no mark.")
        self.assertRegex(source, r"\.pbox-export-limit\s*\{[^}]*flex:\s*0 0 100%;[^}]*font-size:\s*1em;")

    def test_export_copy_and_wrong_limit(self):
        for slug in ("pricing", "download"):
            with self.subTest(page=slug):
                source = (SITE / slug / "index.html").read_text()
                track = slug + "-page-buy"
                self.check_export_copy(source, track)
                fault = source.replace(f"Free saves up to {self.cap} seconds", f"Free saves up to {self.cap + 1} seconds", 1)
                with self.assertRaises(AssertionError):
                    self.check_export_copy(fault, track)

    def check_phone_card(self, source):
        # Both pages need room for the export line. Download also has an
        # installer button and the currency note before Buy.
        styles = "\n".join(re.findall(r"<style>(.*?)</style>", source, re.S))
        self.assertRegex(styles, r"nav, h1, \[data-landing-box\]\s*\{\s*--head:\s*system-ui, sans-serif;\s*font-family:\s*var\(--head\);")
        phone = re.search(r"@media\s*\(max-width:\s*519px\)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", styles)
        self.assertIsNotNone(phone, "Missing compact phone layout above Buy")
        rules = phone[1]
        self.assertRegex(rules, r"\.pbox\[data-landing-box\]\s*\{[^}]*margin-top:\s*\.65rem;")
        self.assertRegex(rules, r"\.pbox \.pbox-name\s*\{[^}]*line-height:\s*1\.25;")
        self.assertRegex(rules, r"\.pbox \.pbox-actions \.btn\s*\{[^}]*min-height:\s*44px;")
        self.assertRegex(rules, r"\.pbox \.pbox-actions \.btn\s*\{[^}]*min-width:\s*0;[^}]*max-width:\s*100%;")

    def test_phone_card_on_both_pages_and_missing_styles(self):
        for slug in ("pricing", "download"):
            with self.subTest(page=slug):
                source = (SITE / slug / "index.html").read_text()
                self.check_phone_card(source)
                with self.assertRaises(AssertionError):
                    self.check_phone_card(source.replace("max-width: 519px", "max-width: 319px"))
                with self.assertRaises(AssertionError):
                    self.check_phone_card(source.replace("--head: system-ui", "--head: 'DM Sans'"))
                with self.assertRaises(AssertionError):
                    self.check_phone_card(source.replace(".pbox .pbox-actions", ".pricing-offer .pbox-actions"))

    def check_photo(self, source):
        root = Document(source).root
        proof, = by_class(root, "pricing-proof")
        box, = [node for node in root.walk() if "data-landing-box" in node.attrs]
        self.assertEqual(elements(box)[0].attrs.get("class"), "pbox-name")
        self.assertIs(elements(box)[1], proof)
        self.assertEqual(proof.tag, "figure")
        images = [[node.attrs.get(attr) for attr in ("src", "srcset", "width", "height", "alt")]
                  for node in proof.walk() if node.tag == "img"]
        self.assertEqual([normal(node.text()) for node in proof.walk() if node.tag == "span"],
                         ["Before: small photo", "After: Photo Max"])
        caption, = [node for node in proof.walk() if node.tag == "figcaption"]
        credit, = elements(caption)
        details = json.dumps([images, normal(caption.text()), credit.attrs], sort_keys=True).encode()
        self.assertEqual(sha256(details).hexdigest(), HELD_CAT_SHA256,
                         "Images, dimensions, alt text, caption or credit differ from the held homepage")

    def test_photo_matches_home_and_missing_image_size(self):
        source = (SITE / "pricing/index.html").read_text()
        self.check_photo(source)
        with self.assertRaises(AssertionError):
            self.check_photo(source.replace('width="640" height="720"', 'width="640"', 1))

    def check_article_copy(self, source):
        root = Document(source).root
        for position in ("strip", "top", "end"):
            track = f"pbox-{position}-buy"
            group, = [node for node in root.walk() if any(child.attrs.get("data-track") == track
                                                        for child in elements(node))]
            self.assertEqual(len(elements(group)), 1, f"{track}: the Buy link needs its own context")
            link, = elements(group)
            self.assertEqual(normal(link.text()), "Buy Pro")
            self.assertEqual(normal(group.text()), "Buy Pro for the whole video")
        self.assertEqual(source.count("for the whole video"), 3)

    def test_article_copy_and_missing_buy_context(self):
        source = ARTICLE.read_text()
        self.check_article_copy(source)
        with self.assertRaises(AssertionError):
            self.check_article_copy(source.replace(" for the whole video", "", 1))

    def test_buy_context_leaves_the_editorial_date_intact(self):
        source = ARTICLE.read_text()
        old = source.replace(" for the whole video</span>", "</span>")
        self.assertNotEqual(source, old)
        self.assertEqual(content_hash.hash_of(source), content_hash.hash_of(old))
        editorial_edit = source.replace("How this comparison works</h2>", "How this comparison works for the whole video</h2>")
        self.assertNotEqual(content_hash.hash_of(source), content_hash.hash_of(editorial_edit))

    def check_home(self, source, when):
        if when < HOME_HOLD_END:
            # The push gate allows one company link a page, so no partner link here.
            self.assertEqual(source.count(PARTNER_LINK), 0)
            original, count = re.subn(rb'(/home/home\.js\?v=)[\da-f]{8}(?=")', rb'\g<1>615b2542', source)
            self.assertEqual(count, 1)
            self.assertEqual(sha256(original).hexdigest(), HELD_HOME_SHA256,
                             "Other homepage content changed during the hold")

    def test_home_hold_and_planted_edit(self):
        source = (SITE / "index.html").read_bytes()
        self.check_home(source, sale_clock.now())
        edited = source + b"\n"
        with self.assertRaises(AssertionError):
            self.check_home(edited, sale_clock.parse("2027-01-14T15:59:59Z"))
        self.check_home(edited, HOME_HOLD_END)


if __name__ == "__main__":
    unittest.main()
