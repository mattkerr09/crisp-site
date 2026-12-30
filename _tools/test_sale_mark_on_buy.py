#!/usr/bin/env python3
"""A Buy press carries sb=27 only from a page that says "27% off", never for the bundle, and never from Crisp's own one-price lines.

Matthew, 25 December 2026: the New Year sale on the sites is 27%. Copies of the app already out say 33% and are charged that, so the
checkout uses the 27% code only for a marked press. A mark from a page that says 33% would charge more than the page says.
"""
import json
from pathlib import Path
import re
import subprocess
import unittest

import offer
import strings_de

SITE = Path(__file__).resolve().parents[1]
HUB = "https://kerr-affiliate-hub.kerrco.workers.dev"
BUY = "https://crispvideo.app/buy/crisp?src=home"
SHARED = Path.home() / "ops/affiliate-hub/public/snippet.js"


def marked(cases):
    source = (SITE / "track.js").read_text(encoding="utf-8")
    body, = re.findall(r"\n  (function marked\(url\) \{.*?\n  \})\n", source, re.S)
    script = body + """
      ;var document; console.log(JSON.stringify(JSON.parse(process.argv[1]).map(([t, url]) => {
        document = {body: t === null ? null : {innerText: t}}; return marked(url); })))"""
    return json.loads(subprocess.check_output(["node", "-e", script, json.dumps(cases)]))


class SaleMark(unittest.TestCase):
    def test_every_language_and_moment(self):
        for lang in ("en", *offer.WORDS):
            for t in offer.TIMES:
                sale = offer.window(t)
                got, = marked([[offer.line(t, lang), BUY]])
                # Crisp has one fixed price since 30 December 2026: the checkout's own, with no code and so no mark.
                self.assertEqual(got, BUY, (lang, t))
                # With the percent it had before, the same press is marked in the New Year sale and in no other.
                with offer.old_prices():
                    got, = marked([[offer.line(t, lang), BUY]])
                self.assertEqual(got, BUY + ("&sb=27" if sale and sale["code"] == "NEWYEAR27" else ""), (lang, t))

    def test_a_page_that_still_says_33_is_never_marked(self):
        for text in ("33% off, only $12.73 until January 31. Then $19.", "50% off, only $9.50 until December 24. Then $13.87.",
                     "27% faster, 33% off", "$13.87", strings_de.money(offer.amount(offer.TIMES[-1]))):
            self.assertEqual(marked([[text, BUY]]), [BUY], text)
        # A page caught with both sales on it is not marked either, in any language: the lower price is charged.
        for lang in ("en", *offer.WORDS):
            with offer.old_prices():
                now = offer.line(offer.TIMES[-1], lang)
            for old in ("33% off, only $64.99", "33 % Rabatt, 12,73 $", "33% de desconto", "33\u00a0% de descuento", "33%オフ", "$26.13", "19,43 $"):
                self.assertEqual(marked([[now + "\n" + old, BUY]]), [BUY], (lang, old))

    def test_the_shared_script_agrees(self):
        # The real script that also runs on these pages, read from its own folder: a pasted copy went stale (audit 28.10).
        source = SHARED.read_text(encoding="utf-8")
        body, = re.findall(r"\n  (function shows27\(\) \{.*?\n  \})\n", source, re.S)
        self.assertIn('if (/^\\/buy\\//.test(u.pathname) && shows27()) u.searchParams.set("sb", "27");', source)

        def shared(texts):
            script = body + ";var document; console.log(JSON.stringify(JSON.parse(process.argv[1]).map(t => { document = {body: {innerText: t}}; return shows27(); })))"
            return json.loads(subprocess.check_output(["node", "-e", script, json.dumps(texts)]))

        # Every text one of our pages can show, in every language and at every moment of the sale.
        pages = {(lang, t): offer.line(t, lang) + " " + offer.bundle_text(t, *([lang] if lang != "en" else [])) for lang in ("en", *offer.WORDS) for t in offer.TIMES}
        ours = [link != BUY for link in marked([[text, BUY] for text in pages.values()])]
        for (key, text), said, mine in zip(pages.items(), shared(list(pages.values())), ours):
            self.assertFalse(mine or said, ("a page with Crisp's one price is marked", key, text))
        # Both scripts leave Outlier's fixed price unmarked and still recognize the old percentage copy.
        for t in offer.TIMES:
            newyear = (offer.window(t) or {}).get("code") == "NEWYEAR27"
            buy = HUB + "/buy/outlier"
            text = offer.offer_text("outlier", t)
            self.assertEqual([shared([text])[0], marked([[text, buy]])[0] != buy], [False] * 2, (t, text))
            with offer.old_prices():
                text = offer.offer_text("outlier", t)
            self.assertEqual([shared([text])[0], marked([[text, buy]])[0] != buy], [newyear] * 2, (t, text))
        # A lower price anywhere on the page wins: the press is not marked, so nobody pays more than the page says.
        with offer.old_prices():
            now = offer.offer_text("outlier", offer.TIMES[-1])
        self.assertEqual(shared([now + " 33% off", now + " $12.73", now + " $9.50", "27% faster"]), [False] * 4)

    def test_a_page_whose_text_cannot_be_read_still_opens_the_checkout(self):
        self.assertEqual(marked([[None, BUY], ["", BUY]]), [BUY, BUY])

    def test_which_links(self):
        text = offer.offer_text("outlier", offer.TIMES[-1])
        both = [HUB + "/buy/docket?src=ty", HUB + "/buy/outlier"]
        never = [HUB + "/buy/bundle?src=ty", HUB + "/owner/go?app=outlier&q=2847", "https://crispvideo.app/download/"]
        self.assertEqual(marked([[text, u] for u in both]), both)
        with offer.old_prices():
            text = offer.offer_text("outlier", offer.TIMES[-1])
        self.assertEqual(marked([[text, u] for u in both]), [HUB + "/buy/docket?src=ty&sb=27", HUB + "/buy/outlier?sb=27"])
        self.assertEqual(marked([[text, u] for u in never]), never)
        self.assertEqual(marked([[text, BUY + "&sb=27"]]), [BUY + "&sb=27"])

    def test_the_bundle_keeps_its_own_price(self):
        year = offer.TIMES[-1]
        self.assertEqual(offer.window(year)["code"], "NEWYEAR27")
        self.assertEqual(offer.bundle_text(year), "only $34.99 until January 31. Then $69")
        self.assertEqual(offer.checkout_cents()["bundle"], [6900, 4850, 3499])
        self.assertEqual(offer.checkout_cents()["crisp"], [2999, 999, 999])
        self.assertEqual(offer.checkout_cents()["outlier"], [3900, 1699, 1699])


if __name__ == "__main__":
    unittest.main()
