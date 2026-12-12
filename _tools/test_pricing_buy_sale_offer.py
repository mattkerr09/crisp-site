#!/usr/bin/env python3
"""Check the pricing Buy button and its sale label."""

import os
from pathlib import Path
import re
import subprocess
import unittest

from gate_price_words import Document, Node


SITE = Path(__file__).resolve().parents[1]
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
OFFER_SPAN = '<span data-sale-offer hidden></span>'


class PricingBuySaleOffer(unittest.TestCase):
    def pricing_label(self):
        page = Path(os.environ.get("PRICING_PAGE", SITE / "pricing/index.html")).read_text(encoding="utf-8")
        labels = [label for attrs, label in ANCHOR.findall(page)
                  if ' data-track="pricing-page-buy"' in attrs]
        self.assertEqual(len(labels), 1, "expected one pricing Buy button")
        self.assertEqual(page.count("data-sale-offer"), 1)
        return labels[0]

    def test_pricing_button(self):
        label = self.pricing_label()
        self.assertEqual(label, f"<span>Buy Crisp Pro{OFFER_SPAN}</span>")
        children = Document(label).root.children
        self.assertEqual([child.tag for child in children if isinstance(child, Node)], ["span"])

    def test_other_pages(self):
        for path in ("download/index.html", "w/index.html", "404.html", "ja/pricing/index.html"):
            with self.subTest(path=path):
                page = (SITE / path).read_text(encoding="utf-8")
                for _, label in ANCHOR.findall(page):
                    if "Buy Crisp Pro" in label:
                        self.assertNotIn("data-sale-offer", label)
        home = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertEqual(sum("data-sale-offer" in node.attrs for node in Document(home).root.walk()), 1)

    def test_rendered_sale_label(self):
        label = self.pricing_label()
        result = subprocess.run(
            ["node", "-e", """
                const assert = require('node:assert/strict');
                const { offer, mount } = require('./sale-bar.js');
                const time = Date.parse('2026-12-10T12:00:00Z');
                assert.equal(offer(time, 'crisp'), '50% off, $14.50 until December 31');

                const span = { textContent: '', hidden: true };
                Date.now = () => time;
                mount({
                    document: {
                        currentScript: { getAttribute: () => 'crisp' },
                        querySelectorAll(selector) {
                            return selector === '[data-sale-offer]' ? [span] : [];
                        },
                    },
                    sessionStorage: { getItem: () => '1' },
                    setInterval() {},
                });
                assert.equal(span.hidden, false);
                process.stdout.write(span.textContent);
            """],
            cwd=SITE, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Document(label.replace(OFFER_SPAN, result.stdout)).root.text(),
                         "Buy Crisp Pro, 50% off, $14.50 until December 31")


if __name__ == "__main__":
    unittest.main()
