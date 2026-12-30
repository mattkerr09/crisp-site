#!/usr/bin/env python3
"""Check the generated owner block and its click tracking without the network."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
import offer
import thankyou_xsell

SITE = Path(__file__).resolve().parents[1]
NODE = Path("/opt/homebrew/bin/node")
ENDPOINT = "https://kerr-affiliate-hub.kerrco.workers.dev/owner"
OFFER_APP = {"docket": "checkengine", "outlier": "outlier"}
# Astra 1177 (b04320d5 section 1): February 3 cannot be valid on March 1.
# Keep March 1 as an explicit expired response and test valid offers on February 2.
NO_SALE = "2027-02-02T12:00:00Z"

PROBE = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {owner, track, endpoint, sisterRows, quotes, noSale} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

const ret = {status: 'succeeded', payment_id: 'pay_a&b'};
const good = {
  code: 'OWNABCDEFGHJ', expires: '2027-02-03', expires_at: '2027-02-03T04:59:00.000Z', offers: [
    {app: 'outlier', name: 'Outlier', price_usd: 29.25, buy_url: endpoint + '/go?payment_id=pay_a%26b&app=outlier'},
    {app: 'docket', name: 'Check Engine SEO', price_usd: 29.25, buy_url: endpoint + '/go?payment_id=pay_a%26b&app=docket'}
  ]
};

class Element {
  constructor(tag) {
    this.tag = tag;
    this.hidden = false;
    this.attributes = {};
    this.nodes = [];
  }
  getAttribute(key) { return this.attributes[key] ?? null; }
  setAttribute(key, value) { this.attributes[key] = value; }
  get children() { return this.nodes.filter(node => node instanceof Element); }
  get textContent() { return this.nodes.map(node => typeof node === 'string' ? node : node.textContent).join(''); }
  set textContent(value) { this.nodes = [String(value)]; }
  append(...nodes) { this.nodes.push(...nodes); }
}

function response(body = good, status = 200) {
  return {status, json: async () => body};
}

function start({returned = ret, request = async () => response(), controller, now = () => 0, at = noSale} = {}) {
  const clock = Date.parse(at);
  class FakeDate extends Date {
    constructor(...args) { if (args.length) super(...args); else super(clock); }
    static now() { return clock; }
  }
  const mount = new Element('div');
  mount.hidden = true;
  const list = new Element('ul');
  const sisters = sisterRows.map(({app, href}) => {
    const row = new Element('li');
    row.setAttribute('data-xsell-app', app);
    const link = new Element('a');
    link.setAttribute('href', href);
    row.append(link);
    return row;
  });
  list.append(...sisters);
  mount.previousElementSibling = list;
  const calls = [];
  let timer;
  const done = vm.runInNewContext(owner, {
    window: {__crispReturn: returned},
    Date: FakeDate, URL,
    document: {
      querySelector(selector) {
        assert.equal(selector, '[data-owner-offer]');
        return mount;
      },
      createElement: tag => new Element(tag)
    },
    AbortController: controller,
    performance: {now},
    setTimeout(callback, delay) {
      assert.equal(delay, 4000);
      timer = callback;
      return callback;
    },
    clearTimeout(handle) { if (handle === timer) timer = undefined; },
    fetch(url, options) {
      calls.push({url, options});
      return request();
    }
  });
  return {mount, sisters, calls, done, expire: () => timer(), hasTimer: () => !!timer};
}

function unchanged(run, label) {
  assert.equal(run.mount.hidden, true, label);
  assert.equal(run.mount.nodes.length, 0, label);
  assert.ok(run.sisters.every(item => !item.hidden), label);
}

async function checkOwner() {
  const run = start();
  await run.done;
  assert.equal(run.calls.length, 1);
  assert.equal(run.calls[0].url, endpoint + '?payment_id=pay_a%26b');
  assert.equal(run.calls[0].options.credentials, 'omit');
  assert.equal(run.hasTimer(), false);
  assert.equal(run.mount.hidden, false);
  assert.ok(run.sisters.every(item => item.hidden));
  assert.equal(run.mount.children.length, 4);
  const [lead, outlier, docket, closing] = run.mount.children;
  assert.equal(lead.textContent, 'Owner price, for you only:');
  [outlier, docket].forEach((row, i) => {
    const {app, name, buy_url} = good.offers[i];
    assert.equal(row.textContent, `${name}: $29.25 once. Get ${name}`);
    assert.equal(row.children.length, 1);
    const [link] = row.children;
    assert.equal(link.tag, 'a');
    // Job 1193 requires the exact shown cents on the same hub URL.
    assert.equal(link.attributes.href, buy_url + '&q=2925');
    assert.equal(link.attributes.rel, 'nofollow');
    assert.equal(link.attributes['data-track'], 'ty-crisp-owner-' + app);
  });
  assert.equal(closing.textContent, 'Works once, until February 2, 2027. If the checkout asks for a code, paste OWNABCDEFGHJ.');
  assert.equal(closing.children[0].tag, 'code');
  assert.equal(closing.children[0].textContent, good.code);
  assert.doesNotMatch(run.mount.textContent, /%|\boff\b|was |save|discount|deal/i);

  const expired = start({at: '2027-03-01T12:00:00Z'});
  await expired.done;
  unchanged(expired, 'February 3 offer in March');
  const [first, second] = good.offers;
  const mixed = start({request: async () => response({ ...good, offers: [
    {...first, price_usd: null}, {...second, price_usd: 15}
  ]})});
  await mixed.done;
  assert.equal(mixed.mount.hidden, false);
  // CEO, 20 December 2026: an owner offer with no price cannot replace the public offer, so that app keeps its own row.
  assert.equal(mixed.mount.children.length, 3);
  const [, priced] = mixed.mount.children;
  const ordinary = mixed.sisters.filter(row => !row.hidden);
  assert.deepEqual(ordinary.map(row => row.getAttribute('data-xsell-app')), [first.app]);
  assert.equal(priced.textContent, 'Check Engine SEO: $15 once. Get Check Engine SEO');

  for (const offer of good.offers) {
    const single = start({request: async () => response({...good, offers: [{...offer, name: 'Save 25%'}]})});
    await single.done;
    assert.equal(single.mount.hidden, false);
    assert.equal(single.mount.children.length, 3);
    assert.equal(single.mount.children[1].textContent, `${offer.name}: $29.25 once. Get ${offer.name}`);
    const [kept] = single.sisters.filter(row => !row.hidden);
    assert.equal(single.sisters.filter(row => row.hidden).length, 1);
    const other = good.offers.find(item => item.app !== offer.app);
    assert.equal(kept.getAttribute('data-xsell-app'), other.app);
    assert.equal(kept.children[0].getAttribute('href'), `${endpoint.replace('/owner', '/buy')}/${other.app}?src=ty-crisp-xsell`);
  }

  const overrides = [
    ['wrong app', {app: 'crisp'}],
    ['wrong host', {buy_url: 'https://example.test/owner/go?app=outlier'}],
    ['wrong protocol', {buy_url: 'javascript:alert(1)'}],
    ['wrong path', {buy_url: endpoint + '/go/other?app=outlier'}],
    ['string price', {price_usd: '29.25'}],
    ['non-finite price', {price_usd: Infinity}],
    ['low price', {price_usd: 0.99}],
    ['high price', {price_usd: 1000.01}]
  ];
  const rejected = [
    ['201', async () => response(good, 201)],
    ['404', async () => response(good, 404)],
    ['503', async () => response(good, 503)],
    ['thrown fetch', () => { throw new Error('fetch failed'); }],
    ['bad JSON', async () => ({status: 200, json: async () => JSON.parse('{')})],
    ['bad code', async () => response({...good, code: 'ownabc'})],
    ['bad date', async () => response({...good, expires: '2027-2-3'})],
    ['impossible date', async () => response({...good, expires: '2027-02-30'})],
    ['no offers', async () => response({...good, offers: []})],
    ['same app twice', async () => response({...good, offers: [first, first]})],
    ['too many offers', async () => response({...good, offers: [first, second, first]})],
    ...overrides.map(([label, fields]) => [label, async () => response({ ...good, offers: [first, {...second, ...fields}] })])
  ];
  for (const [label, request] of rejected) {
    const rejectedRun = start({request});
    await rejectedRun.done;
    unchanged(rejectedRun, label);
  }
  for (const returned of [{...ret, status: 'failed'}, {status: 'succeeded'}]) {
    const ineligible = start({returned});
    await ineligible.done;
    assert.equal(ineligible.calls.length, 0);
    unchanged(ineligible, 'ineligible return');
  }

  for (const controller of [AbortController, undefined]) {
    let resolve;
    const pending = new Promise(done => { resolve = done; });
    const delayed = start({controller, request: () => pending});
    delayed.expire();
    if (controller) assert.equal(delayed.calls[0].options.signal.aborted, true);
    resolve(response());
    await delayed.done;
    unchanged(delayed, 'late fetch');
  }
  let resolveBody;
  const body = new Promise(done => { resolveBody = done; });
  const delayedBody = start({request: async () => ({status: 200, json: () => body})});
  await new Promise(setImmediate);
  delayedBody.expire();
  resolveBody(good);
  await delayedBody.done;
  unchanged(delayedBody, 'late JSON');
}

function priced(offer, cents) {
  return {...offer, price_usd: cents / 100};
}

async function shownApps(at, cents) {
  const run = start({at, request: async () => response({...good, offers: good.offers.map((offer, i) => priced(offer, cents[i]))})});
  await run.done;
  const shown = run.mount.hidden ? [] : run.mount.children.slice(1, -1).map(row => row.children[0].attributes['data-track'].replace('ty-crisp-owner-', ''));
  assert.deepEqual(run.sisters.filter(row => row.hidden).map(row => row.getAttribute('data-xsell-app')).sort(), [...shown].sort(), at);
  return shown;
}

async function checkGuard() {
  // Each app is held against its own public price: the two differ since 30 December 2026.
  for (const at of Object.keys(quotes)) {
    const quote = offer => quotes[at][offer.app];
    for (const app of ['docket', 'outlier']) {
      const other = app === 'docket' ? 'outlier' : 'docket';
      const cents = good.offers.map(offer => offer.app === app ? quote(offer) - 1 : quote(offer));
      assert.deepEqual(await shownApps(at, cents), [app], at + ' one cent under the quoted price shows only ' + app);
      const equal = good.offers.map(quote);
      assert.deepEqual(await shownApps(at, equal), [], at + ' the quoted price itself shows nothing');
      const near = good.offers.map(offer => quote(offer) - 0.4);
      assert.deepEqual(await shownApps(at, near), [], at + ' a price that rounds to the quoted price shows nothing');
      const over = good.offers.map(offer => quote(offer) + 1);
      assert.deepEqual(await shownApps(at, over), [], at + ' above the quoted price shows nothing');
      const one = good.offers.map(offer => offer.app === app ? quote(offer) - 1 : 99999);
      assert.equal((await shownApps(at, one)).includes(other), false, at);
    }
  }
  const run = start({at: Object.keys(quotes).find(at => at !== noSale && quotes[at].docket < 3900),
                     request: async () => response({...good, offers: good.offers.map(offer => ({...offer, price_usd: null}))})});
  await run.done;
  unchanged(run, 'no price while a sale runs');
  const after = start({at: noSale, request: async () => response({...good, offers: good.offers.map(offer => ({...offer, price_usd: null}))})});
  await after.done;
  unchanged(after, 'no price once no sale runs');
}

async function checkQueuedTimeout() {
  for (const controller of [AbortController, undefined]) {
    for (const phase of ['fetch', 'JSON']) {
      let time = 0;
      let resolve;
      const pending = new Promise(done => { resolve = done; });
      const request = phase === 'fetch' ? () => pending : async () => ({status: 200, json: () => pending});
      const run = start({request, controller, now: () => time});
      await new Promise(setImmediate);
      assert.equal(run.hasTimer(), true);
      time = 5000;
      resolve(phase === 'fetch' ? response() : good);
      await run.done;
      unchanged(run, 'late ' + phase + ' with timer still queued');
    }
  }
}

async function checkStatus() {
  const run = start({returned: {...ret, status: 'SUCCEEDED'}});
  await run.done;
  assert.equal(run.calls.length, 1, 'upper-case success status');
  assert.equal(run.mount.hidden, false);
}

async function checkCodeCopy() {
  const run = start({request: async () => response({...good, code: 'OWNSAVEABCDE'})});
  await run.done;
  assert.doesNotMatch(run.mount.textContent, /%|\boff\b|was |save|discount|deal/i);
  unchanged(run, 'code with banned copy');
}

async function checkHubName() {
  const [first] = good.offers;
  const run = start({request: async () => response({...good, offers: [{...first, name: 'Outlier Pro'}]})});
  await run.done;
  assert.equal(run.mount.hidden, false);
  assert.equal(run.mount.children[1].textContent, 'Outlier Pro: $29.25 once. Get Outlier Pro');
}

function checkTracking() {
  const clicks = [];
  const events = [];
  const context = {
    window: {location: {}, plausible: (goal, data) => events.push([goal, data.props.button]), addEventListener: (type, callback) => { if (type === 'click') clicks.push(callback); }},
    document: {addEventListener() {}, querySelectorAll: () => []},
    setTimeout() {}, URL
  };
  vm.runInNewContext(track, context);
  function click(href, name) {
    const link = {href, getAttribute: key => ({href, 'data-track': name})[key]};
    const target = {closest: selector => selector === 'a[href]' ? link : null};
    for (const callback of clicks) callback({type: 'click', target, button: 0, defaultPrevented: false, preventDefault() {}});
  }
  click(good.offers[0].buy_url, 'ty-crisp-owner-outlier');
  click(endpoint.replace('/owner', '/buy/crisp'), 'existing-buy');
  click('https://checkout.dodopayments.com/example', 'existing-checkout');
  click('https://example.test/owner/go?app=outlier', 'other-host');
  assert.deepEqual(events, [['Buy', 'ty-crisp-owner-outlier'], ['Buy', 'existing-buy'], ['Buy', 'existing-checkout']]);

  events.length = 0;
  let installSteps = 0;
  context.crispNextSteps = () => { installSteps++; };
  click(good.offers[0].buy_url + '&src=/Crisp.dmg', 'ty-crisp-owner-outlier');
  click(good.offers[1].buy_url + '&src=%2FCrisp-1.2-x64-setup.exe', 'ty-crisp-owner-docket');
  assert.deepEqual(events, [['Buy', 'ty-crisp-owner-outlier'], ['Buy', 'ty-crisp-owner-docket']]);
  assert.equal(installSteps, 0);
}

process.exitCode = 1;
checkOwner().then(checkGuard).then(checkQueuedTimeout).then(checkStatus).then(checkCodeCopy).then(checkHubName).then(checkTracking)
  .then(() => { process.exitCode = 0; }).catch(error => console.error(error));
"""


def check_generation(page):
    before = page.read_bytes()
    rendered = thankyou_xsell.render_page(before.decode("utf-8")).encode("utf-8")
    assert rendered == before, "re-running thankyou_xsell.py would change the page"


def check_drift(before):
    drifted = before.replace(b"Owner price, for you only:", b"Owner price for you:")
    assert drifted != before
    with TemporaryDirectory() as directory:
        page = Path(directory) / "index.html"
        page.write_bytes(drifted)
        try:
            check_generation(page)
        except AssertionError as error:
            assert str(error) == "re-running thankyou_xsell.py would change the page"
            assert page.read_bytes() == drifted, "checking drift rewrote the page"
        else:
            raise AssertionError("checking generation did not detect drift")


def main():
    if not NODE.is_file() or not os.access(NODE, os.X_OK):
        raise SystemExit(f"Owner price test requires an executable node at {NODE}")
    page = SITE / "thank-you" / "index.html"
    before = page.read_bytes()
    html = before.decode("utf-8")
    xsell, = re.findall(r"<!-- xsell:begin.*?<!-- xsell:end -->", html, re.S)
    mounts = re.findall(r"<[a-z][^>]*\bdata-owner-offer\b[^>]*>", html, re.I)
    assert mounts == ['<div data-owner-offer hidden>'], "expected one hidden owner element"
    assert re.search(r"</ul>\s*<div data-owner-offer hidden></div>", xsell), "owner element must follow the sister list"
    rows = re.findall(r'<li data-xsell-app="([^"]+)">[^\n]*?<a href="([^"]+)"', xsell)
    assert sorted(app for app, _ in rows) == ["docket", "outlier"], "expected one standard row per sister app"
    sister_rows = [dict(app=app, href=href) for app, href in rows]
    owner, = (script for script in re.findall(r"<script>(.*?)</script>", xsell, re.S) if "[data-owner-offer]" in script)
    assert "innerHTML" not in owner
    tool = SITE / "_tools" / "thankyou_xsell.py"
    source = tool.read_text(encoding="utf-8")
    assert re.findall(r'^OWNER_ENDPOINT\s*=\s*"([^"]+)"$', source, re.M) == [ENDPOINT]
    assert source.count(ENDPOINT) == 1
    check_generation(page)
    check_drift(before)
    track = (SITE / "track.js").read_text(encoding="utf-8")
    sale_times = ["2026-12-06T08:16:43.999Z", "2026-12-06T08:16:44Z", "2026-12-20T12:00:00Z",
                  "2026-12-25T04:59:58.999Z", "2026-12-25T04:59:59Z", "2026-12-25T05:00:00Z", "2027-01-01T04:59:59.999Z",
                  "2027-01-01T05:00:00Z", "2027-01-20T12:00:00Z", "2027-02-01T04:59:58.999Z",
                  "2027-02-01T04:59:59Z", "2027-02-01T04:59:59.999Z", "2027-02-01T05:00:00Z", NO_SALE]
    quotes = {at: {app: offer.cents(OFFER_APP[app], int(datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp() * 1000))
                   for app in OFFER_APP} for at in sale_times}
    new_year = {"docket": 1999, "outlier": 1699}
    assert quotes["2027-01-20T12:00:00Z"]["outlier"] == 1699 and quotes[NO_SALE]["outlier"] == 3900
    for at in ("2026-12-25T05:00:00Z", "2027-01-01T04:59:59.999Z"):
        assert quotes[at] == new_year
    for at in ("2027-02-01T04:59:58.999Z", "2027-02-01T04:59:59Z", "2027-02-01T04:59:59.999Z"):
        assert quotes[at] == new_year
    assert quotes["2027-02-01T05:00:00Z"] == {"docket": 3900, "outlier": 3900}
    # The Holiday window is over; its edges stay checked, with the one fixed sale price each app has now.
    assert quotes["2026-12-06T08:16:43.999Z"]["docket"] == 3900 and quotes["2026-12-20T12:00:00Z"]["docket"] == 1999
    for app in OFFER_APP:
        assert quotes["2026-12-25T04:59:58.999Z"][app] == new_year[app]
        assert quotes["2026-12-25T04:59:59Z"][app] == 3900
    payload = dict(owner=owner, track=track, endpoint=ENDPOINT, sisterRows=sister_rows, quotes=quotes, noSale=NO_SALE)
    subprocess.run([str(NODE), "-e", PROBE], input=json.dumps(payload),
                   cwd=SITE, env={**os.environ, "TZ": "America/Detroit"}, text=True, check=True, timeout=20)
    print("Thank-you owner price and Buy tracking passed")


if __name__ == "__main__":
    main()
