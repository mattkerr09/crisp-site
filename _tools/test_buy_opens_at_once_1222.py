#!/usr/bin/env python3
"""Buy opens checkout on the first click, at once, and the count still leaves.

Matthew, 21 December 2026: no Crisp page asks about a price change, and Buy does not wait for our stats. Buy clicks are how the Buy
area is judged, so the count has to survive the page going away. A local HTTPS server stands in for the site, the shared Buy page and
the stats host, behind a local proxy, so the requests really cross a socket in Chromium and WebKit and no live address is touched.

BUY_SITE=<folder> runs the timing on another copy of the site; STATS_SCRIPT=<file> uses a saved copy of the real stats script.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SITE = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import assert from 'node:assert/strict';
import {existsSync, readFileSync, statSync} from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import {join, extname} from 'node:path';

const quietPath = '../scripts/quiet_playwright.mjs';
const quiet = await import(existsSync(quietPath) ? quietPath :
    '/Users/matthewkerr/Projects/Outlier/crisp/scripts/quiet_playwright.mjs');
const root = process.env.BUY_SITE || process.cwd(), timingOnly = !!process.env.BUY_SITE, certs = process.env.CERTS;
const STATS = 'stats.kerrandcompanyholdings.com', HUB = 'kerr-affiliate-hub.kerrco.workers.dev';
// The same send the live stats script makes: a keepalive POST, after draining what the page queued.
const script = process.env.STATS_SCRIPT ? readFileSync(process.env.STATS_SCRIPT, 'utf8') : `(() => {
  const queued = window.plausible.q || [];
  const send = (n, o) => {
    if (navigator.webdriver && !window.__plausible) return;
    fetch('https://${STATS}/api/event', {method: 'POST', headers: {'Content-Type': 'text/plain'}, keepalive: true,
      body: JSON.stringify({n, v: 33, u: location.href, d: 'crispvideo.app', r: document.referrer || null, p: o && o.props})})
      .then(r => o && o.callback && o.callback({status: r.status}), error => o && o.callback && o.callback({error}));
  };
  window.plausible = send; send.l = true;
  send('pageview'); queued.forEach(a => send(...a));
})()`;
const types = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
    '.png': 'image/png', '.woff2': 'font/woff2', '.jpg': 'image/jpeg', '.webp': 'image/webp'};

let mode, hits, held = [];
const reset = next => { mode = next; hits = {checkout: [], events: []}; held.forEach(r => r.destroy()); held = []; };
const server = https.createServer({key: readFileSync(join(certs, 'key.pem')), cert: readFileSync(join(certs, 'cert.pem'))}, (req, res) => {
  const url = new URL(req.url, 'https://' + req.headers.host), at = Date.now();
  if (url.host === STATS) {
    if (url.pathname.startsWith('/js/')) {
      if (mode === 'blocked') return req.socket.destroy();
      const reply = () => res.writeHead(200, {'content-type': 'text/javascript'}).end(script);
      if (mode === 'hanging') return held.push(res);
      return void reply();
    }
    let body = '';
    req.on('data', d => body += d).on('end', () => {
      hits.events.push({at, ...JSON.parse(body)});
      const reply = () => res.writeHead(202, {'access-control-allow-origin': '*'}).end('ok');
      mode === 'slow answer' ? setTimeout(reply, 5000) : reply();
    });
    return;
  }
  if (/^\/(buy|owner)\//.test(url.pathname) && [HUB, 'crispvideo.app', 'crispvideo.test'].includes(url.host)) {
    hits.checkout.push({at, url: url.href});
    return res.writeHead(200, {'content-type': 'text/html'}).end('<title>checkout</title><p>checkout</p>');
  }
  // Every .app address is on WebKit's built-in HTTPS-only list, so it refuses a test certificate there. It gets the same files under
  // a .test name. (Interception is no way round it: WebKit drops an intercepted send when its page goes away.)
  const site = url.host === 'crispvideo.test';
  let file = join(root, decodeURIComponent(url.pathname));
  if (!site && url.host !== 'crispvideo.app' || file.includes('/_tools/')) return res.writeHead(404).end();
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html');
  if (!existsSync(file)) return res.writeHead(404).end();
  res.writeHead(200, {'content-type': types[extname(file)] || 'application/octet-stream'}).end(
    site && /\.(html|js)$/.test(file) ? readFileSync(file, 'utf8').replace(/crispvideo(\\?)\.app/g, 'crispvideo$1.test') : readFileSync(file));
});
const listen = s => new Promise(done => s.listen(0, '127.0.0.1', () => done(s.address().port)));
const tlsPort = await listen(server);
const proxy = http.createServer((_, res) => res.writeHead(502).end());
proxy.on('connect', (req, socket, head) => {
  const up = net.connect(tlsPort, '127.0.0.1', () => { socket.write('HTTP/1.1 200 OK\r\n\r\n'); up.write(head); up.pipe(socket).pipe(up); });
  up.on('error', () => socket.destroy()); socket.on('error', () => up.destroy());
});
const proxyPort = await listen(proxy);
const waitFor = async (test, what, ms = 8000) => {
  for (const end = Date.now() + ms; Date.now() < end;) { if (test()) return; await new Promise(r => setTimeout(r, 10)); }
  assert.fail('never happened: ' + what);
};
const settle = () => new Promise(r => setTimeout(r, 400));
const buys = () => hits.events.filter(e => e.n === 'Buy');
const CRISP = '[data-track="pricing-page-buy"]', origin = name => name === 'webkit' ? 'https://crispvideo.test' : 'https://crispvideo.app';

async function open(name, browser, next, {at, touch, until = 'load'} = {}) {
  reset(next);
  const context = await browser.newContext({ignoreHTTPSErrors: true, serviceWorkers: 'block', viewport: {width: touch ? 390 : 1280, height: 800}, hasTouch: !!touch});
  // The stats script ignores automated browsers unless a test says otherwise, as this one does.
  await context.addInitScript(() => { window.__plausible = true; });
  // A crashed page or an unexpected tab fails the test. Every page of the context is watched from its first moment.
  const crashed = [];
  context.on('page', p => p.on('crash', () => crashed.push(p.url())));
  const page = await context.newPage(), asked = [];
  page.on('dialog', d => { asked.push(d.message()); d.dismiss(); });
  if (at !== undefined) await page.clock.install({time: at});
  await page.goto(origin(name) + '/pricing/', {waitUntil: until});
  await page.waitForFunction(() => typeof window.crispUpdateOffer === 'function');
  if (until !== 'load') await page.waitForFunction(() => document.readyState === 'interactive');
  await page.locator(CRISP).scrollIntoViewIfNeeded();
  const close = async () => {
    assert.deepEqual(crashed, [], name + ' ' + next + ': a page crashed');
    assert.equal(context.pages().length, 1, name + ' ' + next + ': another tab opened');
    await context.close();
  };
  return {page, context, asked, close};
}
async function press(page, how, selector = CRISP) {
  if (how === 'keyboard') { await page.locator(selector).focus(); return page.keyboard.press('Enter'); }
  const box = await page.locator(selector).boundingBox(), x = box.x + box.width / 2, y = box.y + box.height / 2;
  if (how === 'touch') return page.touchscreen.tap(x, y);
  return page.mouse.click(x, y);
}

const edges = [[Date.parse('2026-12-25T05:00:00Z'), '$9.50', '$13.87'], [Date.parse('2027-02-01T04:59:59Z'), '$13.87', '$19']];
const report = [];
for (const name of ['chromium', 'webkit']) {
  const browser = await quiet[name].launch({headless: true, proxy: {server: 'http://127.0.0.1:' + proxyPort},
    // Trust the test certificate for the whole browser: accepted page by page, a send that outlives its page is dropped with it.
    args: name === 'chromium' ? ['--ignore-certificate-errors', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost'] : []});
  try {
    if (!timingOnly) for (const [edge, before, after] of edges) for (const how of ['mouse', 'keyboard', 'touch']) for (const asleep of [false, true]) {
      const label = [name, how, new Date(edge).toISOString(), asleep ? 'asleep over the edge' : 'awake'].join(' ');
      const {page, close, asked} = await open(name, browser, 'loaded', {at: edge - 60000, touch: how === 'touch'});
      const shown = () => page.locator('main [data-launch-price]').first().textContent();
      assert.ok((await shown()).includes(before), label + ' before: ' + await shown());
      if (asleep) await page.clock.setSystemTime(edge + 1000); else await page.clock.runFor(61000);
      // What the page showed at the moment of the click, read by a listener that runs after the page's own.
      await page.evaluate(() => addEventListener('pagehide', () => navigator.sendBeacon('https://stats.kerrandcompanyholdings.com/api/event',
        JSON.stringify({n: 'seen', price: document.querySelector('main [data-launch-price]').textContent}))));
      await press(page, how);
      await waitFor(() => hits.checkout.length && buys().length && hits.events.some(e => e.n === 'seen'), label);
      await settle();
      // The New Year page says 27% off, so its press carries the mark for that code. No other sale's page does.
      assert.deepEqual(hits.checkout.map(c => c.url), [origin(name) + '/buy/crisp?src=pricing-page' + (after === '$13.87' ? '&sb=27' : '')], label);
      assert.equal(buys().length, 1, label + ' counts');
      assert.deepEqual(asked, [], label + ' asked a question');
      const seen = hits.events.find(e => e.n === 'seen').price;
      assert.ok(seen.includes(after) && !seen.includes(before + ' '), label + ' price at the click: ' + seen);
      await close();
    }
    for (const next of ['loaded', 'slow answer', 'hanging', 'blocked']) {
      const times = [];
      for (let run = 0; run < 5; run++) {
        const {page, context, close, asked} = await open(name, browser, next, {until: next === 'hanging' ? 'commit' : 'load'});
        await page.evaluate(() => { window.addEventListener('click', () => { document.cookie = 'clicked=' + Date.now() + ';path=/'; }, true); });
        await press(page, 'mouse');
        await waitFor(() => hits.checkout.length, name + ' ' + next + ' checkout');
        const clicked = Number((await context.cookies(origin(name))).find(c => c.name === 'clicked').value);
        times.push(hits.checkout[0].at - clicked);
        if (next === 'blocked') {
          await settle();
          assert.equal(hits.events.length, 0, name + ': something was sent past a blocker');
        } else if (!(timingOnly && next === 'hanging')) {
          await waitFor(() => buys().length, name + ' ' + next + ' Buy count');
          await settle();
          assert.equal(buys().length, 1, name + ' ' + next + ' counts');
          const {n, v, u, d, p} = buys()[0];
          assert.deepEqual({n, v, u, d, p}, {n: 'Buy', v: 33, u: origin(name) + '/pricing/', d, p: {button: 'pricing-page-buy'}});
        } else report.push(name + ' hanging counts ' + buys().length);
        assert.equal(hits.checkout.length, 1);
        assert.deepEqual(asked, []);
        await close();
      }
      times.sort((a, b) => a - b);
      report.push(`${name} ${next}: click to checkout request ${times[2]} ms (${times[0]} to ${times[4]})`);
      if (!timingOnly) assert.ok(times[2] < 400, name + ' ' + next + ' waited ' + times);
    }
    // Our script must leave these clicks to the browser. The last listener on the page records that it did and then stops the click, so no
    // tab opens: the new tab's own process crashed in the test browser, twice a run, with a crash box on the screen (2026-12-22).
    if (!timingOnly && name === 'chromium') for (const how of ['Meta', 'middle', '_blank']) {
      const {page, close, asked} = await open(name, browser, 'loaded');
      await page.evaluate(() => {
        window.left = [];
        const last = e => { window.left.push({type: e.type, stopped: e.defaultPrevented, href: e.target.closest('a').href}); e.preventDefault(); };
        window.addEventListener('click', last); window.addEventListener('auxclick', last);
      });
      if (how === '_blank') await page.locator(CRISP).evaluate(a => { a.target = '_blank'; });
      await page.locator(CRISP).click(how === 'Meta' ? {modifiers: ['ControlOrMeta']} : how === 'middle' ? {button: 'middle'} : {});
      await waitFor(() => buys().length, how + ' click');
      await settle();
      assert.deepEqual(await page.evaluate(() => window.left), [{type: how === 'middle' ? 'auxclick' : 'click', stopped: false,
        href: origin(name) + '/buy/crisp?src=pricing-page'}], how);
      assert.equal(buys().length, 1, how + ' counts');
      assert.equal(hits.checkout.length, 0, how + ' was taken over by the page');
      assert.deepEqual(asked, [], how);
      assert.equal(page.url(), origin(name) + '/pricing/', how + ' moved the page itself');
      await close();
    }
  } finally { reset('loaded'); await browser.close(); }
}
console.log(report.join('\n'));
proxy.closeAllConnections(); proxy.close(); server.closeAllConnections(); server.close();
process.exit(0);
"""


class BuyOpensAtOnce(unittest.TestCase):
    def test_first_click_time_and_count(self):
        with tempfile.TemporaryDirectory(prefix="crisp-buy-") as folder:
            config = Path(folder) / "openssl.cnf"
            config.write_text("[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n[dn]\nCN=crispvideo.app\n"
                              "[v3]\nsubjectAltName=DNS:crispvideo.app,DNS:crispvideo.test,DNS:stats.kerrandcompanyholdings.com,"
                              "DNS:kerr-affiliate-hub.kerrco.workers.dev\nextendedKeyUsage=serverAuth\n", encoding="utf-8")
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-config", str(config),
                            "-keyout", folder + "/key.pem", "-out", folder + "/cert.pem"], check=True, capture_output=True)
            result = subprocess.run(["node", "--input-type=module", "-e", SCRIPT], cwd=SITE, capture_output=True, text=True,
                                    timeout=600, env={**os.environ, "CERTS": folder})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout.strip())

    def test_no_page_or_script_asks(self):
        for path in [SITE / "track.js", *SITE.rglob("*.html")]:
            if ".git" in path.parts or "_tools" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            for words in ("price just changed", "Press Buy again", "Continue to checkout?"):
                self.assertNotIn(words, text, str(path.relative_to(SITE)))


if __name__ == "__main__":
    unittest.main()
