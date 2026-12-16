"""Check a sample price schedule and the shipped site without one."""
from contextlib import contextmanager
import json
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import landing_pages
import llms_txt
import offer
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
BEFORE = "2027-02-01T07:59:58Z"
LANGUAGES = ("de", "es", "pt-br", "ja")
SALE_WORDS = re.compile(r"Black Friday|% off|save \$|was \$|<(?:s|del)\b|line-through", re.I)


@contextmanager
def scheduled_facts():
    with tempfile.TemporaryDirectory() as folder:
        record = Path(folder) / "price_change.json"
        record.write_text(json.dumps(RECORD))
        with patch.object(llms_txt, "PRICE_CHANGE", record):
            yield dict(llms_txt.facts(), price=Decimal(RECORD["now"]))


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

    def test_optional_record(self):
        self.assertIsNone(self.facts["change"])
        self.assertEqual(llms_txt.change_note(self.facts), "")
        with scheduled_facts() as f:
            self.assertEqual(f["change"], dict(RECORD, now=Decimal("19"), then=Decimal("29")))

    def test_live_copy_and_plain_metadata(self):
        with scheduled_facts() as f, sale_clock.at(sale_clock.parse(BEFORE)), patch.object(llms_txt, "facts", return_value=f):
            self.assertTrue(llms_txt.change_live(f))
            self.assertEqual(llms_txt.price_copy(f), COPY)
            self.assertEqual(llms_txt.change_note(f), NOTE)
            self.assertEqual(llms_txt.price_short(f), "$19 once.")
            self.assertIn(f'data-full-price="$19 once.">{COPY}</span>', llms_txt.price_markup(f))
            for box in (product_box.box("top"), landing_pages.box("test", False)):
                self.assertIn(f'</p><p class="pbox-change">{NOTE}</p>', box)
                self.assertIsNone(SALE_WORDS.search(box))
            home = landing_pages.home_price_change(llms_txt.read("/"), f)
            self.assertIn(f'<p class="price-change">{NOTE}</p>', home)
            for generator in self.languages:
                with self.subTest(lang=generator.lang):
                    words = generator.words
                    expected = local_copy(generator, f["change"])
                    self.assertEqual(generator.price_copy(f), expected)
                    self.assertEqual(generator.price_short(f), words.PRICE_ONCE.format(price=words.money(f["price"])))
                    for slug in (generator.download_slug, generator.pricing_slug):
                        page = generator.page(slug, f)
                        self.assertIn(f"<p><small>{expected}</small></p>", page)
                        for meta in Document(page).elements("meta"):
                            self.assertNotIn(expected, meta.attrs.get("content") or "")

    def test_exact_cutoff_and_engine_price_afterward(self):
        home = llms_txt.read("/")
        with scheduled_facts() as f:
            # A schedule stays live through its last second (the master's endEdge) and is over at ends + 1 s.
            for last in (RECORD["ends"], "2027-02-01T07:59:59.999Z"):
                with self.subTest(last=last), sale_clock.at(sale_clock.parse(last)), \
                        patch.object(llms_txt, "facts", return_value=f):
                    self.assertTrue(llms_txt.change_live(f))
                    self.assertEqual(llms_txt.price_copy(f), COPY)
            for cutoff in ("2027-02-01T08:00:00Z", "2027-02-01T08:00:01Z"):
                with self.subTest(cutoff=cutoff), sale_clock.at(sale_clock.parse(cutoff)):
                    self.check_cutoff(f, home)

    def check_cutoff(self, f, home):
        with patch.object(llms_txt, "facts", return_value=f):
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
        with scheduled_facts() as f, sale_clock.at(sale_clock.parse(BEFORE)):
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
                self.assertIsNone(llms_txt.price_change())
                for bad_record in bad_records:
                    with self.subTest(record=bad_record):
                        target.write_text(bad_record)
                        with self.assertRaises(SystemExit):
                            llms_txt.price_change()

    def test_built_home_llms_and_pricing_page(self):
        home = llms_txt.read("/")
        # The Crisp price is the master's amount at this clock; data-full-price keeps the list price.
        now = sale_clock.now()
        price = llms_txt.money(self.facts["price"])
        shown = offer.money(offer.amount(now))
        plain = offer.sentence(now)
        doc = Document(home)
        hero = next(node for node in doc.root.walk() if "hero" in (node.attrs.get("class") or "").split())
        lede = next(node for node in hero.walk() if node.attrs.get("class") == "lede-price")
        self.assertEqual(normal(lede.text()), f"Free to use. Crisp Pro: {plain}")
        countdown = [node for node in lede.walk() if "data-sale-countdown" in node.attrs]
        self.assertEqual(len(countdown), 1)
        self.assertIn("hidden", countdown[0].attrs)
        self.assertEqual(countdown[0].text(), "")
        card = re.search(r'<div class="price grad-price">([^\n]+)</div>', home)
        self.assertIsNotNone(card, "Crisp Pro price card missing")
        self.assertEqual(card[1], f'<span data-launch-price data-full-price="{price}">{shown}</span> <small>once</small>')
        faq = next(node for node in doc.elements("details") if node.children[0].text() == "What does it cost?")
        self.assertIn(plain, faq.text())
        self.assertIn(plain, (llms_txt.SITE / "llms.txt").read_text())
        self.assertIn(plain, llms_txt.read("/pricing/"))

    def test_checkout_sale_prices_round_half_up(self):
        self.assertEqual(llms_txt.discounted_price(Decimal("10.05"), 50), "$5.03")
        self.assertEqual(llms_txt.discounted_price(Decimal("10"), 33), "$6.70")

    def test_shipped_boxes_and_price_language(self):
        with scheduled_facts() as f:
            texts = (COPY, NOTE, *(local_copy(gen, f["change"]) for gen in self.languages))
        now = sale_clock.now()
        window = offer.window(now)
        # priceValidUntil is allowed only while a master window is open, and then only as that window's end date.
        valid_until = {offer.day(window["ends"])} if window else set()
        price = offer.amount(now)
        local_prices = {gen.folder: gen.words.money(price) for gen in self.languages}
        boxes = 0
        paths = [path for path in llms_txt.SITE.rglob("*.html")
                 if all(not part.startswith((".", "_")) for part in path.relative_to(llms_txt.SITE).parts)]
        for path in [*paths, llms_txt.SITE / "llms.txt"]:
            with self.subTest(page=path.relative_to(llms_txt.SITE)):
                source = path.read_text()
                if path.suffix == ".html":
                    self.assertLessEqual(set(re.findall(r'"priceValidUntil"\s*:\s*"([^"]*)"', source)), valid_until)
                for copy in texts:
                    self.assertNotIn(copy, source)
                # No hand-written price-change note: the only such paragraph is the master's offer line.
                lang = offer.language(source)
                for match in re.finditer(r'<p class="(pbox-change|price-change)"[^>]*>.*?</p>', source):
                    self.assertEqual(match[0], offer.paragraph(now, lang, match[1]))
                self.assertNotRegex(source, r'class="(?:pbox-change|price-change)"(?![^>]*data-crisp-offer-line)')
                folder = path.relative_to(llms_txt.SITE).parts[0]
                amount = local_prices.get(folder, llms_txt.money(price))
                for match in re.finditer(r'<aside class="pbox"[^>]*>(.*?)</aside>', source, re.S):
                    box = match.group(1)
                    self.assertRegex(box, rf'<span class="pbox-amt"[^>]*>{re.escape(amount)}</span>')
                    if folder not in local_prices:
                        boxes += 1
        self.assertGreaterEqual(boxes, 229)


if __name__ == "__main__":
    unittest.main(verbosity=2)
