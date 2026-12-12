#!/usr/bin/env python3
"""Check the generated Pro sale line and the download box that reads it."""

import json
import re
import shutil
import subprocess

import llms_txt
from gate_price_words import Document
from test_bundle_sale_line import HOLIDAY, NEW_YEAR, SITE


CASES = {
    "2026-12-06T08:16:43Z": "",
    "2026-12-10T12:00:00Z": HOLIDAY + ".",
    "2027-01-01T04:59:59.001Z": "",
    "2027-01-15T12:00:00Z": NEW_YEAR + ".",
    "2027-02-01T05:00:00Z": "",
}

PROBE = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {pages, track, cases, listPrice} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

class Element {
  constructor(tag, text = '') {
    this.tag = tag;
    this.text = text;
    this.children = [];
    this.attrs = {};
  }
  set textContent(text) { this.text = text; }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(''); }
  setAttribute(name, value) { this.attrs[name] = value; }
  appendChild(child) { this.children.push(child); }
}

for (const {path, script, amount, checkout, priceSelector, amountSelector, noteSelector, noteClass} of pages) {
  for (const [time, originalNote] of Object.entries(cases)) {
    const pricing = path === 'pricing/index.html';
    const offer = {textContent: require('./sale-bar.js').offer(Date.parse(time), 'crisp')};
    const discounted = pricing && originalNote;
    const holiday = originalNote.includes('HOLIDAY');
    const expectedPrice = discounted ? (holiday ? '$14.50' : '$19.43') : listPrice;
    const expected = !discounted ? originalNote : holiday
      ? 'This price already includes the 50% discount. The offer ends December 31.'
      : 'This price already includes the 33% discount. The offer ends January 31.';
    const where = path + ' at ' + time;
    const price = new Element('price');
    const following = new Element('p');
    const siblings = [price, following];
    const amountEl = new Element('span', amount);
    const note = () => siblings.find(el => el.className === noteClass) || null;
    price.insertAdjacentElement = (position, el) => {
      assert.equal(position, 'afterend', where);
      siblings.splice(1, 0, el);
      return el;
    };
    let ready;
    let box;
    const download = {parentNode: {insertBefore: el => { box = el; }}};
    const document = {
      documentElement: {lang: 'en', classList: {contains: () => false}},
      head: new Element('head'),
      getElementById: () => null,
      createElement: tag => new Element(tag),
      querySelectorAll(selector) {
        assert.ok(selector.includes(amountSelector));
        return [amountEl];
      },
      querySelector(selector) {
        if (selector === '[data-sale-offer]') return offer;
        if (selector === priceSelector) return price;
        if (selector === amountSelector) return amountEl;
        if (selector === noteSelector) return note();
        if (selector === 'a[href*="//crispvideo.app/buy/crisp"]') {
          return {href: checkout};
        }
        return null;
      },
      addEventListener(event, callback) {
        assert.equal(event, 'DOMContentLoaded', where);
        ready = callback;
      }
    };
    class Clock extends Date { static now() { return Date.parse(time); } }
    const context = vm.createContext({document, Date: Clock, URL, download, MutationObserver: class { observe() {} }});
    vm.runInContext(script, context, {timeout: 1000});
    vm.runInContext('ready()', Object.assign(context, {ready}), {timeout: 1000});

    assert.equal(amountEl.textContent, expectedPrice, where);
    const added = siblings.filter(el => Object.hasOwn(el.attrs, 'data-pro-sale'));
    assert.equal(added.length, expected ? 1 : 0, where + ' data-pro-sale count');
    assert.equal(siblings.filter(el => el.className === noteClass).length, added.length, where + ' note count');
    if (expected) {
      const [line] = added;
      assert.equal(line.tag, 'p', where);
      assert.equal(line.className, noteClass, where);
      assert.equal(line.textContent, expected, where);
      assert.equal(siblings[1], line, where + ' line follows the price');
    }

    vm.runInContext(track + '\ncrispNextSteps(download, false)', context, {timeout: 1000});
    const pro = box.children.find(el => el.className === 'crisp-next-pro');
    assert.equal(pro.textContent, 'Want full-length exports with no mark? ' + expectedPrice +
      ' once. ' + (expected ? expected + ' ' : '') + 'Unlock Pro', where);
  }
}
"""


def page(path, price_selector, amount_selector, note_selector):
    root = Document((SITE / path).read_text(encoding="utf-8")).root
    script, = (el.text() for el in root.walk() if el.tag == "script" and "data-bundle-sale" in el.attrs)
    price_class = price_selector.split(".")[-1]
    price, = (el for el in root.walk() if price_class in el.attrs.get("class", "").split()
              and any("data-launch-price" in child.attrs for child in el.walk()))
    amount, = (el.text() for el in price.walk() if "data-launch-price" in el.attrs)
    checkout = next(el.attrs["href"] for el in root.walk()
                    if "//crispvideo.app/buy/crisp" in el.attrs.get("href", ""))
    return dict(path=path, script=script, amount=amount, checkout=checkout, priceSelector=price_selector,
                amountSelector=amount_selector, noteSelector=note_selector, noteClass=note_selector.split(".")[-1])


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to run the Pro sale line test")
    source = (SITE / "track.js").read_text(encoding="utf-8")
    match = re.search(r"/\* next-steps:begin \*/(.*?)/\* next-steps:end \*/", source, re.S)
    assert match, "missing next-steps block"
    pages = [
        page("index.html", ".tier.pro .price", ".tier.pro .price [data-launch-price]", ".tier.pro .price-change"),
        page("pricing/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
        page("download/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
        page("w/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
    ]
    payload = dict(pages=pages, track=match[1], cases=CASES, listPrice=llms_txt.money(llms_txt.facts()["price"]))
    result = subprocess.run([node, "-e", PROBE], input=json.dumps(payload), text=True, cwd=SITE)
    if result.returncode:
        return 1
    print(f"Pro sale lines and download boxes passed for {len(pages)} pages at all five sale instants.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
