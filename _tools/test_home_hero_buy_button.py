#!/usr/bin/env python3
"""Check the home hero Buy button and its sale label."""

from pathlib import Path
import re
import subprocess
import unittest

import offer
import sale_clock


# RULES 101 and Astra 5f1d86a9 section 1, Dodo 20 Dec 04:36Z.
# Amount-only bundles and code-only sister offers omitted required terms.
SITE = Path(__file__).resolve().parents[1]
HREF = "https://crispvideo.app/buy/crisp?src=home-hero-btn"
OLD_LINK = (
    '<a href="https://crispvideo.app/buy/crisp?src=home-hero" '
    'data-track="hero-buy" rel="nofollow" aria-label="Buy Pro, main section">Buy Pro</a>'
)
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S)


class HomeHeroBuyButton(unittest.TestCase):
    def check_button(self, page):
        with sale_clock.at(sale_clock.parse("2027-02-01T05:00:00Z")):
            page = offer.render_html(page, sale_clock.now())
        rows = re.findall(r'<div class="cta">(.*?)</div>', page, re.S)
        hero_rows = [row for row in rows if 'data-track="hero"' in row and "Download free for Mac" in row]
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
        self.assertEqual(label, 'Buy Crisp Pro<span class="sr-only" aria-hidden="true"><span data-sale-bar>, $29.99 once</span>'
                                '<span data-sale-offer hidden></span></span>')
        self.assertNotRegex(attrs + label, r"\b(?:HOLIDAY|NEWYEAR|off)\b|\u2014|&mdash;")
        self.assertEqual(page.count(OLD_LINK), 0)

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

    def test_visible_prices_and_download_note_follow_the_offer(self):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", r"""
                import assert from 'node:assert/strict';
                import {existsSync, readFileSync} from 'node:fs';
                const {chromium} = await import(existsSync('../scripts/quiet_playwright.mjs')
                    ? '../scripts/quiet_playwright.mjs' : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
                import sales from './sale-bar.js';
                const [holiday, january] = sales.SALES;
                // Render the real home markup and price scripts without downloads or analytics.
                const source = readFileSync('index.html', 'utf8');
                const html = source.replace(
                    /<script\b([^>]*)>[\s\S]*?<\/script>/g, (tag, attrs) => {
                        if (/data-crisp-offer/.test(attrs)) return tag;
                        const src = attrs.match(/src="\/(track\.js)(?:\?v=[0-9a-f]{8})?"/);
                        if (!src) return '';
                        return tag.replace(/src="[^"]*"/,
                            'src="data:text/javascript;base64,' + readFileSync(src[1]).toString('base64') + '"');
                    });
                const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});  // nothing leaves this Mac
                try {
                    const page = await browser.newPage({offline: true});
                    await page.route('**/*', route => route.abort());
                    await page.clock.install();
                    await page.evaluate(time => {
                        window.saleTime = time;
                        Date.now = () => window.saleTime;
                    }, holiday.starts);
                    await page.setContent(html);
                    const card = page.locator('.tier.pro .price');
                    const note = page.locator('.tier.pro .price + [data-crisp-offer-line]:not([hidden])');
                    const confirmation = page.locator('.crisp-next-pro');
                    const unlock = page.locator('.crisp-next-buy');
                    const check = async (price, copy, label) => {
                        assert.equal(await page.locator('.hero-buy-btn').innerText(), label);
                        const next = '$29.99', low = copy.replace(/^Only /, 'only ');
                        assert.equal(await page.locator('.lede-price [data-launch-price]').innerText(),
                            copy ? copy.replace(' until', ' once until') + ' Then ' + next + '.' : price + ' once.');
                        assert.equal(await page.locator('#compare table').first().locator('tr').filter({hasText: /^Price/})
                            .locator('[data-launch-price]').innerText(),
                            copy ? copy + ' Then ' + next + '.' : price + ' once.');
                        assert.equal(await page.locator('#compare table').first().locator('tr')
                            .filter({hasText: /^Five-year cost at today’s price/}).locator('[data-launch-price]').innerText(), price);
                        assert.deepEqual(await page.locator('#five-years .cost-bar.us [data-launch-price]').allTextContents(),
                            [price, price, price, price]);
                        assert.equal(await card.innerText(), price + ' once');
                        assert.equal(await page.locator('[data-bundle-price]').innerText(), !copy ? '$69 once' : copy.includes('December')
                            ? '50% off, only $48.50 until December 24' : 'only $34.99 until January 31. Then $69');
                        assert.equal(await note.count(), copy ? 1 : 0);
                        if (copy) assert.equal(await note.innerText(), copy + ' Then ' + next + '.');
                        assert.equal(await confirmation.textContent(), 'Free exports carry a small mark. Pro removes it' + (copy ? ': ' + low.slice(0, -1) : '') + '.');
                        assert.equal(await unlock.innerText(), 'Buy Crisp Pro, ' + (copy ? low.slice(0, -1) : price + ' once'));
                        assert.equal(await page.locator('.kc-sale, [data-sale-countdown]').count(), 0);
                    };
                    const advance = async time => {
                        await page.evaluate(t => { window.saleTime = t; }, time);
                        await page.evaluate(() => window.dispatchEvent(new Event('pageshow')));
                        await page.clock.fastForward(30000);
                    };
                    for (const win of [false, true]) {
                        await page.evaluate(win => crispNextSteps(document.querySelector(
                            win ? '[data-track="hero-windows"]' : '[data-track="hero"]'), win), win);
                        await check('$9.99', 'Only $9.99 until December 24.',
                            'Buy Crisp Pro, only $9.99 until December 24');
                        assert.equal(await unlock.getAttribute('href'),
                            'https://crispvideo.app/buy/crisp?src=page-after-download' + (win ? '-win' : ''));
                    }
                    await advance(holiday.ends - 1);
                    await check('$9.99', 'Only $9.99 until December 24.',
                        'Buy Crisp Pro, only $9.99 until December 24');
                    await advance(holiday.ends);
                    await check('$29.99', '', 'Buy Crisp Pro, $29.99 once');
                    await advance(holiday.ends + 999);
                    await check('$29.99', '', 'Buy Crisp Pro, $29.99 once');
                    await advance(january.starts);
                    await check('$9.99', 'Only $9.99 until January 31.',
                        'Buy Crisp Pro, only $9.99 until January 31');
                    await advance(january.ends - 1);
                    await check('$9.99', 'Only $9.99 until January 31.',
                        'Buy Crisp Pro, only $9.99 until January 31');
                    await advance(january.ends);
                    await check('$29.99', '', 'Buy Crisp Pro, $29.99 once');
                    await advance(january.ends + 999);
                    await check('$29.99', '', 'Buy Crisp Pro, $29.99 once');
                    await advance(january.ends + 1000);
                    await check('$29.99', '', 'Buy Crisp Pro, $29.99 once');
                    await page.close();

                    for (const phone of [false, true]) {
                        const width = phone ? 390 : 1280;
                        const userAgent = phone
                            ? 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148'
                            : 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/149.0.0.0 Safari/537.36';
                        const layout = await browser.newPage({viewport: {width, height: 640}, userAgent,
                            isMobile: phone, hasTouch: phone, reducedMotion: phone ? 'reduce' : 'no-preference',
                            serviceWorkers: 'block'});
                        const media = [];
                        try {
                            await layout.clock.setFixedTime(new Date(january.starts + 25 * 86400000));
                            await layout.route('**/*', route => {
                                const url = new URL(route.request().url()), file = '.' + url.pathname;
                                if (url.origin !== 'https://crisp.test') return route.abort();
                                if (url.pathname === '/') return route.fulfill({contentType: 'text/html', body: source});
                                if (/^\/phone-.*\.mp4$/.test(url.pathname)) media.push(url.pathname);
                                return existsSync(file) ? route.fulfill({path: file}) : route.abort();
                            });
                            await layout.goto('https://crisp.test/');
                            await layout.evaluate(() => document.fonts.ready);
                            const buy = layout.locator('.hero-buy-btn');
                            const before = await buy.boundingBox();
                            assert.ok(before && before.y + before.height <= 640, 'Buy is visible on the first screen');
                            assert.equal(await layout.locator('.kc-sale, [data-sale-countdown]').count(), 0);
                            assert.equal(await layout.locator('footer #kc-agent-host').count(), 1);
                            const launcher = await layout.locator('footer #kc-agent-host')
                                .evaluate(host => host.getBoundingClientRect().toJSON());
                            const picture = await layout.locator('#demo').boundingBox();
                            assert.ok(launcher.y >= picture.y + picture.height, 'assistant is below the main picture');
                            const dimensions = await layout.evaluate(() => ({
                                width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight,
                            }));
                            assert.equal(dimensions.width, width, 'page fits horizontally');
                            if (!phone) {
                                // Matthew's order 346d3071 (30 Dec 2026): the whole selling way of the good weeks goes
                                // back live. The long page was up while people bought; after the short one of 27 December
                                // almost nobody pressed Buy. So the page goes back whole, nothing folded.
                                assert.ok(dimensions.height < 20700, `home is ${dimensions.height}px tall`);
                                assert.ok(await layout.locator('.tier.pro li').filter({hasText: 'On Mac, Pro includes Photo Max and Video Max.'})
                                    .evaluate(note => note.getBoundingClientRect().height <= parseFloat(getComputedStyle(note).lineHeight) + 1),
                                    'What Max adds takes one line');
                            }
                            for (const [selector, desktopDownloads, desktopBuys] of [
                                ['.hero .cta', 2, 1], ['.tier-dl', 1, 0], ['.step-dl', 1, 0], ['.final .cta', 1, 0],
                            ]) {
                                const group = layout.locator(selector);
                                assert.equal(await group.locator('a[href*="/dl/crisp"]:visible').count(), phone ? 0 : desktopDownloads,
                                    selector + ' offers both computers in the hero and the visitor’s own installer in the details');
                                assert.equal(await group.locator('a[data-crisp-checkout]:visible').count(), desktopBuys,
                                    selector + ' preserves the checkout button placement');
                            }
                            assert.equal(await layout.locator('#buy [data-track="buy-card"]:visible').count(), 1);
                            await layout.clock.setFixedTime(new Date(january.ends));
                            await layout.evaluate(() => window.dispatchEvent(new Event('pageshow')));
                            const after = await buy.boundingBox();
                            for (const key of ['x', 'y', 'width', 'height'])
                                assert.ok(Math.abs(after[key] - before[key]) < .5, 'the price edge moved Buy');
                            assert.deepEqual(media, [], 'phone comparison videos were requested above the fold');
                            const comparison = layout.locator('#ba4');
                            const box = await comparison.boundingBox();
                            const container = await comparison.locator('xpath=..').boundingBox();
                            assert.ok(Math.abs(box.width - Math.min(704, container.width)) < 1,
                                `phone comparison measures ${box.width}px at ${width}px`);
                            await comparison.scrollIntoViewIfNeeded();
                            const videos = comparison.locator('video');
                            const controls = comparison.locator('[aria-controls="ba4"]');
                            if (phone) {
                                await videos.first().locator('xpath=self::video[@poster]').waitFor({state: 'attached'});
                                assert.deepEqual(media, [], 'reduced motion bypassed Play');
                                await controls.click();
                            }
                            await layout.waitForFunction(() => [...document.querySelectorAll('#ba4 video')]
                                .every(video => video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA));
                            await layout.waitForFunction(() => {
                                const [after, before] = document.querySelectorAll('#ba4 video');
                                return before.muted && after.muted && before.currentTime > .2 && after.currentTime > .2
                                    && Math.abs(before.currentTime - after.currentTime) <= .12;
                            });
                            assert.deepEqual([...new Set(media)].sort(), ['/phone-after.mp4', '/phone-before.mp4']);
                            const slider = comparison.getByRole('slider');
                            await slider.press('ArrowRight');
                            assert.equal(await slider.inputValue(), '42.1');
                            assert.equal(await slider.getAttribute('aria-valuetext'), '42.1% before, 57.9% Crisp Max');
                            assert.equal(await comparison.evaluate(node => node.style.getPropertyValue('--x')), '42.1%');
                            await controls.click();
                            await layout.waitForFunction(() => [...document.querySelectorAll('#ba4 video')]
                                .every(video => video.paused));
                        } finally {
                            await layout.close();
                        }
                    }
                } finally {
                    await browser.close();
                }
            """],
            cwd=SITE, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sale_label(self):
        result = subprocess.run(
            ["node", "-e", """
                const assert = require('node:assert/strict');
                const { offer } = require('./sale-bar.js');
                const holiday = Date.UTC(2026, 11, 20);
                assert.equal(offer(holiday, 'crisp'), 'Only $9.99 until December 24');
                assert.equal(offer(Date.UTC(2027, 0, 5), 'crisp'), 'Only $9.99 until January 31');
                assert.equal(offer(Date.UTC(2027, 1, 5), 'crisp'), '');
                assert.equal(offer(Date.UTC(2026, 11, 5), 'crisp'), '');
                assert.equal(offer(holiday, 'stitchograph'), '');
            """],
            cwd=SITE, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
