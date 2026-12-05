"""Offline checks for the January 31 price line and its cutoff."""
import json
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import landing_pages
import llms_txt
import product_box
import sale_clock
from gate_lang import Document, normal
from lang_pages import LanguagePages


RECORD = {
    "now": "19",
    "then": "29",
    "ends": "2027-02-01T07:59:59Z",
    "approved": "Matthew Kerr, card answer 2026-12-05 about 00:40Z: $19 through January 31, $29 from February 1",
}
COPY = "$19 once through January 31. Then $29."
NOTE = "Through January 31. Then $29."
LANGUAGES = ("de", "es", "pt-br", "ja")
SALE_WORDS = re.compile(r"Black Friday|% off|save \$|was \$|<(?:s|del)\b|line-through", re.I)


def local_copy(generator, change):
    words = generator.words
    return words.CHANGE_COPY.format(price=words.money(change["now"]), ends=generator.last_day(change["ends"]),
                                   then=words.money(change["then"]))


class PriceChangeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        landing_pages.prepare_facts()
        cls.facts = llms_txt.facts()
        cls.languages = [LanguagePages(lang) for lang in LANGUAGES]

    def test_approved_record_matches_engine(self):
        self.assertEqual(json.loads(llms_txt.PRICE_CHANGE.read_text()), RECORD)
        engine = llms_txt.engine_amount(llms_txt.engine_source(), "PRICE_USD")
        self.assertEqual(self.facts["change"], dict(RECORD, now=engine, then=Decimal("29")))
        self.assertEqual(engine, Decimal(RECORD["now"]))

    def test_live_copy_and_plain_metadata(self):
        f = self.facts
        self.assertEqual(llms_txt.price_copy(f), COPY)
        self.assertEqual(llms_txt.change_note(f), NOTE)
        self.assertEqual(llms_txt.price_short(f), "$19 once.")
        self.assertIn(f'data-full-price="$19 once.">{COPY}</span>', llms_txt.price_markup(f))
        for generator in self.languages:
            with self.subTest(lang=generator.lang):
                words = generator.words
                self.assertEqual(generator.price_copy(f), local_copy(generator, f["change"]))
                self.assertEqual(generator.price_short(f), words.PRICE_ONCE.format(price=words.money(f["price"])))
        just_before = sale_clock.parse("2027-02-01T07:59:58Z")
        self.assertTrue(llms_txt.change_live(f, when=just_before))

    def test_exact_cutoff_and_engine_price_afterward(self):
        f = self.facts
        home = llms_txt.read("/")
        for cutoff in (RECORD["ends"], "2027-02-01T08:00:00Z"):
            with self.subTest(cutoff=cutoff), sale_clock.at(sale_clock.parse(cutoff)):
                self.assertEqual(llms_txt.price_copy(f), "$19 once.")
                self.assertEqual(llms_txt.change_note(f), "")
                self.assertNotIn("pbox-change", product_box.box("top"))
                self.assertNotIn("pbox-change", landing_pages.box("test", False))
                for generator in self.languages:
                    words = generator.words
                    plain = words.PRICE_ONCE.format(price=words.money(f["price"]))
                    self.assertEqual(generator.price_copy(f), plain)
                    for slug in (generator.download_slug, generator.pricing_slug):
                        self.assertNotIn(local_copy(generator, f["change"]), generator.page(slug, f))
                moved = dict(f, price=f["change"]["then"])
                rebuilt_home = landing_pages.home_price_change(home, moved)
                self.assertEqual(llms_txt.price_copy(moved), "$29 once.")
                self.assertIn('data-full-price="$29 once.">$29 once.</span>', rebuilt_home)
                self.assertNotIn(COPY, rebuilt_home)
                self.assertNotIn('class="price-change"', rebuilt_home)

    def test_bare_other_price_and_bundle_stay_plain(self):
        f = self.facts
        for other in ({"price": f["price"], "ends": f["ends"]}, dict(f, price=Decimal("41")),
                      landing_pages.bundle_facts()):
            expected = llms_txt.PRICE_ONCE.format(price=llms_txt.money(other["price"]))
            self.assertEqual(llms_txt.price_copy(other), expected)
            self.assertEqual(llms_txt.change_note(other), "")
            for generator in self.languages:
                words = generator.words
                self.assertEqual(generator.price_copy(other),
                                 words.PRICE_ONCE.format(price=words.money(other["price"])))

    def test_bad_records_fail(self):
        missing_key = dict(RECORD)
        del missing_key["approved"]
        bad_records = ("{", json.dumps(missing_key), json.dumps(dict(RECORD, then="19")),
                       json.dumps(dict(RECORD, then="18")), json.dumps(dict(RECORD, now="price")),
                       json.dumps(dict(RECORD, now="NaN")), json.dumps(dict(RECORD, ends="January")))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "price_change.json"
            with patch.object(llms_txt, "PRICE_CHANGE", target):
                with self.assertRaises(SystemExit):
                    llms_txt.price_change()
                for bad_record in bad_records:
                    with self.subTest(record=bad_record):
                        target.write_text(bad_record)
                        with self.assertRaises(SystemExit):
                            llms_txt.price_change()

    def test_built_home_llms_and_language_pages(self):
        home = llms_txt.read("/")
        doc = Document(home)
        hero = next(node for node in doc.root.walk() if "hero" in (node.attrs.get("class") or "").split())
        lede = next(node for node in hero.walk() if node.attrs.get("class") == "lede-price")
        self.assertEqual(normal(lede.text()), f"Free to use. Crisp Pro: {COPY}")
        countdown = [node for node in lede.walk() if "data-sale-countdown" in node.attrs]
        self.assertEqual(len(countdown), 1)
        self.assertIn("hidden", countdown[0].attrs)
        self.assertEqual(countdown[0].text(), "")
        card = re.search(r'<div class="price grad-price">[^\n]+</div>\s*([^\n]+)', home)
        self.assertIsNotNone(card, "Crisp Pro price card missing")
        self.assertEqual(card[1], f'<p class="price-change">{NOTE}</p>')
        faq = next(node for node in doc.elements("details") if node.children[0].text() == "What does it cost?")
        self.assertIn(COPY, faq.text())
        self.assertIn(COPY, (llms_txt.SITE / "llms.txt").read_text())
        self.assertIn(COPY, llms_txt.read("/pricing/"))
        for generator in self.languages:
            expected = local_copy(generator, self.facts["change"])
            for name in generator.FULL_PAGES:
                with self.subTest(page=name):
                    source = (llms_txt.SITE / name).read_text()
                    self.assertIn(f"<p><small>{expected}</small></p>", source)
                    for meta in Document(source).elements("meta"):
                        self.assertNotIn(expected, meta.attrs.get("content") or "")

    def test_shipped_boxes_and_price_language(self):
        texts = (COPY, NOTE, *(local_copy(gen, self.facts["change"]) for gen in self.languages))
        adjacent = re.compile(r"[^<>\n]{0,120}(?:" + "|".join(map(re.escape, texts)) + r")[^<>\n]{0,120}")
        boxes = 0
        paths = [path for path in llms_txt.SITE.rglob("*.html")
                 if all(not part.startswith((".", "_")) for part in path.relative_to(llms_txt.SITE).parts)]
        for path in [*paths, llms_txt.SITE / "llms.txt"]:
            with self.subTest(page=path.relative_to(llms_txt.SITE)):
                source = path.read_text()
                if path.suffix == ".html":
                    self.assertNotIn("priceValidUntil", source)
                local = path.relative_to(llms_txt.SITE).parts[0] in LANGUAGES
                for match in re.finditer(r'<aside class="pbox"[^>]*>(.*?)</aside>', source, re.S):
                    box = match.group(1)
                    self.assertEqual(box.count('class="pbox-change"'), 0 if local else 1)
                    if not local:
                        self.assertTrue(f'</p><p class="pbox-change">{NOTE}</p>' in box)
                        boxes += 1
                for match in adjacent.finditer(source):
                    self.assertIsNone(SALE_WORDS.search(match[0]))
                    # Catch tags and styles that wrap the line itself.
                    if path.suffix == ".html":
                        around = source[max(0, match.start() - 160):match.end() + 8]
                        self.assertIsNone(SALE_WORDS.search(around))
        self.assertGreaterEqual(boxes, 229)


if __name__ == "__main__":
    unittest.main(verbosity=2)
