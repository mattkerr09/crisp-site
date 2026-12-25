#!/usr/bin/env python3
"""The chat box never leaves an ended price on screen, and its button never covers a Buy link.

Runs assistant.js for real in Node against a stub page with a clock the test moves. No network, no browser.
Run: python3 -B _tools/test_assistant_price_refresh.py   (ASSISTANT_JS=<file> tests another copy)
"""
import os, subprocess, sys
from pathlib import Path

SCRIPT = Path(os.environ.get("ASSISTANT_JS") or Path(__file__).resolve().parent.parent / "assistant.js")
NODE = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const source = fs.readFileSync(process.argv[1], 'utf8');
const SALE = 'Crisp: 50% off, only $9.50 until December 24.', FULL = 'Crisp: $19 once.', DETAIL = '3 computers per licence.';
const END = 1798174799000;

function page({reply, facts, links = [], phone = false, price = '$13.87'}) {
  let now = END - 60000, timers = [], calls = [], heroCallback = null, hero = {top: 0, bottom: 800};
  const node = tag => ({tag, style: {}, hidden: false, listeners: {}, children: [], textContent: '', value: '',
    setAttribute() {}, focus() {}, addEventListener(n, f) { (this.listeners[n] ||= []).push(f); },
    appendChild(c) { c.parent = this; this.children.push(c); return c; },
    remove() { this.parent.children = this.parent.children.filter(c => c !== this); },
    getBoundingClientRect() { return this.box || {left: 0, right: 0, top: 0, bottom: 0, width: 0, height: 0}; }});
  const button = node('button'), panel = node('div'), log = node('div'), form = node('form'), input = node('input'), close = node('button');
  panel.hidden = true; button.box = {left: 311, right: 359, top: 748, bottom: 796, width: 48, height: 48};
  form.querySelector = () => input;
  const parts = {'.kcw-btn': button, '.kcw-panel': panel, '.kcw-log': log, '.kcw-form': form, '.kcw-x': close};
  const shadow = {innerHTML: '', querySelector: s => parts[s]}, windowListeners = {};
  const document = {addEventListener() {}, body: node('body'), head: node('head'), documentElement: node('html'),
    createElement(tag) { const n = node(tag); n.attachShadow = () => { document.host = n; return shadow; }; return n; },
    querySelector: s => s === '.hero' ? {getBoundingClientRect: () => hero} : s === '[data-launch-price]' && price ? {textContent: price} : null,
    querySelectorAll: () => links.map(box => ({getBoundingClientRect: () => box}))};
  class Clock extends Date { static now() { return now; } }
  const window = {innerHeight: 812, addEventListener(n, f) { (windowListeners[n] ||= []).push(f); },
    matchMedia: () => ({matches: phone, addEventListener() {}}),
    IntersectionObserver: class { constructor(f) { heroCallback = f; } observe() {} }};
  const answer = body => Promise.resolve({json: () => Promise.resolve(body)});
  const fetch = (url, options = {}) => { calls.push({url, options});
    if (options.method === 'POST') return answer(reply);
    return facts instanceof Error ? Promise.reject(facts) : answer(facts); };
  vm.runInNewContext(source, {window, document, fetch, Date: Clock, IntersectionObserver: window.IntersectionObserver, Promise, JSON, Math,
    setTimeout: (run, wait) => timers.push({run, at: now + (wait || 0)})});
  const settle = async () => { for (let i = 0; i < 20; i++) await null; await new Promise(r => setImmediate(r)); };
  return {calls, log, document, windowListeners, settle, shadow,
    hero(seen) { heroCallback([{isIntersecting: seen}]); },
    async ask(text) { button.listeners.click[0](); input.value = text; form.listeners.submit[0]({preventDefault() {}}); await settle(); },
    async advance(to) { for (;;) { const due = timers.filter(t => t.at <= to).sort((a, b) => a.at - b.at)[0];
        if (!due) break; timers.splice(timers.indexOf(due), 1); now = Math.max(now, due.at); due.run(); await settle(); }
      now = to; await settle(); },
    last() { return log.children[log.children.length - 1].textContent; }};
}

(async () => {
  const reply = {reply: SALE + '\nold clients only', quote: SALE, checkedDetail: DETAIL, validUntil: END};
  let p = page({reply, facts: {quote: FULL}});
  assert.equal(p.calls.length, 0, 'nothing is sent on load');
  await p.ask('How much is it?');
  assert.equal(p.last(), SALE + '\n' + DETAIL, 'the checked quote and its detail show');
  await p.advance(END - 1);
  assert.equal(p.last(), SALE + '\n' + DETAIL, 'the sale price stays while the sale runs');
  assert.equal(p.calls.length, 1, 'no price request before the cutoff');
  await p.advance(END + 1);
  assert.equal(p.last(), FULL + '\n' + DETAIL, 'an open chat drops the sale price at the cutoff');
  assert.equal(p.calls.length, 2); assert.match(p.calls[1].url, /\/facts$/);
  assert.equal(p.calls[1].options.body, undefined, 'the question is not sent again');
  await p.ask('And for two?');
  const sent = JSON.parse(p.calls[2].options.body).messages;
  assert.equal(sent[1].content, FULL + '\n' + DETAIL, 'the ended price is not carried into the next question');

  for (const facts of [new Error('offline'), {}, {quote: SALE, validUntil: END}]) {
    p = page({reply, facts}); await p.ask('Price?'); await p.advance(END + 1);
    assert.equal(p.last(), 'Crisp Pro is $13.87, paid once.\n' + DETAIL, 'the price on the page when the refresh fails, never the ended one');
    for (const price of [null, 'soon']) {
      p = page({reply, facts, price}); await p.ask('Price?'); await p.advance(END + 1);
      assert.equal(p.last(), 'The Buy button shows today’s price.\n' + DETAIL, 'no price is made up when the page has none');
    }
  }
  p = page({reply: {reply: 'Yes, on both.'}, facts: {}});
  await p.ask('Mac and Windows?'); await p.advance(END + 1);
  assert.equal(p.last(), 'Yes, on both.'); assert.equal(p.calls.length, 1, 'an answer with no price asks for nothing more');

  const buy = {left: 24, right: 351, top: 740, bottom: 796, width: 327, height: 56}, links = [buy];
  p = page({reply, facts: {}, links, phone: true});
  p.hero(false); await p.advance(END - 50000);
  assert.equal(p.document.host.style.visibility, 'hidden', 'the button steps aside from a Buy link under it');
  buy.top -= 300; buy.bottom -= 300; p.windowListeners.scroll[0](); await p.advance(END - 40000);
  assert.equal(p.document.host.style.visibility, '', 'it comes back once the Buy link has scrolled past');
  p.hero(true); assert.equal(p.document.host.style.visibility, 'hidden', 'on a phone it still waits until the first screen has gone');
  assert.match(p.shadow.innerHTML, /@media \(max-width:640px\)\{\.kcw-btn\{width:48px;height:48px;/);
  assert.match(p.shadow.innerHTML, /A cloud AI model answers this box/);
  console.log('OK: the chat box drops an ended price at the cutoff and keeps clear of Buy links');
})().catch(error => { console.error('FAIL: ' + error.message); process.exit(1); });
"""


def main():
    return subprocess.run(["node", "-e", NODE, str(SCRIPT)]).returncode


if __name__ == "__main__":
    sys.exit(main())
