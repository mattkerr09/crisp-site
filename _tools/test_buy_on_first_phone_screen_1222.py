#!/usr/bin/env python3
"""The whole Buy button is on an iPhone's first screen (390 by 664) on the four pages the CEO named on 22 December 2026.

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
const push = +(process.argv[1] || 0);
const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});
let bad = 0, seen = 0;
try {
  for (const at of moments) for (const path of pages) {
    const context = await browser.newContext({viewport: {width: 390, height: 664}, deviceScaleFactor: 1, isMobile: true, hasTouch: true,
      serviceWorkers: 'block', userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1'});
    const page = await context.newPage();
    page.on('crash', () => { console.error('PAGE CRASHED ' + path); process.exit(3); });
    await page.clock.setFixedTime(new Date(at));
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== 'https://crispvideo.app') return route.abort();
      const file = '.' + url.pathname + (url.pathname.endsWith('/') ? 'index.html' : '');
      return existsSync(file) ? route.fulfill({path: file}) : route.abort();
    });
    await page.goto('https://crispvideo.app' + path, {waitUntil: 'load'});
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
} finally { await browser.close(); }
if (bad || seen !== 12) { console.error(`${bad} of ${seen} below the first screen`); process.exit(1); }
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
