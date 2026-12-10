#!/usr/bin/env python3
"""Check the home hero Buy button and its sale label."""

from pathlib import Path
import re
import subprocess
import unittest


SITE = Path(__file__).resolve().parents[1]
HREF = "https://crispvideo.app/buy/crisp?src=home-hero-btn"
OLD_LINK = (
    '<a href="https://crispvideo.app/buy/crisp?src=home-hero" '
    'data-track="hero-buy" rel="nofollow">Buy Pro</a>'
)
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)


class HomeHeroBuyButton(unittest.TestCase):
    def check_button(self, page):
        rows = re.findall(r'<div class="cta">(.*?)</div>', page, re.S)
        hero_rows = [row for row in rows if 'data-track="hero"' in row and "Download for Mac" in row]
        self.assertEqual(len(hero_rows), 1, "expected one Mac download row")
        anchors = ANCHOR.findall(hero_rows[0])
        buy = [i for i, (attrs, _) in enumerate(anchors) if 'data-track="hero-buy-btn"' in attrs]
        self.assertEqual(len(buy), 1, "expected one Buy button in the Mac download row")
        mac = next(i for i, (attrs, _) in enumerate(anchors) if 'data-track="hero"' in attrs)
        self.assertEqual(buy[0], mac + 1)
        attrs, label = anchors[buy[0]]
        self.assertIn(f'href="{HREF}"', attrs)
        self.assertEqual(page.count(HREF), 1)
        self.assertRegex(attrs, r"\bdata-crisp-checkout\b")
        self.assertIn('rel="nofollow"', attrs)
        classes = re.search(r'class="([^"]*)"', attrs)
        self.assertIsNotNone(classes)
        self.assertIn("btn", classes[1].split())
        self.assertNotIn("btn-ghost", classes[1].split())
        self.assertEqual(label, 'Buy Crisp Pro, $29 once<span data-sale-offer hidden></span>')
        self.assertNotRegex(attrs + label, r"\b(?:HOLIDAY|NEWYEAR|off)\b|\u2014|&mdash;")
        self.assertEqual(page.count(OLD_LINK), 1)

    def test_static_button(self):
        self.check_button((SITE / "index.html").read_text(encoding="utf-8"))

    def test_missing_button_is_rejected(self):
        page = (SITE / "index.html").read_text(encoding="utf-8")
        without_button = ANCHOR.sub(lambda match: "" if HREF in match[1] else match[0], page)
        self.assertNotEqual(page, without_button)
        with self.assertRaisesRegex(AssertionError, "expected one Buy button"):
            self.check_button(without_button)

    def test_checkout_keeps_source(self):
        result = subprocess.run(
            ["node", "-e", r"""
                const assert = require('node:assert/strict');
                const fs = require('node:fs');
                const vm = require('node:vm');
                const page = fs.readFileSync('index.html', 'utf8');
                const script = [...page.matchAll(/<script>([\s\S]*?)<\/script>/g)]
                    .find(([, source]) => source.includes('var CRISP_CHECKOUT_URL'))[1];
                const links = [...page.matchAll(/<a\b[^>]*\bdata-crisp-checkout\b[^>]*>/g)]
                    .map(([tag]) => ({
                        href: tag.match(/\bhref="([^"]+)"/)[1],
                        getAttribute() { return tag.match(/\bdata-track="([^"]+)"/)[1]; },
                        setAttribute(name, value) { this[name] = value; },
                        removeAttribute() {},
                    }));
                const original = links.map(link => link.href);
                assert.ok(original.includes(process.argv[1]));
                const document = {
                    querySelectorAll(selector) {
                        return selector === '[data-crisp-checkout]' ? links : [];
                    },
                };
                vm.runInNewContext(script, { document, URL });
                assert.deepEqual(links.map(link => link.href), original);
            """, HREF],
            cwd=SITE, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sale_label(self):
        result = subprocess.run(
            ["node", "-e", """
                const assert = require('node:assert/strict');
                const { offer } = require('./sale-bar.js');
                const holiday = Date.UTC(2026, 11, 20);
                assert.equal(offer(holiday, 'crisp'), '50% off, $14.50 until December 31');
                assert.equal(offer(Date.UTC(2027, 0, 5), 'crisp'), '33% off, $19.43 until January 31');
                assert.equal(offer(Date.UTC(2027, 1, 5), 'crisp'), '');
                assert.equal(offer(Date.UTC(2026, 11, 5), 'crisp'), '');
                assert.equal(offer(holiday, 'stitchograph'), '');
            """],
            cwd=SITE, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
