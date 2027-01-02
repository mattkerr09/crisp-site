#!/usr/bin/env python3
"""The fixed top bar: every page with a menu has it, the price stays after the sale line is closed, an Intel Mac never gets the
Apple silicon file, and each press of Download, Buy or Get the link counts once. Every request is answered here."""
from pathlib import Path
import subprocess

import topbar_tags

SITE = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import assert from 'node:assert/strict';
import {existsSync, statSync} from 'node:fs';
const helper = '../scripts/quiet_playwright.mjs';
const {chromium} = await import(existsSync(helper) ? helper : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});
const origin = 'https://crispvideo.app';
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36';
const WINDOWS = MAC.replace('Macintosh; Intel Mac OS X 10_15_7', 'Windows NT 10.0; Win64; x64');
const PHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1';

async function open(ua, width, height, chip) {
  const context = await browser.newContext({userAgent: ua, viewport: {width, height}, serviceWorkers: 'block'});
  const out = [];
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin === origin && /^\/(buy|dl)\//.test(url.pathname)) { out.push(url.href); return route.fulfill({status: 204}); }
    const file = '.' + url.pathname + (url.pathname.endsWith('/') ? 'index.html' : '');
    return url.origin === origin && existsSync(file) && statSync(file).isFile() ? route.fulfill({path: file}) : route.fulfill({status: 204});
  });
  await context.addInitScript(chip => {
    window.counts = []; window.plausible = (name, more) => window.counts.push([name, more && more.props]); window.plausible.l = true;
    navigator.share = undefined;
    Object.defineProperty(navigator, 'userAgentData', {get: () => chip && ({platform: 'macOS', brands: [], mobile: false,
      getHighEntropyValues: () => Promise.resolve({architecture: chip})})});
  }, chip);
  const page = await context.newPage();
  await page.clock.setFixedTime('2027-01-10T15:00:00Z');
  return {context, page, out, go: async path => { await page.goto(origin + path); await page.waitForTimeout(800); }};
}

const seen = page => page.evaluate(() => {
  const bars = [...document.querySelectorAll('.tb-line, .kc-sale, .year-sale')].filter(e => e.getClientRects().length);
  const box = bars.length ? bars[0].getBoundingClientRect() : {};
  return {bars: bars.length, price: bars.some(e => /Only \$9\.99 until January 31/.test(e.textContent)), top: box.top, bottom: box.bottom,
    head: document.querySelector('.tb-head').getBoundingClientRect().top};
});

try {
  for (const [ua, width, height] of [[MAC, 1366, 768], [PHONE, 390, 844]]) {
    const {context, page, go} = await open(ua, width, height);
    const right = async step => {
      const s = await seen(page);
      assert.ok(s.bars === 1 && s.price && Math.abs(s.top) < 1 && Math.abs(s.head - s.bottom) < 1, `${width} ${step}: ${JSON.stringify(s)}`);
    };
    await go('/pricing/');
    await right('open');
    await page.click("button[aria-label='Hide the sale bar']");
    await right('closed');
    await page.evaluate(() => scrollTo({top: 900, behavior: 'instant'}));
    await page.waitForTimeout(100);
    await right('scrolled');
    for (const next of ['/windows/', '/download/']) { await go(next); await right(next); }
    await context.close();
  }
  for (const [ua, chip, file] of [[MAC, 'arm', /\/dl\/crisp\?src=[a-z-]*-topbar&to=[^&]*\/Crisp\.dmg$/], [MAC, 'x86', /^\/download\/$/],
                                  [WINDOWS, '', /\/dl\/crisp\?src=[a-z-]*-topbar-windows&to=[^&]*-setup\.exe$/]]) {
    const {context, page, go} = await open(ua, 1366, 768, chip);
    for (const path of ['/', '/pricing/', '/download/']) {
      await go(path);
      const href = await page.getAttribute('.tb-dl', 'href');
      assert.match(href, file, `${chip || 'windows'} ${path}`);
      const gap = await page.evaluate(() => { const row = document.querySelector('.tb-row'), style = getComputedStyle(row);
        return row.getBoundingClientRect().right - parseFloat(style.paddingRight) - document.querySelector('.tb-buy').getBoundingClientRect().right; });
      assert.ok(Math.abs(gap) < 2, `${path}: Buy stands at the right end of the menu, not ${gap}px from it`);
    }
    await context.close();
  }
  const mac = await open(MAC, 1366, 768, 'arm');
  for (const path of ['/', '/pricing/']) {
    await mac.go(path);
    await mac.page.click('.tb-dl');
    await mac.page.waitForTimeout(200);
    assert.deepEqual(await mac.page.evaluate(() => window.counts.filter(c => /Download|Buy/.test(c[0]))), [['Download', {button: 'nav-download'}]]);
    assert.equal(await mac.page.locator('.crisp-next').count(), 1, `${path}: the next steps after a download`);
    assert.equal(await mac.page.locator('.tb .crisp-next').count(), 0, `${path}: the next steps stand in the page, not in the bar`);
    await mac.page.click('.tb-buy');
    await mac.page.waitForTimeout(200);
    assert.equal(await mac.page.evaluate(() => window.counts.filter(c => c[0] === 'Buy').length), 1);
    const [file, buy] = mac.out.splice(0);
    assert.match(file, /\/Crisp\.dmg$/); assert.match(buy, /\/buy\/crisp\?src=(home|pricing)-topbar$/); assert.equal(mac.out.length, 0);
  }
  await mac.context.close();
  const phone = await open(PHONE, 390, 844);
  await phone.go('/pricing/');
  assert.equal(await phone.page.getAttribute('.tb-dl', 'href'), '/download/', 'phone: a page without a send button opens the download page');
  for (const path of ['/', '/windows/']) {
    await phone.go(path);
    await phone.page.click('.tb-dl:visible, .tb-send:visible');
    await phone.page.waitForTimeout(300);
    const sent = await phone.page.evaluate(() => window.counts.filter(c => c[0] === 'Send Mac Link').length);
    assert.equal(sent, 1, `phone ${path}: one send`);
    assert.equal(phone.out.length, 0, `phone ${path}: no file`);
  }
  await phone.context.close();
  const words = {'/de/preise/': ['/de/download/', 'Download', 'Kaufen', 'Nur 9,99 $ bis 31. Januar. Danach 29,99 $.'],
    '/es/precios/': ['/es/descargar/', 'Descargar', 'Comprar', 'Solo 9,99 US$ hasta el 31 de enero. Después, 29,99 US$.'],
    '/pt-br/precos/': ['/pt-br/download/', 'Baixar', 'Comprar', 'Só US$ 9,99 até 31 de janeiro. Depois, US$ 29,99.'],
    '/ja/pricing/': ['/ja/download/', 'ダウンロード', '購入', '1月31日まで$9.99です。 その後は$29.99です。']};  // the menu's own word and download page
  const other = await open(MAC, 1366, 768, 'x86');
  for (const [path, want] of Object.entries(words)) {
    await other.go(path);
    const close = other.page.locator("button[aria-label='Hide the sale bar']");
    if (await close.count()) await close.click();
    assert.deepEqual(await other.page.evaluate(() => { const q = s => document.querySelector(s);
      return [q('.tb-dl').getAttribute('href'), q('.tb-dl').textContent, q('.tb-buy').textContent, q('.tb-price').textContent]; }), want, path);
  }
  await other.context.close();
  console.log('PASS: the price stays after the sale line is closed; each computer gets its own file; one count for each press');
} catch (error) {
  console.error(`Top bar failed: ${error.message}`);
  process.exitCode = 1;
} finally { await browser.close(); }
"""


if __name__ == "__main__":
    old = topbar_tags.stale()
    if old:
        raise SystemExit("Top bar tags missing or old (python3 _tools/topbar_tags.py):\n" + "\n".join(str(p) for p, _ in old[:12]))
    try:
        result = subprocess.run(["node", "--input-type=module", "-e", SCRIPT], cwd=SITE, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise SystemExit("Top bar test timed out after 180 seconds") from None
    raise SystemExit(result.returncode)
