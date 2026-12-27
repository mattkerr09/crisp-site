#!/usr/bin/env python3
"""The "Sale ends in 1 day 16 hours" line on the home page and /pricing/: right words, right days, no jump, gone when the sale is.

CEO order of 2026-12-23. The line ran from 20 November to 3 December 2026 and nothing filled it after that. Its end comes from the
dates in sale-bar.js (offer.py writes them into the page), so this test reads the same dates and never types one of its own.
"""
import json
import re
import subprocess
import unittest
from datetime import timedelta
from pathlib import Path

import offer
import sale_clock

SITE = Path(__file__).resolve().parents[1]
PAGES = {"index.html": "hero-buy-btn", "pricing/index.html": "pricing-page-buy"}
NODE = r"""
import assert from 'node:assert/strict';
import {readFileSync, existsSync, statSync} from 'node:fs';
const {chromium} = await import(existsSync('../scripts/quiet_playwright.mjs')
    ? '../scripts/quiet_playwright.mjs' : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const input = JSON.parse(readFileSync(0, 'utf8'));
const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});  // nothing leaves this Mac
async function open(html, at, {bar = true, js = true, width = 1440, height = 900} = {}) {
    const page = await browser.newPage({viewport: {width, height}, javaScriptEnabled: js});
    await page.route('**/*', route => {
        const url = new URL(route.request().url()), file = '.' + url.pathname;
        if (url.origin !== 'https://crisp.invalid') return route.abort();
        if (url.pathname === '/page') return route.fulfill({contentType: 'text/html', body: html});
        if (url.pathname === '/sale-bar.js' && !bar) return route.abort();
        return existsSync(file) && statSync(file).isFile() ? route.fulfill({path: file}) : route.abort();
    });
    if (js) {
        await page.clock.install({time: at});
        // What the line says at the first paint, before any deferred file has run.
        await page.addInitScript(() => document.addEventListener('DOMContentLoaded', () => {
            window.early = document.querySelector('[data-sale-countdown]').textContent;
        }, {capture: true}));
    }
    await page.goto('https://crisp.invalid/page');
    return page;
}
const line = page => page.locator('[data-sale-countdown]');
const top = (page, track) => page.evaluate(t => {
    const buy = document.querySelector(`[data-track="${t}"]`);
    return buy.getBoundingClientRect().top;
}, track);
try {
    for (const {name, html, buy, times} of input.pages) {
        for (const {at, text} of times) {
            const page = await open(html, at);
            assert.equal(await line(page).count(), 1, name);
            assert.equal(await line(page).textContent(), text, `${name} at ${new Date(at).toISOString()}`);
            assert.equal(await line(page).isVisible(), !!text, name);
            assert.equal(await page.evaluate(() => early), text, `${name}: the line came after the first paint`);
            if (text) {
                const left = await page.locator('.kc-sale-left').textContent();
                assert.equal('Sale ends in ' + left, text + ' left', `${name}: the bar and the line disagree`);
            }
            await page.close();
        }
        const {end, during, words} = input;
        // An open tab: the line counts down, writes only when the words change, and is gone the moment the sale is.
        let page = await open(html, during);
        await page.evaluate(() => {
            window.writes = 0;
            new MutationObserver(list => writes += list.length)
                .observe(document.querySelector('[data-sale-countdown]'), {childList: true, characterData: true, subtree: true});
        });
        for (let i = 0; i < 3; i++) await page.evaluate(() => window.dispatchEvent(new Event('pageshow')));
        await page.locator(`[data-track="${buy}"]`).dispatchEvent('mousedown');
        assert.equal(await page.evaluate(() => writes), 0, `${name}: the line was rewritten with the same words`);
        await page.clock.fastForward(3600000);
        assert.notEqual(await line(page).textContent(), words, `${name}: the line stood still`);
        await page.clock.fastForward(end - during - 3600000);
        assert.equal(await line(page).isVisible(), false, `${name}: the line outlived the sale`);
        await page.close();
        // No script, or no sale file: no line and no gap.
        page = await open(html, during, {js: false});
        assert.equal(await line(page).isVisible(), false, `${name}: a line with scripts off`);
        await page.close();
        page = await open(html, during, {bar: false});
        await page.waitForFunction(() => document.querySelector('[data-sale-countdown]').hidden);
        assert.equal(await line(page).textContent(), '', `${name}: a line without the sale file`);
        await page.close();
        for (const [width, height] of [[390, 844], [1440, 900]]) {
            // A slow page is painted before the script at its end has run: Buy must already stand where it will stay.
            page = await open(html.replace(/<script data-crisp-offer>[\s\S]*?<\/script>/, ''), during, {width, height});
            const before = await top(page, buy);
            const proofBefore = name === 'index.html' ? await page.locator('#demo').boundingBox() : null;
            assert.equal(await line(page).textContent(), '');
            await page.close();
            page = await open(html, during, {width, height});
            const shown = await top(page, buy);
            assert.ok(Math.abs(shown - before) < 0.5, `${name} at ${width}: Buy jumped ${shown - before} px when the line came`);
            if (proofBefore) {
                const proofShown = await page.locator('#demo').boundingBox();
                assert.ok(Math.abs(proofShown.y - proofBefore.y) < 0.5, `${name} at ${width}: video controls moved`);
            }
            await page.evaluate(() => { document.querySelector("[data-sale-countdown]").style.display = "none"; });
            const added = shown - await top(page, buy);
            if (name === 'index.html') assert.ok(Math.abs(added) < 0.5, `${name} at ${width}: Buy moved ${added} px`);
            else assert.ok(added > 0 && added <= 40, `${name} at ${width}: Buy moved ${added} px`);
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${name} at ${width}: wider than the screen`);
            await page.close();
        }
    }
} finally { await browser.close(); }
"""


def millis(moment):
    return int(moment.timestamp() * 1000)


class SaleCountdown(unittest.TestCase):
    def test_the_line(self):
        ends = [w[1] for w in offer.WINDOWS]
        first, second = offer.WINDOWS
        day, hour, minute = 86400000, 3600000, 60000
        self.assertGreater(second[1] - second[0], offer.COUNTDOWN_DAYS * day)
        # The page's clock runs while it loads, so each moment sits half a minute from a change of words.
        times = [
            (first[1] - 14 * day - minute, ""), (first[1] - 14 * day + minute // 2, "Sale ends in 13 days 23 hours"),
            (first[1] - 40 * hour - minute // 2, "Sale ends in 1 day 16 hours"), (first[1] - 25 * hour - minute // 2, "Sale ends in 1 day 1 hour"),
            (first[1] - 5 * hour - 2.5 * minute, "Sale ends in 5 hours 2 minutes"), (first[1] - minute // 2, "Sale ends in 1 minute"),
            (first[1], ""), (second[0], ""), (second[0] + day, ""), (second[1] - 14 * day - minute, ""),
            (second[1] - 14 * day + minute // 2, "Sale ends in 13 days 23 hours"), (second[1] - 3 * day - minute // 2, "Sale ends in 3 days 0 hours"),
            (second[1], ""),
        ]
        during = first[1] - 40 * hour - minute // 2
        pages = []
        for name, buy in PAGES.items():
            source = (SITE / name).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r"<[a-z]+[^>]* data-sale-countdown[^>]* hidden[^>]*></", source)), 1, name)
            # The page as it is published while that countdown shows: its own prices, not the next sale's longer or shorter line.
            source = offer.render_html(source, sale_clock.parse("1970-01-01T00:00:00Z") + timedelta(milliseconds=during))
            pages.append(dict(name=name, html=source, buy=buy, times=[dict(at=at, text=text) for at, text in times]))
        result = subprocess.run(["node", "--input-type=module", "-e", NODE], cwd=SITE, text=True, capture_output=True, timeout=280,
                                input=json.dumps(dict(pages=pages, end=ends[0], during=during, words="Sale ends in 1 day 16 hours")))
        self.assertEqual(result.returncode, 0, result.stderr[-2500:])

    def test_only_these_two_pages_carry_it(self):
        found = {str(p.relative_to(SITE)) for p in offer.files(SITE)
                 if p.suffix == ".html" and "data-sale-countdown" in offer.BLOCKS.sub("", p.read_text(encoding="utf-8")).split("<body", 1)[-1]}
        self.assertEqual(found, set(PAGES))

    def test_the_switch_changes_nothing_else(self):
        for name in PAGES:
            source = (SITE / name).read_text(encoding="utf-8")
            for t in (offer.WINDOWS[0][1], offer.WINDOWS[1][0]):
                now = sale_clock.parse("1970-01-01T00:00:00Z") + timedelta(milliseconds=t)
                page = offer.render_html(source, now)
                self.assertRegex(page, r"data-sale-countdown[^>]* hidden[^>]*></", name)


if __name__ == "__main__":
    unittest.main()
