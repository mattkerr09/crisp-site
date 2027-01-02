#!/usr/bin/env python3
"""Measure the pricing card before and after delayed images, fonts and the sale bar."""

import json
from pathlib import Path
import subprocess

import offer
import sale_clock

SITE = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import assert from 'node:assert/strict';
import {existsSync, readFileSync, statSync} from 'node:fs';
const helper = '../scripts/quiet_playwright.mjs';
const {chromium} = await import(existsSync(helper) ? helper : '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const {fixtures, fallbackFixtures} = JSON.parse(readFileSync(0, 'utf8'));
const origin = 'https://crisp.invalid';
const browser = await chromium.launch({args: ['--host-resolver-rules=MAP * ~NOTFOUND']});

function measure(page) {
  return page.evaluate(() => {
    const box = selector => {
      const node = document.querySelector(selector);
      if (!node) return {x: 0, y: 0, width: 0, height: 0, visible: false};
      const {x, y, width, height} = node.getBoundingClientRect();
      let visible = getComputedStyle(node).visibility === 'visible';
      for (let ancestor = node; visible && ancestor; ancestor = ancestor.parentElement) {
        visible = Number(getComputedStyle(ancestor).opacity) > 0;
      }
      return {x, y, width, height, visible};
    };
    return {
      buy: box('[data-track="pricing-page-buy"]'),
      price: box('.pbox-price'),
      amount: box('.pbox-price .pbox-amt'),
      sale: box('.pbox-change'),
      proof: box('.pricing-proof'),
      intro: box('.pbox-name'),
      copy: box('.pbox-export-limit'),
    };
  });
}

function firstScreen(boxes, width, height, label) {
  for (const name of ['buy', 'price', 'amount', 'sale', 'copy']) {
    const {x, y, width: w, height: h, visible} = boxes[name];
    assert.ok(visible && w > 0 && h > 0 && x >= 0 && y >= 0 && x + w <= width && y + h <= height,
      `${label}: ${name} off the first screen ${JSON.stringify(boxes[name])}`);
  }
}

function stable(before, after, label) {
  for (const name of ['buy', 'price', 'amount', 'sale', 'proof']) {
    for (const key of ['x', 'y', 'width', 'height']) {
      assert.ok(Math.abs(before[name][key] - after[name][key]) < 0.5,
        `${label}: ${name} moved (${key}: ${before[name][key]} to ${after[name][key]})`);
    }
  }
}

const paint = page => page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));

async function checkWithoutScripts({slug, html}) {
  for (const width of [390, 1366]) {
    const path = '/' + slug + '/';
    const context = await browser.newContext({javaScriptEnabled: false, serviceWorkers: 'block',
      viewport: {width, height: 844}});
    try {
      await context.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin) return route.abort();
        if (url.pathname === path) return route.fulfill({contentType: 'text/html', body: html});
        const file = '.' + url.pathname;
        return existsSync(file) && statSync(file).isFile() ? route.fulfill({path: file}) : route.abort();
      });
      const page = await context.newPage();
      await page.goto(origin + path);
      const label = `${slug} ${width}px without scripts`;
      const note = page.locator('[data-purchase-requirements]');
      assert.ok(await note.isVisible(), `${label}: requirements hidden`);
      const text = await note.innerText();
      assert.match(text, /Windows 10 or 11.*Vulkan/s, label);
      assert.match(text, /Apple Silicon.*macOS.*Video Max/s, label);
      const pc = page.locator(`.win-link a[data-track="${slug}-page-windows"]`);
      const mac = page.locator(`[data-track="${slug}-page"]`);
      assert.ok(await pc.isVisible(), `${label}: Windows fallback installer hidden`);
      assert.ok(await mac.isVisible(), `${label}: Mac installer hidden`);
    } finally {
      await context.close();
    }
  }
}

try {
  for (const {at, html} of fixtures) for (const [width, height] of [[1366, 768], [1440, 900], [390, 844], [360, 640]]) {
    const label = `${width}x${height} ${at}`;
    const context = await browser.newContext({viewport: {width, height}, serviceWorkers: 'block',
      isMobile: width < 760, hasTouch: width < 760});
    const page = await context.newPage();
    let releaseMedia, releaseSale;
    const delayedMedia = new Promise(resolve => { releaseMedia = resolve; });
    const delayedSale = new Promise(resolve => { releaseSale = resolve; });
    try {
      await context.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.origin !== origin) return route.abort();
        if (url.pathname === '/pricing/') return route.fulfill({contentType: 'text/html', body: html});
        const file = '.' + url.pathname;
        if (/^\/(assets\/crisp-home\/cats-eye-|fonts\/)/.test(url.pathname)) await delayedMedia;
        if (url.pathname === '/sale-bar.js') await delayedSale;
        return existsSync(file) && statSync(file).isFile() ? route.fulfill({path: file}) : route.abort();
      });
      await page.clock.setFixedTime(new Date(at));
      await page.goto(origin + '/pricing/', {waitUntil: 'commit'});
      await page.locator('.pricing-proof figcaption').waitFor();
      await page.locator('[data-track="pricing-page-buy"]').waitFor();
      await page.waitForFunction(() => typeof window.crispUpdateOffer === 'function');
      await paint(page);
      const before = await measure(page);
      const images = page.locator('.pricing-proof img');
      assert.equal(await images.count(), 2, `${label}: expected two proof images`);
      assert.ok(await images.evaluateAll(nodes => nodes.every(image => !image.complete)), label);
      assert.equal(await page.locator('.kc-sale').count(), 0, label);
      firstScreen(before, width, height, label);

      releaseMedia();
      await images.evaluateAll(nodes => Promise.all(nodes.map(image => image.decode())));
      // A deferred script still holds document load. Wait for the face requests themselves.
      await page.evaluate(async () => {
        const pending = [...document.fonts].filter(face => face.status === 'loading');
        await Promise.all(pending.map(face => face.loaded));
      });
      await paint(page);
      const withMedia = await measure(page);
      firstScreen(withMedia, width, height, `${label} after images and fonts`);
      stable(before, withMedia, `${label} after images and fonts`);
      assert.equal(await page.locator('.kc-sale').count(), 0, label);

      releaseSale();
      await page.waitForLoadState('load');
      await page.evaluate(() => document.fonts.ready.then(() => {}));
      await page.locator('.kc-sale').waitFor();
      await paint(page);
      assert.ok(await images.evaluateAll(nodes => nodes.length === 2 && nodes.every(image => image.naturalWidth > 0)), label);
      const after = await measure(page);
      firstScreen(after, width, height, label);
      stable(before, after, label);
      stable(withMedia, after, `${label} after the sale bar`);
      assert.ok(after.copy.y + after.copy.height <= after.buy.y, `${label}: copy is not above Buy`);
      if (width < 760) {
        assert.ok(after.proof.y >= after.intro.y + after.intro.height &&
          after.proof.y + after.proof.height <= after.price.y, `${label}: photo is not between the intro and the price`);
      } else {
        assert.ok(after.proof.x >= after.price.x + after.price.width &&
          Math.abs(after.proof.y - after.price.y) < 0.5, `${label}: photo is not beside the price`);
      }
      if (width === 360) {
        const hideAmount = await page.addStyleTag({content: '.pbox-amt {visibility: hidden}'});
        const hiddenAmount = await measure(page);
        assert.throws(() => firstScreen(hiddenAmount, width, height, label), /amount off the first screen/);
        await hideAmount.evaluate(style => style.remove());
        const transparentAmount = await page.addStyleTag({content: '.pbox-amt {opacity: 0}'});
        const faded = await measure(page);
        assert.throws(() => firstScreen(faded, width, height, label), /amount off the first screen/);
        await transparentAmount.evaluate(style => style.remove());
        const hiddenCopy = await page.addStyleTag({content: '.pbox-export-limit {visibility: hidden}'});
        const withoutCopy = await measure(page);
        assert.throws(() => firstScreen(withoutCopy, width, height, label), /copy off the first screen/);
        await hiddenCopy.evaluate(style => style.remove());
        await page.addStyleTag({content: '.pricing-proof {padding-bottom: 220px}'});
        const shifted = await measure(page);
        assert.throws(() => stable(after, shifted, label), /buy moved/);
        assert.throws(() => firstScreen(shifted, width, height, label), /off the first screen/);
      }
      console.log(`${label}: price, sale and Buy fit; image and sale-bar load kept their positions`);
    } catch (error) {
      throw new Error(`${label}: ${error.message}`, {cause: error});
    } finally {
      releaseMedia();
      releaseSale();
      await context.close();
    }
  }
  for (const fixture of fallbackFixtures) await checkWithoutScripts(fixture);
} catch (error) {
  console.error(`Pricing proof failed: ${error.message}`);
  process.exitCode = 1;
} finally { await browser.close(); }
"""


if __name__ == "__main__":
    source = (SITE / "pricing/index.html").read_text()
    fixtures = [{"at": at, "html": offer.render_html(source, sale_clock.parse(at))}
                for at in ("2026-12-28T17:00:00Z", "2027-01-30T13:00:00Z")]
    fallback = [{"slug": slug, "html": (SITE / slug / "index.html").read_text()} for slug in ("pricing", "download")]
    try:
        result = subprocess.run(["node", "--input-type=module", "-e", SCRIPT],
                                input=json.dumps({"fixtures": fixtures, "fallbackFixtures": fallback}),
                                cwd=SITE, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise SystemExit("Pricing proof timed out after 180 seconds") from None
    raise SystemExit(result.returncode)
