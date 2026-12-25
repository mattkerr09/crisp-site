#!/usr/bin/env python3
"""A Buy press carries sb=27 only from a page that says "27% off", and never for the bundle.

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
                want = BUY + ("&sb=27" if sale and sale["code"] == "NEWYEAR27" else "")
                self.assertEqual(got, want, (lang, t))

    def test_a_page_that_still_says_33_is_never_marked(self):
        for text in ("33% off, only $12.73 until January 31. Then $19.", "50% off, only $9.50 until December 24. Then $13.87.",
                     "27% faster, 33% off", "$13.87", strings_de.money(offer.amount(offer.TIMES[-1]))):
            self.assertEqual(marked([[text, BUY]]), [BUY], text)

    def test_a_page_whose_text_cannot_be_read_still_opens_the_checkout(self):
        self.assertEqual(marked([[None, BUY], ["", BUY]]), [BUY, BUY])

    def test_which_links(self):
        text = offer.line(offer.TIMES[-1])
        both = [HUB + "/buy/docket?src=ty", HUB + "/buy/outlier"]
        never = [HUB + "/buy/bundle?src=ty", HUB + "/owner/go?app=outlier&q=2847", "https://crispvideo.app/download/"]
        self.assertEqual(marked([[text, u] for u in both]), [HUB + "/buy/docket?src=ty&sb=27", HUB + "/buy/outlier?sb=27"])
        self.assertEqual(marked([[text, u] for u in never]), never)
        self.assertEqual(marked([[text, BUY + "&sb=27"]]), [BUY + "&sb=27"])

    def test_the_bundle_keeps_its_own_price(self):
        year = offer.TIMES[-1]
        self.assertEqual(offer.window(year)["code"], "NEWYEAR27")
        self.assertEqual(offer.bundle_text(year), "33% off, only $64.99 until January 31")
        self.assertEqual(offer.checkout_cents()["bundle"], [6900, 4850, 6499])
        self.assertEqual(offer.checkout_cents()["crisp"], [1900, 950, 1387])
        self.assertEqual(offer.checkout_cents()["outlier"], [3900, 1950, 2847])


if __name__ == "__main__":
    unittest.main()
