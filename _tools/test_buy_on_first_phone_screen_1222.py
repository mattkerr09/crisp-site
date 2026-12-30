#!/usr/bin/env python3
"""Check the first phone screen on the homepage and the four pages named on 22 December 2026.

Measured in a hidden browser with every host name failing, at three moments: today's sale, the New Year sale and the full price,
because a longer price line can push the button down. On /pricing/ Crisp's own Buy also comes before the bundle's.
Run: python3 -B _tools/test_buy_on_first_phone_screen_1222.py
"""
from pathlib import Path
import subprocess

SITE = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import {existsSync, readFileSync} from 'node:fs';
const quiet = '../scripts/quiet_playwright.mjs';
const {chromium} = await import(existsSync(quiet) ? quiet : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const pages = ['/pricing/', '/download/', '/best/free-video-upscaler-mac/', '/windows/'];
const moments = ['2026-12-22T15:00:00Z', '2026-12-26T15:00:00Z', '2027-02-02T15:00:00Z'];
const iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1';
const android = 'Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36';
const homeViewports = [[320, 664], [360, 640], [375, 664], [390, 664], [390, 844], [412, 915], [430, 664]];
const push = +(process.argv[1] || 0);
const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});
const origin = 'https://crispvideo.app';
async function serveLocal(context) {
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    const file = '.' + url.pathname + (url.pathname.endsWith('/') ? 'index.html' : '');
    return existsSync(file) ? route.fulfill({path: file}) : route.abort();
  });
}

async function checkHome(userAgent, width, height, javaScriptEnabled) {
  const context = await browser.newContext({viewport: {width, height}, isMobile: true, hasTouch: true,
    userAgent, javaScriptEnabled, offline: true, serviceWorkers: 'block'});
  try {
    await serveLocal(context);
    const page = await context.newPage();
    if (javaScriptEnabled) await page.addInitScript(() => {
      Object.defineProperty(navigator, 'canShare', {value: () => true});
      Object.defineProperty(navigator, 'share', {value: ({url}) => {
        window.sharedOnTap = url;
        return Promise.reject(new DOMException('Closed', 'AbortError'));
      }});
    });
    await page.clock.setFixedTime(new Date(moments[1]));
    await page.goto(origin + '/', {waitUntil: 'load'});
    await page.evaluate(() => document.fonts.ready.then(() => {}));
    const intro = page.locator('.hero .send-say');
    const send = page.locator('[data-phone-link="hero-send"]');
    const buy = page.locator('[data-track="hero-buy-btn"]');
    const sale = page.locator('.hero .lede-price [data-launch-price]');
    const boxes = await Promise.all([intro, send, buy, sale].map(node => node.boundingBox()));
    const href = new URL(await send.getAttribute('href'));
    let ok = boxes.every(box => box && box.x >= 0 && box.y >= 0 && box.x + box.width <= width &&
      box.y + box.height <= height) &&
      await intro.textContent() === 'Crisp runs on a Mac or a Windows PC. Send yourself the link for later.' &&
      await sale.isVisible() &&
      href.protocol === 'mailto:' && href.pathname === '' &&
      href.searchParams.get('body') === origin + '/?utm_source=phone-share&utm_medium=share' &&
      await page.locator('.hero .cta a[href*="/dl/crisp"]:visible').count() === 0;
    if (ok && javaScriptEnabled) {
      await page.evaluate(() => window.addEventListener('click', event => {
        // Keep a broken fixture from opening the machine's mail app.
        if (event.target.closest('[data-phone-link]')) event.preventDefault();
      }));
      await send.tap();
      const panel = page.locator('.phone-link-options');
      ok = await page.evaluate(() => window.sharedOnTap) === href.searchParams.get('body') &&
        await panel.isVisible() && await panel.locator('[data-copy-link]').isVisible() &&
        await panel.locator('[data-email-link]').isVisible();
    }
    console.log(`${ok ? 'ok  ' : 'FAIL'} home ${userAgent === iphone ? 'iPhone' : 'Android'} ${width}x${height} JS ${javaScriptEnabled}: ${JSON.stringify(boxes)}`);
    return ok;
  } finally { await context.close(); }
}

let bad = 0, seen = 0;
try {
  for (const at of moments) for (const path of pages) {
    const context = await browser.newContext({viewport: {width: 390, height: 664}, deviceScaleFactor: 1, isMobile: true, hasTouch: true,
      serviceWorkers: 'block', userAgent: iphone});
    const page = await context.newPage();
    page.on('crash', () => { console.error('PAGE CRASHED ' + path); process.exit(3); });
    await page.clock.setFixedTime(new Date(at));
    await serveLocal(context);
    await page.goto(origin + path, {waitUntil: 'load'});
    if (push) await page.evaluate(n => { document.querySelector('main').style.paddingTop = n + 'px'; }, push);
    const got = await page.evaluate(() => {
      const box = sel => [...document.querySelectorAll('main ' + sel)].map(a => a.getBoundingClientRect()).filter(r => r.width && r.height)
        .map(r => [Math.round(r.top + scrollY), Math.round(r.bottom + scrollY)])[0];
      return {buy: box('a[href*="/buy/crisp"]'), bundle: box('a[href*="/buy/bundle"]')};
    });
    seen++;
    const ok = got.buy && got.buy[0] >= 0 && got.buy[1] <= 664 && (path !== '/pricing/' || (got.bundle && got.buy[1] <= got.bundle[0]));
    if (!ok) bad++;
    console.log(`${ok ? 'ok  ' : 'FAIL'} ${at.slice(0, 10)} ${path} Buy ${got.buy} bundle ${got.bundle ?? '-'}`);
    await context.close();
  }
  if (!push) for (const agent of [iphone, android]) for (const [width, height] of homeViewports) {
    for (const scripts of [true, false]) {
      seen++;
      if (!await checkHome(agent, width, height, scripts)) bad++;
    }
  }
} finally { await browser.close(); }
if (bad || seen !== (push ? 12 : 40)) { console.error(`${bad} of ${seen} failed the first screen check`); process.exit(1); }
"""


def run(push=0):
    return subprocess.run(["node", "--input-type=module", "-e", SCRIPT, str(push)], cwd=SITE, capture_output=True, text=True, timeout=400)


if __name__ == "__main__":
    real = run()
    print(real.stdout, real.stderr, sep="")
    assert real.returncode == 0, "Buy is not whole on the first screen"
    planted = run(230)
    assert planted.returncode == 1 and "FAIL" in planted.stdout, "the check cannot fail: " + planted.stdout + planted.stderr
    print("Buy is whole on the first phone screen; a page pushed down is caught")
