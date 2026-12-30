#!/usr/bin/env python3
"""Check the pricing Buy button and its sale label."""

import os
from pathlib import Path
import re
import subprocess
import unittest

import offer
import sale_clock

from gate_price_words import Document, Node


# RULES 101 and Astra 5f1d86a9 section 1, Dodo 20 Dec 04:36Z.
# Amount-only bundles and code-only sister offers omitted required terms.
SITE = Path(__file__).resolve().parents[1]
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)
OFFER_SPAN = '<span data-sale-offer hidden></span>'


class PricingBuySaleOffer(unittest.TestCase):
    def pricing_label(self):
        page = Path(os.environ.get("PRICING_PAGE", SITE / "pricing/index.html")).read_text(encoding="utf-8")
        with sale_clock.at(sale_clock.parse("2027-02-01T05:00:00Z")):
            page = offer.render_html(page, sale_clock.now())
        labels = [label for attrs, label in ANCHOR.findall(page)
                  if ' data-track="pricing-page-buy"' in attrs]
        self.assertEqual(len(labels), 1, "expected one pricing Buy button")
        self.assertEqual(sum("data-sale-offer" in node.attrs for node in Document(page).root.walk()), 1)
        return labels[0]

    def test_pricing_button(self):
        label = self.pricing_label()
        self.assertEqual(label, f"<span>Buy Crisp Pro{OFFER_SPAN}</span>")
        children = Document(label).root.children
        self.assertEqual([child.tag for child in children if isinstance(child, Node)], ["span"])

    def test_other_pages(self):
        for path in ("download/index.html", "w/index.html", "restored/index.html", "404.html", "ja/pricing/index.html"):
            with self.subTest(path=path):
                page = (SITE / path).read_text(encoding="utf-8")
                for _, label in ANCHOR.findall(page):
                    if "Buy Crisp Pro" in label:
                        self.assertNotIn("data-sale-offer", label)
        home = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertEqual(sum("data-sale-offer" in node.attrs for node in Document(home).root.walk()), 1)

    def test_visible_prices_and_bundle(self):
        with sale_clock.at(sale_clock.parse("2026-12-15T12:00:00Z")):
            path = Path(os.environ.get("PRICING_PAGE", SITE / "pricing/index.html"))
            html = offer.render_html(path.read_text(), sale_clock.now())
        result = subprocess.run(
            ["node", "--input-type=module", "-e", r"""
                import assert from 'node:assert/strict';
                import {readFileSync} from 'node:fs';
                import {existsSync} from 'node:fs';
                const {chromium} = await import(existsSync('../scripts/quiet_playwright.mjs')
                    ? '../scripts/quiet_playwright.mjs' : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
                const html = readFileSync(0, 'utf8');
                const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});  // nothing leaves this Mac
                try {
                    const page = await browser.newPage({viewport: {width: 375, height: 667}, offline: true});
                    await page.route('**/*', route => {
                        const url = new URL(route.request().url());
                        if (url.origin !== 'https://crisp.invalid') return route.abort();
                        if (url.pathname === '/pricing/') return route.fulfill({contentType: 'text/html', body: html});
                        if (['/style.css', '/sale-bar.js', '/track.js'].includes(url.pathname))
                            return route.fulfill({path: url.pathname.slice(1)});
                        return route.abort();
                    });
                    await page.clock.install();
                    await page.addInitScript(() => {
                        window.testTime = Date.parse('2026-12-12T12:00:00Z');
                        Date.now = () => window.testTime;
                    });
                    await page.goto('https://crisp.invalid/pricing/');
                    const buy = page.locator('[data-track="pricing-page-buy"]');
                    const bundle = page.locator('[data-track="pricing-page-bundle"]');
                    assert.equal(await buy.getAttribute('href'), 'https://crispvideo.app/buy/crisp?src=pricing-page');
                    assert.equal(await bundle.getAttribute('href'),
                        'https://kerr-affiliate-hub.kerrco.workers.dev/buy/bundle?src=crisp-pricing');
                    const links = () => page.locator('a').evaluateAll(nodes => nodes.map(a => a.href));
                    const original = await links();
                    await page.evaluate(() => crispNextSteps(document.querySelector('[data-track="pricing-page"]'), false));
                    const unlock = 'https://crispvideo.app/buy/crisp?src=pricing-after-download';
                    async function check(amount, label, note, total) {
                        assert.equal(await page.locator('.lede [data-launch-price]').innerText(), note ? note.split('. Then ')[0] + ', paid once.' : amount + ' once.');
                        assert.equal(await page.locator('.pbox-price').innerText(), amount + ' once');
                        assert.equal(await buy.innerText(), 'Buy Crisp Pro' + label);
                        assert.deepEqual(await page.locator('.pbox-change:not([hidden])').allInnerTexts(), note ? [note] : []);
                        assert.equal(await bundle.locator('[data-bundle-price]').innerText(), total);
                        assert.equal(await page.locator('.crisp-next-pro').innerText(), 'Free exports carry a small mark. Pro removes it' + (note ? ': ' + note.split('. Then ')[0].replace(/^Only /, 'only ') : '') + '.');
                        assert.equal(await page.locator('.crisp-next-buy').innerText(), 'Buy Crisp Pro' + (label || ', ' + amount + ' once'));
                        assert.deepEqual((await links()).sort(), [...original, unlock].sort());
                        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
                    }
                    async function advance(instant) {
                        await page.evaluate(t => { window.testTime = Date.parse(t); }, instant);
                        await page.evaluate(() => window.dispatchEvent(new Event('pageshow')));
                        await page.clock.fastForward(30000);
                    }
                    await check('$9.99', ', only $9.99 until December 24',
                        'Only $9.99 until December 24. Then $29.99.',
                        '50% off, only $48.50 until December 24');
                    await page.locator('.kc-sale [aria-label="Hide the sale bar"]').click();
                    await page.setViewportSize({width: 1280, height: 720});
                    await advance('2026-12-25T04:59:58.999Z');
                    await check('$9.99', ', only $9.99 until December 24',
                        'Only $9.99 until December 24. Then $29.99.',
                        '50% off, only $48.50 until December 24');
                    await advance('2026-12-25T04:59:59Z');
                    await check('$29.99', '', '', '$69 once');
                    await advance('2026-12-25T04:59:59.999Z');
                    await check('$29.99', '', '', '$69 once');
                    await advance('2026-12-25T05:00:00Z');
                    await check('$9.99', ', only $9.99 until January 31',
                        'Only $9.99 until January 31. Then $29.99.',
                        'only $34.99 until January 31. Then $69');
                    await advance('2027-01-01T05:00:00Z');
                    await check('$9.99', ', only $9.99 until January 31',
                        'Only $9.99 until January 31. Then $29.99.',
                        'only $34.99 until January 31. Then $69');
                    await advance('2027-02-01T04:59:58.999Z');
                    await check('$9.99', ', only $9.99 until January 31',
                        'Only $9.99 until January 31. Then $29.99.',
                        'only $34.99 until January 31. Then $69');
                    await advance('2027-02-01T04:59:59Z');
                    await check('$9.99', ', only $9.99 until January 31',
                        'Only $9.99 until January 31. Then $29.99.',
                        'only $34.99 until January 31. Then $69');
                    await advance('2027-02-01T04:59:59.999Z');
                    await check('$9.99', ', only $9.99 until January 31',
                        'Only $9.99 until January 31. Then $29.99.',
                        'only $34.99 until January 31. Then $69');
                    await advance('2027-02-01T05:00:00Z');
                    await check('$29.99', '', '', '$69 once');

                    const fallback = await browser.newPage({javaScriptEnabled: false, offline: true});
                    await fallback.route('**/*', route => route.abort());
                    await fallback.setContent(html);
                    assert.equal(await fallback.locator('.lede [data-launch-price]').innerText(), 'Only $9.99 until December 24, paid once.');
                    assert.equal(await fallback.locator('.pbox-price').innerText(), '$9.99 once');
                    assert.equal(await fallback.locator('[data-bundle-price]').innerText(), '50% off, only $48.50 until December 24');
                    assert.equal(await fallback.locator('[data-track="pricing-page-buy"]').innerText(), 'Buy Crisp Pro, only $9.99 until December 24');
                } finally {
                    await browser.close();
                }
            """],
            cwd=SITE, capture_output=True, text=True, input=html, timeout=45,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rendered_sale_label(self):
        label = self.pricing_label()
        result = subprocess.run(
            ["node", "-e", """
                const assert = require('node:assert/strict');
                const { offer, mount } = require('./sale-bar.js');
                const time = Date.parse('2026-12-10T12:00:00Z');
                assert.equal(offer(time, 'crisp'), 'Only $9.99 until December 24');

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
                         "Buy Crisp Pro, only $9.99 until December 24")


if __name__ == "__main__":
    unittest.main()
